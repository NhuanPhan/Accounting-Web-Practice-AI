from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..models import Company, Membership, PlatformAccess, PlatformAuditEvent
from .access import SYSTEM_MANAGERS, platform_role, require_platform_role
from .forms import AccountActionForm, CompanyStatusForm, OwnerTransferForm
from .services import (
    AccountChangeError, can_manage_status, change_company_status, change_role, change_status, has_other_active_owner,
    transfer_company_owner,
)

User = get_user_model()
Role = PlatformAccess.Role


@login_required
@require_GET
@never_cache
def users(request):
    require_platform_role(request.user)
    accounts = User.objects.select_related("membership__company", "platformaccess").order_by("username", "pk")
    query = request.GET.get("q", "").strip()[:150]
    if query:
        accounts = accounts.filter(Q(username__icontains=query) | Q(email__icontains=query))
    status = request.GET.get("status", "")
    locked = Q(is_active=False) | (Q(membership__company__archived_at__isnull=False)
                                   & ~Q(platformaccess__role__in=SYSTEM_MANAGERS))
    if status == "active":
        accounts = accounts.exclude(locked)
    elif status == "locked":
        accounts = accounts.filter(locked)
    role = request.GET.get("role", "")
    if role == Role.USER:
        accounts = accounts.filter(Q(platformaccess__role=Role.USER) | Q(platformaccess__isnull=True))
    elif role in (Role.OWNER, Role.ADMIN):
        accounts = accounts.filter(platformaccess__role=role)
    companies = list(Company.objects.order_by("name").values("pk", "name"))
    company_id = request.GET.get("company", "")
    if any(str(company["pk"]) == company_id for company in companies):
        accounts = accounts.filter(membership__company_id=company_id)
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "register/administration/users.html", {
        "system_panel": True, "page": Paginator(accounts, 25).get_page(request.GET.get("page")),
        "query": query, "status": status, "role": role, "roles": Role.choices, "companies": companies,
        "company_id": company_id, "filters": params.urlencode(),
    })


@login_required
@require_GET
@never_cache
def user_detail(request, user_id):
    role = require_platform_role(request.user)
    target = get_object_or_404(User.objects.select_related("membership__company", "platformaccess"), pk=user_id)
    target_role = platform_role(target)
    membership = getattr(target, "membership", None)
    company_owner = membership and membership.role == Membership.Role.OWNER
    manage_status = can_manage_status(request.user, target)
    sole_owner = (manage_status and target.is_active and company_owner and not membership.company.archived_at
                  and not has_other_active_owner(membership))
    transfer_form = OwnerTransferForm(target) if role == Role.OWNER and company_owner else None
    change_admin = role == Role.OWNER and target_role != Role.OWNER and (target.is_active or target_role == Role.ADMIN)
    return render(request, "register/administration/user_detail.html", {
        "system_panel": True, "target": target, "target_role": target_role, "membership": membership,
        "can_change_role": change_admin, "can_change_status": manage_status, "sole_owner": sole_owner,
        "can_manage_company": role == Role.OWNER,
        "transfer_form": transfer_form,
        "has_successors": transfer_form is not None and transfer_form.fields["successor"].queryset.exists(),
    })


@login_required
@require_POST
@never_cache
def update_user(request, user_id):
    require_platform_role(request.user)
    target = get_object_or_404(User, pk=user_id)
    form = AccountActionForm(request.POST)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("platform-user", user_id=user_id)

    actor = request.user.pk
    action = form.cleaned_data["action"]
    try:
        if action in {"grant", "revoke"}:
            change_role(actor, target.pk, Role.ADMIN if action == "grant" else Role.USER)
        elif action in {"lock", "unlock"}:
            change_status(actor, target.pk, action == "unlock", form.cleaned_data["reason"])
        else:
            require_platform_role(request.user, owner_only=True)
            transfer = OwnerTransferForm(target, request.POST)
            if not transfer.is_valid():
                raise AccountChangeError("Choose an active member of the same company.")
            transfer_company_owner(actor, target.pk, transfer.cleaned_data["successor"].pk)
    except AccountChangeError as error:
        messages.error(request, gettext(str(error)))
    except User.DoesNotExist as error:
        raise Http404 from error
    else:
        messages.success(request, gettext("Account updated."))
    return redirect("platform-user", user_id=user_id)


@login_required
@require_GET
@never_cache
def audit(request):
    require_platform_role(request.user)
    events = PlatformAuditEvent.objects.all()
    return render(request, "register/administration/audit.html", {
        "system_panel": True, "page": Paginator(events, 25).get_page(request.GET.get("page")),
    })


@login_required
@require_GET
@never_cache
def company_detail(request, company_id):
    role = require_platform_role(request.user)
    company = get_object_or_404(Company, pk=company_id)
    members = Membership.objects.filter(company=company).select_related("user", "user__platformaccess").order_by("user__username")
    return render(request, "register/administration/company_detail.html", {
        "system_panel": True, "target_company": company, "can_change_company": role == Role.OWNER,
        "own_company": role == Role.OWNER and members.filter(user=request.user).exists(),
        "members": Paginator(members, 25).get_page(request.GET.get("page")),
    })


@login_required
@require_POST
@never_cache
def update_company(request, company_id):
    require_platform_role(request.user, owner_only=True)
    form = CompanyStatusForm(request.POST)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("platform-company", company_id=company_id)
    archive = form.cleaned_data["action"] == "archive"
    try:
        change_company_status(request.user.pk, company_id, archive=archive, reason=form.cleaned_data["reason"])
    except (Company.DoesNotExist, User.DoesNotExist) as error:
        raise Http404 from error
    except AccountChangeError as error:
        messages.error(request, gettext(str(error)))
    else:
        messages.success(request, gettext("Company archived.") if archive else gettext("Company restored."))
    return redirect("platform-company", company_id=company_id)
