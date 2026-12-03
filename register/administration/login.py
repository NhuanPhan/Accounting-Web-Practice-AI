from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext as _

from ..models import PlatformAccess
from .access import company_blocks_sign_in, platform_role


class SmartLedgerAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if company_blocks_sign_in(user):
            raise ValidationError(_("This company workspace is archived. Contact your system administrator."),
                                  code="company_archived")


class SmartLedgerLoginView(LoginView):
    authentication_form = SmartLedgerAuthenticationForm

    def get_default_redirect_url(self):
        if platform_role(self.request.user) != PlatformAccess.Role.USER:
            return reverse("platform-users")
        if not hasattr(self.request.user, "membership") and hasattr(self.request.user, "join_request"):
            return reverse("join-status")
        return super().get_default_redirect_url()
