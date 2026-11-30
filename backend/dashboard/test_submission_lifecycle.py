from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from dashboard.models import DashboardUserProfile
from facilities.models import Facility
from feedback.models import BulkActionAuditLog, CollectionSession, Feedback, RatingResponse
from intelligence.models import IntelligenceReport
from intelligence.services.report_generation_service import generate_intelligence_report


@override_settings(STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage")
class SubmissionLifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="lifecycle-admin")
        cls.staff = users.create_user(username="standard-staff", is_staff=True)
        cls.scoped = users.create_user(username="scoped-manager")
        cls.first, cls.second = Facility.objects.bulk_create([
            Facility(name="First clinic", district="Lusaka", province="Lusaka"),
            Facility(name="Second clinic", district="Ndola", province="Copperbelt"),
        ])
        DashboardUserProfile.objects.filter(user=cls.scoped).update(
            facility=cls.first, is_dashboard_user=True,
        )
        cls.scoped.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="feedback",
            codename__in=["soft_delete_feedback", "restore_feedback", "view_deleted_feedback"],
        ))
        cls.session = CollectionSession.objects.create(
            facility=cls.first, collected_by=cls.admin, campaign_name="Outreach",
        )
        cls.assisted = Feedback.objects.create(
            facility=cls.first, collection_session=cls.session,
            submission_source=Feedback.SubmissionSource.ASSISTED_CAPTURE,
            received_service=Feedback.receivedService.YES,
            comment="Retained response",
        )
        cls.public = Feedback.objects.create(
            facility=cls.second, received_service=Feedback.receivedService.NO,
        )
        cls.day = timezone.localdate() - timedelta(days=1)
        Feedback.objects.update(created_at=timezone.now() - timedelta(days=1), submitted_on=cls.day)
        RatingResponse.objects.bulk_create([
            RatingResponse(submission=cls.assisted, category=Feedback.Category.WAITING_TIME, rating=5),
            RatingResponse(submission=cls.public, category=Feedback.Category.WAITING_TIME, rating=1),
        ])

    def setUp(self):
        self.client.force_login(self.admin)

    def action(self, name, ids, **data):
        return self.client.post(reverse(f"dashboard:feedback_{name}"), {"submission_ids": ids, **data})

    def test_individual_lifecycle_preserves_answers_and_history(self):
        original = Feedback.objects.get(pk=self.assisted.pk)
        self.action("soft_delete", [original.pk], reason="test")
        deleted = Feedback.objects.deleted().get(pk=original.pk)
        self.assertEqual(deleted.deleted_by, self.admin)
        self.assertEqual(deleted.deletion_reason, "test")
        self.assertEqual(deleted.rating_response_count, 1)
        self.assertEqual(deleted.comment, original.comment)
        self.assertNotIn(deleted, self.client.get(reverse("dashboard:feedback_list")).context["feedback_entries"])
        self.assertContains(
            self.client.get(reverse("dashboard:feedback_deleted_detail", args=[original.pk])),
            "Test submission",
        )
        self.action("restore", [original.pk], explanation="Verified respondent feedback")
        restored = Feedback.objects.active().get(pk=original.pk)
        for field in ("created_at", "submitted_on", "collection_session_id", "submission_source", "facility_id", "comment"):
            self.assertEqual(getattr(restored, field), getattr(original, field))
        self.action("soft_delete", [restored.pk], reason="other", explanation="Duplicate questionnaire")
        self.assertEqual(
            list(restored.lifecycle_events.order_by("pk").values_list("event_type", flat=True)),
            ["submission_soft_deleted", "submission_restored", "submission_soft_deleted"],
        )
        self.assertEqual(restored.lifecycle_events.get(event_type="submission_restored").details["explanation"],
                         "Verified respondent feedback")

    def test_bulk_transitions_and_audits_are_atomic(self):
        ids = [self.assisted.pk, self.public.pk]
        self.action("soft_delete", [*ids, 999999], reason="test")
        self.assertEqual(Feedback.objects.active().count(), 2)
        self.assertFalse(BulkActionAuditLog.objects.exists())
        with patch("dashboard.submission_actions.BulkActionAuditLog.objects.bulk_create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.action("soft_delete", ids, reason="test")
        self.assertEqual(Feedback.objects.active().count(), 2)
        self.action("soft_delete", ids, reason="test")
        self.action("soft_delete", ids, reason="test")
        self.assertEqual(Feedback.objects.deleted().count(), 2)
        self.action("restore", ids)
        self.assertEqual(Feedback.objects.deleted().count(), 2)
        self.action("restore", ids, explanation="Confirmed valid")
        self.action("restore", ids, explanation="Confirmed valid")
        self.assertEqual(Feedback.objects.active().count(), 2)
        events = list(BulkActionAuditLog.objects.order_by("pk"))
        self.assertEqual(len(events), 4)
        self.assertTrue(events[0].details["bulk_operation"])
        self.assertEqual(events[0].details["bulk_operation"], events[1].details["bulk_operation"])
        self.assertNotEqual(events[0].details["bulk_operation"], events[2].details["bulk_operation"])

    def test_permissions_scope_methods_and_csrf(self):
        self.action("soft_delete", [self.assisted.pk], reason="other", explanation=" ")
        self.assertEqual(Feedback.objects.deleted().count(), 0)
        self.client.force_login(self.staff)
        self.assertEqual(self.action("soft_delete", [self.assisted.pk], reason="test").status_code, 403)
        self.assertEqual(self.action("restore", [self.assisted.pk], explanation="Valid").status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:feedback_deleted")).status_code, 403)
        self.client.force_login(self.scoped)
        self.action("soft_delete", [self.assisted.pk, self.public.pk], reason="duplicate")
        self.assertEqual(Feedback.objects.deleted().count(), 0)
        self.assertEqual(self.client.get(reverse("dashboard:feedback_soft_delete")).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(reverse("dashboard:feedback_soft_delete")).status_code, 403)

    def test_analytics_session_exports_and_report_snapshot(self):
        def report():
            return generate_intelligence_report(
                user=self.admin, report_type=IntelligenceReport.ReportType.WEEKLY,
                period_start=self.day, period_end=self.day,
            )

        snapshot = report()
        before = self.client.get(reverse("dashboard:home")).context
        self.assertEqual(before["total_submissions"], 2)
        self.action("soft_delete", [self.assisted.pk], reason="test")
        after = self.client.get(reverse("dashboard:home")).context
        self.assertEqual(after["total_submissions"], 1)
        self.assertEqual(after["average_rating"], 1)
        self.assertEqual(after["assisted_total"], 0)
        self.assertEqual(after["public_qr_total"], 1)
        self.assertEqual(after["received_service_card"]["answered_total"], 1)
        self.assertEqual(after["received_service_card"]["primary_percentage"], 0)
        self.assertEqual(after["facility_count"], 1)
        self.assertEqual(Facility.objects.count(), 2)
        self.assertEqual(self.session.response_count, 0)
        self.assertEqual(self.client.get(
            reverse("dashboard:bulk_session_detail", args=[self.session.pk]),
        ).context["session"].response_count, 0)
        self.assertNotContains(self.client.get(reverse("dashboard:export_csv")), self.first.name)
        xlsx = self.client.get(reverse("dashboard:export_excel"))
        self.assertEqual(load_workbook(BytesIO(xlsx.content)).active.max_row, 2)
        self.assertIn("1 submissions", report().executive_summary)
        report_page = self.client.get(reverse("intelligence:report_detail", args=[snapshot.pk]))
        self.assertTrue(report_page.context["submission_status_changed"])
        snapshot.refresh_from_db()
        self.assertIn("2 submissions", snapshot.executive_summary)
        self.action("restore", [self.assisted.pk], explanation="Verified")
        self.assertEqual(self.session.response_count, 1)
        self.assertContains(self.client.get(reverse("dashboard:export_csv")), self.first.name)
        self.assertIn("2 submissions", report().executive_summary)

    def test_physical_deletion_is_blocked(self):
        for queryset in (
            Feedback.objects.filter(pk=self.assisted.pk),
            RatingResponse.objects.filter(submission=self.assisted),
            Facility.objects.filter(pk=self.first.pk),
            CollectionSession.objects.filter(pk=self.session.pk),
        ):
            with self.assertRaises(ProtectedError), transaction.atomic():
                queryset.delete()
        self.assertEqual(self.client.post(
            reverse("admin:feedback_feedback_delete", args=[self.assisted.pk]),
            {"post": "yes"},
        ).status_code, 403)
        self.action("soft_delete", [self.assisted.pk], reason="test")
        with self.assertRaises(ProtectedError), transaction.atomic():
            self.assisted.lifecycle_events.all().delete()
