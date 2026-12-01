from django.contrib.auth.views import LoginView
from django.urls import reverse

from ..models import PlatformAccess
from .access import platform_role


class SmartLedgerLoginView(LoginView):
    def get_default_redirect_url(self):
        if platform_role(self.request.user) != PlatformAccess.Role.USER:
            return reverse("platform-users")
        return super().get_default_redirect_url()
