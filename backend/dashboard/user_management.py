from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import MinimumLengthValidator, get_default_password_validators
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q

from facilities.models import Facility
from feedback.audit import log_bulk_event

from .models import get_or_create_dashboard_profile
from .roles import Role, ROLE_FILTERS, creatable_roles, is_administrator, manageable_roles, role_for

User = get_user_model()
ACCOUNT_FIELDS = ("username", "first_name", "last_name", "email")
ROLE_LEVELS = (Role.FACILITY_STAFF, Role.CRHE_STAFF, Role.ADMINISTRATOR)


class ManagedUserForm(forms.ModelForm):
    role_options = staticmethod(manageable_roles)
    role = forms.ChoiceField()
    facility = forms.ModelChoiceField(
        queryset=Facility.objects.order_by("province", "district", "name"), required=False,
        help_text="Required for Facility Staff. Organisation-wide roles see every facility.",
    )
    is_active = forms.BooleanField(label="Active account", required=False, initial=True)

    class Meta:
        model = User
        fields = (*ACCOUNT_FIELDS, "role", "facility", "is_active")

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.fields["role"].choices = [(role.value, role.label) for role in self.role_options(actor)]
        if self.instance.pk:
            self.initial["role"] = role_for(self.instance)
            profile = getattr(self.instance, "dashboard_profile", None)
            self.initial["facility"] = profile.facility_id if profile else None
        else:
            self.initial["role"] = Role.FACILITY_STAFF
        if self["role"].value() != Role.FACILITY_STAFF:
            self.initial["facility"] = None
            self.fields["facility"].disabled = True

    def clean(self):
        data = super().clean()
        if data.get("role") == Role.FACILITY_STAFF and not data.get("facility"):
            self.add_error("facility", "Select a facility for this account.")
        if not is_administrator(self.actor) and any(
            name in self.data for name in ("is_staff", "is_superuser", "groups", "user_permissions", "is_dashboard_user")
        ):
            raise ValidationError("Administrative account settings cannot be changed here.")
        return data


class ManagedUserCreationForm(ManagedUserForm, UserCreationForm):
    role_options = staticmethod(creatable_roles)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        email = self.fields["email"]
        email.required = True
        email.error_messages["required"] = "Enter an email address."
        email.widget.attrs["autocomplete"] = "email"

    @property
    def minimum_password_length(self):
        return max(
            (validator.min_length for validator in get_default_password_validators()
             if isinstance(validator, MinimumLengthValidator)),
            default=0,
        )

    class Meta(ManagedUserForm.Meta):
        fields = (*ManagedUserForm.Meta.fields, "password1", "password2")


class ManagedUserFilterForm(forms.Form):
    search = forms.CharField(required=False, max_length=150, label="Search users")
    role = forms.ChoiceField(required=False, choices=[("", "All roles"), *Role.choices])
    facility = forms.ModelChoiceField(
        queryset=Facility.objects.order_by("province", "district", "name"), required=False,
        empty_label="All facilities",
    )
    status = forms.ChoiceField(
        required=False, choices=[("", "All statuses"), ("active", "Active"), ("inactive", "Inactive")],
    )

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        if not is_administrator(actor):
            del self.fields["role"]

    def filter(self, queryset):
        if not self.is_valid():
            return queryset
        if search := self.cleaned_data.get("search"):
            queryset = queryset.filter(
                Q(username__icontains=search) | Q(first_name__icontains=search)
                | Q(last_name__icontains=search) | Q(email__icontains=search)
            )
        if role := self.cleaned_data.get("role"):
            queryset = queryset.filter(**ROLE_FILTERS[role])
        if facility := self.cleaned_data.get("facility"):
            queryset = queryset.filter(dashboard_profile__facility=facility)
        if status := self.cleaned_data.get("status"):
            queryset = queryset.filter(is_active=status == "active")
        return queryset


def account_snapshot(user):
    profile = getattr(user, "dashboard_profile", None)
    return {
        "username": user.username,
        "role": role_for(user).value,
        "facility_id": profile.facility_id if profile else None,
        "is_active": user.is_active,
    }


def audit_account(actor, target, event, *, before=None, changed_fields=()):
    after = account_snapshot(target)
    log_bulk_event(
        event, actor=actor,
        details={
            "actor_id": actor.pk,
            "actor_username": actor.get_username(),
            "actor_role": role_for(actor).value,
            "target_user_id": target.pk,
            "before": before,
            "after": after,
            "changed_fields": list(changed_fields),
        },
    )


def save_managed_account(actor, form, *, before=None):
    role = Role(form.cleaned_data["role"])
    allowed_roles = creatable_roles(actor) if before is None else manageable_roles(actor)
    if role not in allowed_roles or (before is not None and before["role"] not in allowed_roles):
        raise PermissionDenied
    active = form.cleaned_data["is_active"]
    if (
        before and before["role"] == Role.ADMINISTRATOR and before["is_active"]
        and (role != Role.ADMINISTRATOR or not active)
        and not User.objects.filter(is_active=True, is_superuser=True).exclude(pk=form.instance.pk).exists()
    ):
        raise ValidationError("The last active Administrator cannot be demoted or deactivated.")

    user = form.save(commit=False)
    user.is_active = active
    user.is_superuser = role == Role.ADMINISTRATOR
    user.is_staff = role != Role.FACILITY_STAFF
    if before:
        fields = [*ACCOUNT_FIELDS, "is_active", "is_staff", "is_superuser"]
        if ROLE_LEVELS.index(role) > ROLE_LEVELS.index(before["role"]):
            # A previous delegated reset may have exposed the old credentials.
            user.set_unusable_password()
            fields.append("password")
        user.save(update_fields=fields)
    else:
        user.save()
    profile = getattr(user, "dashboard_profile", None)
    if profile is None:
        profile = get_or_create_dashboard_profile(user)
        user.dashboard_profile = profile
    profile.facility = form.cleaned_data["facility"]
    if not before or before["role"] != role:
        profile.is_dashboard_user = True
    profile.save(update_fields=["facility", "is_dashboard_user"])

    if before is None:
        audit_account(actor, user, "user_created")
        return user

    after = account_snapshot(user)
    for field, event in (("role", "user_role_changed"), ("facility_id", "user_facility_reassigned")):
        if before[field] != after[field]:
            audit_account(actor, user, event, before=before, changed_fields=[field])
    if before["is_active"] != after["is_active"]:
        event = "user_activated" if active else "user_deactivated"
        audit_account(actor, user, event, before=before, changed_fields=["is_active"])
    changed = [field for field in ACCOUNT_FIELDS if field in form.changed_data]
    if changed:
        audit_account(actor, user, "user_information_updated", before=before, changed_fields=changed)
    return user
