from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext as _

from ..models import Membership, PlatformAccess
from ..workspace.access import global_reverse
from .access import company_blocks_sign_in, platform_role


class SmartLedgerAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if company_blocks_sign_in(user):
            if Membership.objects.filter(user=user, company__archived_at__isnull=True).exists():
                raise ValidationError(_("Your access to this company is disabled."), code="company_access_disabled")
            raise ValidationError(_("This company workspace is archived. Contact your system administrator."),
                                  code="company_archived")


class SmartLedgerLoginView(LoginView):
    authentication_form = SmartLedgerAuthenticationForm

    def get_default_redirect_url(self):
        if platform_role(self.request.user) != PlatformAccess.Role.USER:
            return reverse("platform-users")
        memberships = list(self.request.user.memberships.values_list("pk", flat=True)[:2])
        if len(memberships) > 1:
            return global_reverse("workspace-chooser")
        if not memberships and self.request.user.join_requests.exists():
            return reverse("join-status")
        return super().get_default_redirect_url()
