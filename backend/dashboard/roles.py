from django.db import models


class Role(models.TextChoices):
    ADMINISTRATOR = "administrator", "Administrator"
    CRHE_STAFF = "crhe_staff", "CRHE Staff"
    FACILITY_STAFF = "facility_staff", "Facility Staff"


ROLE_FILTERS = {
    Role.ADMINISTRATOR: {"is_superuser": True},
    Role.CRHE_STAFF: {"is_superuser": False, "is_staff": True},
    Role.FACILITY_STAFF: {"is_superuser": False, "is_staff": False},
}


def role_for(user):
    if user.is_superuser:
        return Role.ADMINISTRATOR
    return Role.CRHE_STAFF if user.is_staff else Role.FACILITY_STAFF


def is_administrator(user):
    return user.is_authenticated and user.is_active and role_for(user) == Role.ADMINISTRATOR


def has_organisation_access(user):
    return user.is_authenticated and user.is_active and role_for(user) != Role.FACILITY_STAFF


def manageable_roles(actor):
    if is_administrator(actor):
        return tuple(Role)
    if has_organisation_access(actor):
        return (Role.FACILITY_STAFF,)
    return ()


def creatable_roles(actor):
    roles = manageable_roles(actor)
    if roles == (Role.FACILITY_STAFF,):
        return (Role.CRHE_STAFF, Role.FACILITY_STAFF)
    return roles


def manageable_users(actor, queryset):
    roles = manageable_roles(actor)
    if Role.ADMINISTRATOR in roles:
        return queryset
    if Role.FACILITY_STAFF in roles:
        return queryset.filter(**ROLE_FILTERS[Role.FACILITY_STAFF])
    return queryset.none()
