from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, Exists, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower, NullIf
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..models import Company, Membership, PlatformAccess, PlatformAuditEvent
from ..table_sort import sort_table
from .access import SYSTEM_MANAGERS, platform_role, require_platform_role
from .company_removal import company_inventory, remove_company, remove_queued_company_files, require_removable, sign_confirmation
from .forms import AccountActionForm, CompanyStatusForm, OwnerTransferForm
from .services import (
    AccountChangeError, can_manage_status, change_company_status, change_role, change_status, has_other_active_owner,
    transfer_company_owner,
)

User = get_user_model()
Role = PlatformAccess.Role
MANAGED_PAGE_SIZE = 6


@login_required
@require_GET
@never_cache
def users(request):
    require_platform_role(request.user)
    company_id = request.GET.get("company", "")
    if company_id.isascii() and company_id.isdigit() and len(company_id) <= 18:
        return company_detail(request, int(company_id))
    if company_id == "unassigned":
        accounts = User.objects.filter(membership__isnull=True).select_related("platformaccess")
        accounts, filters = filter_accounts(request, accounts)
        return render(request, "register/administration/users.html", {
            **filters, "system_panel": True,
            "page": Paginator(accounts, MANAGED_PAGE_SIZE).get_page(request.GET.get("page")),
        })

    query = request.GET.get("q", "").strip()[:150]
    status = request.GET.get("status", "")
    owners = Membership.objects.filter(role=Membership.Role.OWNER).order_by(Lower("user__username"), "user_id")
    companies = Company.objects.annotate(member_count=Count("membership")).alias(
        first_owner=Subquery(owners.filter(company_id=OuterRef("pk")).values("user__username")[:1]),
        archived_rank=Case(When(archived_at__isnull=True, then=Value(0)), default=Value(1)),
    ).prefetch_related(Prefetch("membership_set", queryset=owners.select_related("user"), to_attr="company_owners"))
    if query:
        members = Membership.objects.filter(company_id=OuterRef("pk")).filter(
            Q(user__username__icontains=query) | Q(user__email__icontains=query)
        )
        companies = companies.filter(Q(name__icontains=query) | Q(Exists(members)))
    if status in {"active", "archived"}:
        companies = companies.filter(archived_at__isnull=status == "active")
    companies, sort = sort_table(
        companies, request.GET.get("sort", ""),
        {"name": Lower("name"), "owner": Lower("first_owner"), "members": "member_count", "status": "archived_rank"},
        default="name", aliases={"name_desc": "-name"},
    )
    return render(request, "register/administration/companies.html", {
        "system_panel": True, "page": Paginator(companies, MANAGED_PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, "status": status, "sort": sort,
        "unassigned_count": User.objects.filter(membership__isnull=True).count(),
    })


def locked_accounts():
    return Q(is_active=False) | (Q(membership__company__archived_at__isnull=False)
                                & ~Q(platformaccess__role__in=SYSTEM_MANAGERS))


def filter_accounts(request, accounts, *, company_members=False):
    query = request.GET.get("q", "").strip()[:150]
    if query:
        accounts = accounts.filter(Q(username__icontains=query) | Q(email__icontains=query))
    status = request.GET.get("status", "")
    locked = locked_accounts()
    if status == "active":
        accounts = accounts.exclude(locked)
    elif status == "locked":
        accounts = accounts.filter(locked)
    role = request.GET.get("role", "")
    if role == Role.USER:
        accounts = accounts.filter(Q(platformaccess__role=Role.USER) | Q(platformaccess__isnull=True))
    elif role in (Role.OWNER, Role.ADMIN):
        accounts = accounts.filter(platformaccess__role=role)
    accounts = accounts.alias(
        role_sort=Coalesce("platformaccess__role", Value(Role.USER)),
        locked_rank=Case(When(locked, then=Value(1)), default=Value(0)),
    )
    columns = {"username": Lower("username"), "role": "role_sort", "status": "locked_rank"}
    if company_members:
        columns["company_role"] = "membership__role"
    else:
        columns["last_login"] = "last_login"
    accounts, sort = sort_table(accounts, request.GET.get("sort", ""), columns, default="username",
                                aliases={"username_desc": "-username", "login": "-last_login"})
    return accounts, {
        "query": query, "status": status, "role": role, "roles": Role.choices, "sort": sort,
    }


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
    query = request.GET.get("q", "").strip()[:150]
    user = request.GET.get("user", "").strip()[:150]
    action = request.GET.get("action", "")
    if query:
        events = events.filter(Q(actor_name__icontains=query) | Q(target_name__icontains=query)
                               | Q(reason__icontains=query))
    if user:
        named = Q(actor_name__icontains=user)
        if user.casefold() in str(gettext("Server operator")).casefold():
            named |= Q(actor_name="")
        events = events.filter(named)
    if action in PlatformAuditEvent.Action.values:
        events = events.filter(action=action)
    events, sort = sort_table(
        events, request.GET.get("sort", ""),
        {"date": "created_at", "user": Lower(Coalesce(NullIf("actor_name", Value("")), Value(gettext("Server operator")))),
         "target": Lower("target_name"), "action": "action", "reason": Lower("reason")},
        default="-date", aliases={"oldest": "date"},
    )
    return render(request, "register/administration/audit.html", {
        "system_panel": True, "page": Paginator(events, MANAGED_PAGE_SIZE).get_page(request.GET.get("page")),
        "query": query, "audit_user": user, "action": action, "actions": PlatformAuditEvent.Action.choices, "sort": sort,
    })


@login_required
@require_GET
@never_cache
def company_detail(request, company_id):
    role = require_platform_role(request.user)
    company = get_object_or_404(Company, pk=company_id)
    accounts = User.objects.filter(membership__company=company).select_related("membership__company", "platformaccess")
    totals = accounts.aggregate(total=Count("pk"), locked=Count("pk", filter=locked_accounts()))
    members, filters = filter_accounts(request, accounts, company_members=True)
    page = Paginator(members, MANAGED_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "register/administration/company_detail.html", {
        **filters, "system_panel": True, "target_company": company, "can_change_company": role == Role.OWNER,
        "own_company": role == Role.OWNER and accounts.filter(pk=request.user.pk).exists(),
        "page": page, "member_count": totals["total"], "active_count": totals["total"] - totals["locked"],
        "locked_count": totals["locked"],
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


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def remove_archived_company(request, company_id):
    require_platform_role(request.user, owner_only=True)
    company = get_object_or_404(Company, pk=company_id)
    require_removable(request.user, company)
    inventory = company_inventory(company)
    contains_data = any(inventory.values())
    confirmation = ""
    if request.method == "POST":
        step = request.POST.get("step")
        if step == "backup":
            if request.POST.get("backup") == "yes":
                confirmation = sign_confirmation(request.user, company, inventory, backup_confirmed=True)
            else:
                messages.error(request, gettext("Confirm that you have backed up the company data."))
        elif step == "remove":
            try:
                remove_company(request.user.pk, company_id, request.POST.get("confirmation", ""),
                               request.POST.get("company_name", ""))
            except AccountChangeError as error:
                messages.error(request, str(error))
            except Company.DoesNotExist as error:
                raise Http404 from error
            else:
                remaining = remove_queued_company_files(company_id)
                if remaining:
                    messages.warning(request, gettext("Company removed. Some files are still queued for removal."))
                else:
                    messages.success(request, gettext("Company removed permanently."))
                return redirect("platform-users")
    if not contains_data:
        confirmation = sign_confirmation(request.user, company, inventory, backup_confirmed=False)
    return render(request, "register/administration/remove_company.html", {
        "system_panel": True, "target_company": company, "inventory": inventory,
        "contains_data": contains_data, "confirmation": confirmation,
    })
