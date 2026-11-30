import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone
from django.views import View

from feedback.models import BulkActionAuditLog, Feedback

from .mixins import DashboardAccessMixin, accessible_facilities_for_user
from .roles import is_administrator

SUBMISSIONS_PER_PAGE = 10


def submission_management_context(user, deleted):
    return {
        "deleted_view": deleted,
        "can_view_deleted": is_administrator(user),
        "can_manage_submissions": is_administrator(user),
        "deletion_reasons": Feedback.DeletionReason.choices,
    }


class SubmissionActionForm(forms.Form):
    reason = forms.ChoiceField(choices=Feedback.DeletionReason.choices)
    explanation = forms.CharField(required=False, max_length=500, widget=forms.Textarea)

    def __init__(self, *args, restoring=False, **kwargs):
        super().__init__(*args, **kwargs)
        if restoring:
            del self.fields["reason"]
            self.fields["explanation"].required = True

    def clean(self):
        data = super().clean()
        if data.get("reason") == Feedback.DeletionReason.OTHER and not data.get("explanation"):
            self.add_error("explanation", "Explain why you selected Other.")
        return data


@transaction.atomic
def change_submission_status(actor, ids, *, restoring, reason, explanation):
    if not is_administrator(actor):
        raise PermissionDenied
    actor = get_user_model().objects.select_for_update().filter(pk=actor.pk).first()
    if actor is None or not is_administrator(actor):
        raise PermissionDenied
    queryset = Feedback.objects.filter(
        pk__in=ids, facility__in=accessible_facilities_for_user(actor),
    )
    # Lock before checking state so a concurrent action cannot pass the same check.
    entries = list(queryset.order_by("pk").select_for_update())
    if len(entries) != len(ids) or any(
        not entry.is_active or (entry.deleted_at is not None) != restoring for entry in entries
    ):
        raise ValidationError("The selection contains unavailable submissions. No records were changed.")

    now = timezone.now()
    operation = str(uuid.uuid4()) if len(entries) > 1 else None
    events = []
    for entry in entries:
        entry.deleted_at = None if restoring else now
        entry.deleted_by = None if restoring else actor
        entry.deletion_reason = "" if restoring else reason
        entry.deletion_explanation = "" if restoring else explanation
        events.append(BulkActionAuditLog(
            submission=entry, actor=actor,
            collection_session_id=entry.collection_session_id,
            import_batch_id=entry.import_batch_id,
            event_type="submission_restored" if restoring else "submission_soft_deleted",
            details={
                "actor_username": actor.get_username(),
                "reason": reason,
                "reason_label": Feedback.DeletionReason(reason).label if reason else "",
                "explanation": explanation,
                "previous_status": "deleted" if restoring else "active",
                "new_status": "active" if restoring else "deleted",
                "bulk_operation": operation,
            },
        ))
    Feedback.objects.bulk_update(
        entries, ["deleted_at", "deleted_by", "deletion_reason", "deletion_explanation"],
    )
    BulkActionAuditLog.objects.bulk_create(events)


class SubmissionActionView(DashboardAccessMixin, View):
    restoring = False
    http_method_names = ["post"]

    def post(self, request):
        if not is_administrator(request.user):
            raise PermissionDenied

        destination = "dashboard:feedback_deleted" if self.restoring else "dashboard:feedback_list"
        raw_ids = request.POST.getlist("submission_ids")
        id_field = forms.IntegerField(min_value=1, max_value=2**63 - 1)
        form = SubmissionActionForm(request.POST, restoring=self.restoring)
        try:
            if not 1 <= len(raw_ids) <= SUBMISSIONS_PER_PAGE:
                raise ValidationError(f"Select between 1 and {SUBMISSIONS_PER_PAGE} submissions.")
            ids = {id_field.clean(raw_id) for raw_id in raw_ids}
            if len(ids) != len(raw_ids):
                raise ValidationError("Select each submission only once.")
            if not form.is_valid():
                raise ValidationError(form.errors.as_data())
            change_submission_status(
                request.user, ids, restoring=self.restoring,
                reason=form.cleaned_data.get("reason", ""),
                explanation=form.cleaned_data["explanation"],
            )
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            verb = "restored" if self.restoring else "deleted"
            subject = "Submission" if len(ids) == 1 else f"{len(ids)} submissions"
            messages.success(request, f"{subject} {verb} successfully.")
        return redirect(destination)
