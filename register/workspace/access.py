from contextlib import contextmanager
import re

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.urls import get_script_prefix, reverse, set_script_prefix
from django.utils.translation import gettext

from ..models import Membership


WORKSPACE_PATH = re.compile(r"^/workspaces/([1-9][0-9]{0,17})(/.*)$")
WORKSPACE_PREFIX = re.compile(r"workspaces/[1-9][0-9]{0,17}/$")
GLOBAL_ROUTES = {"admin", "system", "workspaces", "login", "logout", "sign-up", "join-status"}


@contextmanager
def script_prefix(prefix):
    previous = get_script_prefix()
    set_script_prefix(prefix)
    try:
        yield
    finally:
        set_script_prefix(previous)


def global_reverse(name, *args, **kwargs):
    with script_prefix(WORKSPACE_PREFIX.sub("", get_script_prefix())):
        return reverse(name, *args, **kwargs)


def workspace_reverse(company_id, name, *args, **kwargs):
    prefix = WORKSPACE_PREFIX.sub("", get_script_prefix())
    with script_prefix(f"{prefix}workspaces/{company_id}/"):
        return reverse(name, *args, **kwargs)


def available_memberships(user):
    return Membership.objects.select_related("company").filter(
        user=user, disabled_at__isnull=True, company__archived_at__isnull=True,
    )


def requested_membership(request):
    if not request.user.is_authenticated:
        return None
    if hasattr(request, "_requested_membership"):
        return request._requested_membership
    matches = Membership.objects.select_related("company").filter(user=request.user)
    company_id = getattr(request, "workspace_id", None)
    if company_id is not None:
        membership = matches.filter(company_id=company_id).first()
    else:
        choices = list(matches.order_by("pk")[:2])
        request.workspace_selection_required = len(choices) > 1
        membership = choices[0] if len(choices) == 1 else None
    request._requested_membership = membership
    return membership


def membership_for(request, write=False, owner=False, people=False):
    membership = requested_membership(request)
    if membership is None:
        if getattr(request, "workspace_selection_required", False):
            raise PermissionDenied(gettext("Choose a company workspace before continuing."))
        raise PermissionDenied(gettext("Ask your administrator to add you to a company workspace."))
    if membership.company.archived_at:
        raise PermissionDenied(gettext("This company workspace is archived. Contact your system administrator."))
    if membership.disabled_at or not request.user.is_active:
        raise PermissionDenied(gettext("Your access to this company is disabled."))
    request.workspace_member = membership
    if ((owner and not membership.can_manage) or (write and not membership.can_process)
            or (people and not membership.can_manage_people)):
        raise PermissionDenied(gettext("Your workspace role does not allow this action."))
    return membership


def company_for(request, write=False, owner=False, people=False):
    return membership_for(request, write=write, owner=owner, people=people).company


def workspace_context(get_response):
    """Keep a company in the URL and in URLs reversed during that request."""
    def middleware(request):
        match = WORKSPACE_PATH.fullmatch(request.path_info)
        if not match:
            if (request.path_info == "/" and request.method in {"GET", "HEAD"}
                    and request.user.is_authenticated
                    and requested_membership(request) is None
                    and getattr(request, "workspace_selection_required", False)):
                return redirect(global_reverse("workspace-chooser"))
            return get_response(request)
        company_id, path = match.groups()
        if path.split("/", maxsplit=2)[1] in GLOBAL_ROUTES:
            raise Http404
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), global_reverse("login"))
        request.workspace_id = int(company_id)
        membership_for(request)
        request.path_info = path
        with script_prefix(f"{get_script_prefix()}workspaces/{company_id}/"):
            return get_response(request)
    return middleware
