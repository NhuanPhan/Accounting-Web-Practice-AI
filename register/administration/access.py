from django.contrib.auth import logout
from django.contrib.auth.signals import user_logged_in
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.utils.translation import gettext as _

from ..models import Membership, PlatformAccess

SESSION_VERSION = "smartledger_session_version"
SYSTEM_MANAGERS = {PlatformAccess.Role.OWNER, PlatformAccess.Role.ADMIN}


def platform_role(user):
    if not user.is_authenticated:
        return PlatformAccess.Role.USER
    access = getattr(user, "platformaccess", None)
    return access.role if access else PlatformAccess.Role.USER


def require_platform_role(user, *, owner_only=False):
    role = platform_role(user)
    if not user.is_active or role not in SYSTEM_MANAGERS:
        raise PermissionDenied(_("Only the system owner and system admins can open user administration."))
    if owner_only and role != PlatformAccess.Role.OWNER:
        raise PermissionDenied(_("Only the system owner can perform this action."))
    return role


def company_blocks_sign_in(user):
    if platform_role(user) in SYSTEM_MANAGERS:
        return False
    memberships = Membership.objects.filter(user=user)
    return not memberships.filter(
        company__archived_at__isnull=True, disabled_at__isnull=True,
    ).exists() and memberships.exists()


def session_version(user):
    access = getattr(user, "platformaccess", None)
    return access.session_version if access else 0


@receiver(user_logged_in, dispatch_uid="register_platform_session_version")
def remember_session_version(sender, request, user, **kwargs):
    if request is not None:
        request.session[SESSION_VERSION] = session_version(user)


def disallow_revoked_sessions(get_response):
    def middleware(request):
        if request.user.is_authenticated and (
            request.session.get(SESSION_VERSION, 0) != session_version(request.user) or company_blocks_sign_in(request.user)
        ):
            logout(request)
        return get_response(request)

    return middleware
