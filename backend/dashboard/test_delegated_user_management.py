from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from facilities.models import Facility
from feedback.models import BulkActionAuditLog, Feedback

from .roles import Role, role_for

User = get_user_model()
PASSWORD = "Kite!Pecan-47-Summit"


@override_settings(STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage")
class DelegatedUserManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("administrator", password=PASSWORD)
        cls.crhe = User.objects.create_user("crhe-manager", password=PASSWORD, is_staff=True)
        cls.colleague = User.objects.create_user("crhe-colleague", is_staff=True)
        cls.field = User.objects.create_user("facility-officer", password=PASSWORD)
        cls.first, cls.second = Facility.objects.bulk_create([
            Facility(name="First Clinic", district="Lusaka", province="Lusaka"),
            Facility(name="Second Clinic", district="Ndola", province="Copperbelt"),
        ])
        cls.field.dashboard_profile.facility = cls.first
        cls.field.dashboard_profile.save(update_fields=["facility"])
        cls.old_submission = Feedback.objects.create(facility=cls.first)
        cls.new_submission = Feedback.objects.create(facility=cls.second)

    def create(self, role, **overrides):
        payload = {
            "username": f"created-{role}", "role": role, "facility": self.second.pk,
            "email": "new.user@example.com",
            "password1": PASSWORD, "password2": PASSWORD, "is_active": "on",
            **overrides,
        }
        return self.client.post(reverse("dashboard:user_create"), payload)

    def edit(self, target, **overrides):
        return self.client.post(reverse("dashboard:user_update", args=[target.pk]), {
            "username": target.username, "role": role_for(target), "facility": self.second.pk,
            "is_active": "on", **overrides,
        })

    def reset(self, target):
        return self.client.post(reverse("dashboard:user_password_reset", args=[target.pk]), {
            "new_password1": "Reset!Larch82-Cove", "new_password2": "Reset!Larch82-Cove",
        })

    def test_administrator_creates_every_role_with_hashed_password(self):
        self.client.force_login(self.admin)
        for role in Role:
            with self.subTest(role=role):
                facility_id = self.second.pk if role == Role.FACILITY_STAFF else "invalid-id"
                self.assertRedirects(self.create(role, facility=facility_id), reverse("dashboard:user_list"))
                created = User.objects.get(username=f"created-{role}")
                self.assertEqual(role_for(created), role)
                expected_facility = self.second.pk if role == Role.FACILITY_STAFF else None
                self.assertEqual(created.dashboard_profile.facility_id, expected_facility)
                self.assertTrue(created.check_password(PASSWORD))
                self.assertNotEqual(created.password, PASSWORD)
        events = BulkActionAuditLog.objects.filter(event_type="user_created")
        self.assertEqual(events.count(), 3)
        self.assertNotIn(PASSWORD, str(list(events.values_list("details", flat=True))))
        self.assertTrue(all(event.details["actor_role"] == Role.ADMINISTRATOR for event in events))

    def test_crhe_creation_choice_and_facility_are_validated(self):
        self.client.force_login(self.crhe)
        page = self.client.get(reverse("dashboard:user_create"))
        self.assertContains(page, "data-password-toggle", count=2)
        self.assertContains(self.client.get(reverse("dashboard:account")), "data-password-toggle", count=3)
        reset_page = self.client.get(reverse("dashboard:user_password_reset", args=[self.field.pk]))
        self.assertContains(reset_page, "data-password-toggle", count=2)
        self.assertEqual(list(page.context["form"].fields["role"].choices), [
            (Role.CRHE_STAFF, "CRHE Staff"),
            (Role.FACILITY_STAFF, "Facility Staff"),
        ])
        response = self.create(Role.ADMINISTRATOR)
        self.assertFormError(response.context["form"], "role", [
            "Select a valid choice. administrator is not one of the available choices.",
        ])
        self.assertFalse(User.objects.filter(username="created-administrator").exists())
        self.assertRedirects(self.create(Role.CRHE_STAFF, facility=""), reverse("dashboard:user_list"))
        colleague = User.objects.get(username="created-crhe_staff")
        self.assertEqual(role_for(colleague), Role.CRHE_STAFF)
        self.assertIsNone(colleague.dashboard_profile.facility_id)
        self.assertTrue(colleague.check_password(PASSWORD))
        self.assertEqual(self.edit(colleague).status_code, 404)
        self.assertEqual(self.reset(colleague).status_code, 404)
        self.assertEqual(self.create(Role.FACILITY_STAFF, facility="").status_code, 200)
        self.assertEqual(self.create(Role.FACILITY_STAFF, is_superuser="on").status_code, 200)
        self.assertRedirects(self.create(Role.FACILITY_STAFF), reverse("dashboard:user_list"))
        created = User.objects.get(username="created-facility_staff")
        self.assertEqual(created.dashboard_profile.facility_id, self.second.pk)
        self.assertFalse(created.is_staff)

    def test_create_user_rejects_mismatched_passwords(self):
        self.client.force_login(self.admin)
        response = self.create(Role.FACILITY_STAFF, password2="Different!Pass79")
        self.assertContains(response, 'class="user-name-fields"')
        self.assertContains(response, 'id="password-match-status"')
        error = response.context["form"].errors.as_data()["password2"][0]
        self.assertEqual(error.code, "password_mismatch")
        self.assertFalse(User.objects.filter(username="created-facility_staff").exists())
        self.assertFalse(BulkActionAuditLog.objects.filter(event_type="user_created").exists())

    def test_create_user_requires_a_valid_email_address(self):
        self.client.force_login(self.admin)
        role = Role.FACILITY_STAFF
        for email, error_code in (("", "required"), ("invalid@", "invalid")):
            with self.subTest(email=email):
                response = self.create(role, email=email)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["form"].errors.as_data()["email"][0].code, error_code)
                self.assertContains(response, 'type="email"')
                self.assertContains(response, 'id="email-validation-status"')
                self.assertFalse(User.objects.filter(username=f"created-{role}").exists())
        email = "new.user+facility@example.com"
        self.assertRedirects(self.create(role, email=email), reverse("dashboard:user_list"))
        self.assertEqual(User.objects.get(username=f"created-{role}").email, email)

    @override_settings(AUTH_PASSWORD_VALIDATORS=[{
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    }])
    def test_strength_feedback_uses_configured_minimum_length(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:user_create"))
        self.assertContains(response, 'data-minimum-length="12"')
        self.assertContains(response, 'aria-label="Estimated password strength"')
        response = self.create(Role.FACILITY_STAFF, password1="Short!83", password2="Short!83")
        self.assertEqual(response.context["form"].errors.as_data()["password2"][0].code, "password_too_short")
        self.assertFalse(User.objects.filter(username="created-facility_staff").exists())

    def test_crhe_cannot_view_or_manage_privileged_accounts(self):
        self.client.force_login(self.crhe)
        response = self.client.get(reverse("dashboard:user_list"))
        self.assertEqual(list(response.context["users"]), [self.field])
        self.assertEqual(list(self.client.get(reverse("dashboard:user_list"), {
            "search": self.admin.username,
        }).context["users"]), [])
        for target in (self.admin, self.crhe, self.colleague):
            self.assertEqual(self.edit(target).status_code, 404)
            self.assertEqual(self.reset(target).status_code, 404)
            self.assertEqual(self.client.get(
                reverse("dashboard:user_update", args=[target.pk]),
            ).status_code, 404)
        self.assertEqual(self.edit(self.field, role=Role.ADMINISTRATOR).status_code, 200)
        self.assertEqual(self.edit(self.field, groups=["1"], is_staff="on").status_code, 200)
        self.field.refresh_from_db()
        self.assertEqual(role_for(self.field), Role.FACILITY_STAFF)
        self.assertFalse(self.field.groups.exists())
        self.assertFalse(BulkActionAuditLog.objects.exists())

    def test_crhe_can_reassign_reset_and_change_facility_account_status(self):
        self.client.force_login(self.crhe)
        self.assertRedirects(self.edit(self.field, first_name="New name"), reverse("dashboard:user_list"))
        self.assertRedirects(self.reset(self.field), reverse("dashboard:user_list"))
        self.assertRedirects(self.edit(self.field, is_active=""), reverse("dashboard:user_list"))
        self.field.refresh_from_db()
        self.assertFalse(self.field.is_active)
        self.assertTrue(self.field.check_password("Reset!Larch82-Cove"))
        response = self.client.get(reverse("dashboard:user_list"), {
            "facility": self.second.pk, "status": "inactive",
        })
        self.assertEqual(list(response.context["users"]), [self.field])
        self.assertRedirects(self.edit(self.field), reverse("dashboard:user_list"))
        self.field.refresh_from_db()
        self.assertTrue(self.field.is_active)
        audit = BulkActionAuditLog.objects.filter(actor=self.crhe)
        self.assertTrue({
            "user_facility_reassigned", "user_information_updated", "user_password_reset",
            "user_deactivated", "user_activated",
        }.issubset(set(audit.values_list("event_type", flat=True))))
        log = audit.get(event_type="user_facility_reassigned").details
        self.assertEqual(log["actor_role"], Role.CRHE_STAFF)
        self.assertEqual(log["target_user_id"], self.field.pk)
        self.assertEqual(log["before"]["facility_id"], self.first.pk)
        self.assertEqual(log["after"]["facility_id"], self.second.pk)

    def test_existing_facility_session_loses_old_facility_access_immediately(self):
        field_client = self.client_class()
        field_client.force_login(self.field)
        old_url = reverse("dashboard:feedback_detail", args=[self.old_submission.pk])
        new_url = reverse("dashboard:feedback_detail", args=[self.new_submission.pk])
        self.assertEqual(field_client.get(old_url).status_code, 200)
        self.assertEqual(field_client.get(new_url).status_code, 404)
        self.client.force_login(self.crhe)
        self.assertEqual(self.client.get(old_url).status_code, 200)
        self.assertEqual(self.client.get(new_url).status_code, 200)
        self.assertRedirects(self.edit(self.field), reverse("dashboard:user_list"))
        self.assertEqual(field_client.get(old_url).status_code, 404)
        self.assertEqual(field_client.get(new_url).status_code, 200)
        self.assertEqual(field_client.get(reverse("dashboard:user_list")).status_code, 403)
        self.assertEqual(field_client.post(reverse("dashboard:user_create")).status_code, 403)
        self.assertEqual(field_client.post(reverse("dashboard:user_update", args=[self.field.pk])).status_code, 403)
        self.assertEqual(field_client.post(reverse("dashboard:user_password_reset", args=[self.field.pk])).status_code, 403)

    def test_admin_only_lifecycle_and_configuration_ignore_granted_permissions(self):
        permissions = Permission.objects.filter(content_type__app_label="feedback", codename__in=[
            "soft_delete_feedback", "restore_feedback", "view_deleted_feedback",
        ])
        for user in (self.crhe, self.field):
            user.user_permissions.add(*permissions)
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("dashboard:feedback_deleted")).status_code, 403)
            self.assertEqual(self.client.post(reverse("dashboard:feedback_soft_delete"), {
                "submission_ids": [self.old_submission.pk], "reason": "test",
            }).status_code, 403)
            self.assertEqual(self.client.post(reverse("dashboard:feedback_restore"), {
                "submission_ids": [self.old_submission.pk], "explanation": "Confirmed",
            }).status_code, 403)
            self.assertEqual(self.client.get(reverse("intelligence:configuration")).status_code, 403)
            self.assertEqual(self.client.get(reverse("admin:index")).status_code, 302)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("intelligence:configuration")).status_code, 200)
        self.assertEqual(self.client.post(reverse("admin:auth_user_change", args=[self.field.pk]), {
            "is_superuser": "on",
        }).status_code, 403)

    def test_last_active_administrator_is_protected_and_promotion_requires_new_password(self):
        self.client.force_login(self.admin)
        for changes in ({"is_active": ""}, {"role": Role.CRHE_STAFF}):
            response = self.edit(self.admin, **changes)
            self.assertContains(response, "The last active Administrator")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser and self.admin.is_active)
        field_client = self.client_class()
        field_client.force_login(self.field)
        self.assertRedirects(self.edit(self.field, role=Role.CRHE_STAFF), reverse("dashboard:user_list"))
        self.field.refresh_from_db()
        self.assertEqual(role_for(self.field), Role.CRHE_STAFF)
        self.assertIsNone(self.field.dashboard_profile.facility_id)
        edit_page = self.client.get(reverse("dashboard:user_update", args=[self.field.pk]))
        self.assertTrue(edit_page.context["form"].fields["facility"].disabled)
        self.assertFalse(self.field.has_usable_password())
        self.assertEqual(field_client.get(reverse("dashboard:user_list")).status_code, 302)
        self.assertRedirects(self.reset(self.field), reverse("dashboard:user_list"))
        self.assertTrue(field_client.login(username=self.field.username, password="Reset!Larch82-Cove"))
