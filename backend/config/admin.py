from django.contrib.admin import AdminSite
from django.contrib.auth.forms import AuthenticationForm

from dashboard.roles import is_administrator


class AdministratorLoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not is_administrator(user):
            raise self.get_invalid_login_error()


class AdministratorSite(AdminSite):
    login_form = AdministratorLoginForm

    def has_permission(self, request):
        return is_administrator(request.user)
