from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, Exists, OuterRef, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..models import Company, CompanyCreationRequest, CompanyJoinRequest, Membership, PlatformAccess, PlatformAuditEvent
from ..search import search_contains
from ..table_sort import sort_table
from ..workspace.membership import can_grant_company_role, decide_join_request, is_company_manager, set_company_role
from .access import SYSTEM_MANAGERS, platform_role, require_platform_role
from .activity import render_activity
from .company_removal import company_inventory, remove_company, remove_queued_company_files, require_removable, sign_confirmation
from .forms import AccountActionForm, CompanyStatusForm, MemberLimitForm, OwnerTransferForm
from .notifications import pending_join_request_count
from .provisioning import issue_company_code, pending_company_code_requests
from .services import (
    AccountChangeError, active_company_ownerships, can_manage_status, change_company_status, change_role, change_status,
    has_other_active_owner, set_member_limit, sole_membership, transfer_company_owner,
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
        pending_only = request.GET.get("status") == "pending"
        accounts = User.objects.select_related("platformaccess")
        applications = ordered_applications()
        requested_company = request.GET.get("requested_company", "")
        if requested_company.isascii() and requested_company.isdigit() and len(requested_company) <= 18:
            applications = applications.filter(company_id=int(requested_company))
        else:
            requested_company = ""
        for_user = applications.filter(user_id=OuterRef("pk"))
        accounts = accounts.alias(
            has_pending_application=Exists(for_user.filter(status=CompanyJoinRequest.Status.PENDING,
                                                           company__isnull=False)),
            requested_company_name=Subquery(for_user.values("company__name")[:1]),
        ).prefetch_related(Prefetch("join_requests", queryset=applications, to_attr="ordered_join_requests"))
        if not pending_only:
            accounts = accounts.filter(membership__isnull=True)
        if requested_company:
            accounts = accounts.filter(Exists(for_user))
        accounts, filters = filter_accounts(request, accounts)
        return render(request, "register/administration/users.html", {
            **filters, "system_panel": True,
            "pending_only": filters["status"] == "pending",
            "requested_company": requested_company,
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
            search_contains(query, "user__username", "user__email")
        )
        companies = companies.filter(search_contains(query, "name") | Q(Exists(members)))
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
        "pending_joins": pending_join_request_count(),
        "pending_codes": pending_company_code_requests().count(),
    })


def locked_accounts(company=None):
    locked = Q(is_active=False)
    if company is not None:
        locked |= Q(workspace_disabled=True)
        if company.archived_at:
            locked |= ~Q(platformaccess__role__in=SYSTEM_MANAGERS)
    return locked


def ordered_applications():
    return CompanyJoinRequest.objects.select_related("company").order_by(
        Case(When(status=CompanyJoinRequest.Status.PENDING, then=Value(0)), default=Value(1)), "-pk",
    )


def filter_accounts(request, accounts, *, company=None):
    query = request.GET.get("q", "").strip()[:150]
    if query:
        matches = search_contains(query, "username", "email")
        if company is None:
            matches |= search_contains(query, "requested_company_name")
        accounts = accounts.filter(matches)
    status = request.GET.get("status", "")
    locked = locked_accounts(company)
    pending = Q(has_pending_application=True) if company is None else Q(pk__in=[])
    if status == "active":
        accounts = accounts.exclude(locked | pending)
    elif status == "locked":
        accounts = accounts.filter(locked)
    elif company is None and status == "pending":
        accounts = accounts.filter(pending).exclude(locked)
    role = request.GET.get("role", "")
    if role == Role.USER:
        accounts = accounts.filter(Q(platformaccess__role=Role.USER) | Q(platformaccess__isnull=True))
    elif role in (Role.OWNER, Role.ADMIN):
        accounts = accounts.filter(platformaccess__role=role)
    accounts = accounts.alias(
        role_sort=Coalesce("platformaccess__role", Value(Role.USER)),
        locked_rank=Case(When(locked, then=Value(2)), When(pending, then=Value(1)), default=Value(0)),
    )
    columns = {"username": Lower("username"), "role": "role_sort", "status": "locked_rank"}
    if company is not None:
        columns["company_role"] = "workspace_role"
    else:
        columns["last_login"] = "last_login"
        columns["company"] = Lower("requested_company_name")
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
    target = get_object_or_404(User.objects.select_related("platformaccess"), pk=user_id)
    target_role = platform_role(target)
    memberships = list(Membership.objects.filter(user=target).select_related("company").order_by("company__name", "pk"))
    selected_company = request.GET.get("company")
    if selected_company is not None:
        membership = next((item for item in memberships if str(item.company_id) == selected_company), None)
        if membership is None:
            raise Http404
    else:
        membership = memberships[0] if len(memberships) == 1 else None
    company_owner = membership and membership.role == Membership.Role.OWNER
    manage_status = can_manage_status(request.user, target)
    sole_owner = (manage_status and target.is_active
                  and any(not has_other_active_owner(owner) for owner in active_company_ownerships(target)))
    all_archived = bool(memberships) and all(item.company.archived_at for item in memberships)
    transfer_form = OwnerTransferForm(target, membership) if role == Role.OWNER and company_owner else None
    change_admin = role == Role.OWNER and target_role != Role.OWNER and (target.is_active or target_role == Role.ADMIN)
    applications = ordered_applications().filter(user=target)
    selected_application = request.GET.get("application", "")
    if selected_application:
        if not selected_application.isascii() or not selected_application.isdigit() or len(selected_application) > 18:
            raise Http404
        application = get_object_or_404(applications, pk=int(selected_application))
    else:
        application = (applications.filter(status=CompanyJoinRequest.Status.PENDING).first()
                       if memberships else applications.first())
    review_company = (application.company if application and application.status == CompanyJoinRequest.Status.PENDING
                      else None)
    if application and not memberships and target_role == Role.USER:
        change_admin = False
    return render(request, "register/administration/user_detail.html", {
        "system_panel": True, "target": target, "target_role": target_role, "membership": membership,
        "memberships": memberships, "all_archived": all_archived,
        "application": application, "other_applications": applications.filter(
            status=CompanyJoinRequest.Status.PENDING, company__isnull=False,
        ).exclude(pk=application.pk) if application else (),
        "review_company": review_company,
        "can_review_join": bool(review_company and not review_company.archived_at
                                and is_company_manager(request.user, review_company.pk, owner_only=True)),
        "review_company_is_full": bool(review_company and Membership.objects.filter(
            company=review_company,
        ).count() >= review_company.max_members),
        "can_change_role": change_admin, "can_change_status": manage_status, "sole_owner": sole_owner,
        "can_manage_company": role == Role.OWNER,
        "can_change_company_role": bool(manage_status and membership and not company_owner
                                        and not membership.company.archived_at
                                        and can_grant_company_role(request.user, membership.company_id)),
        "company_owner": company_owner,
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
    company_id = form.cleaned_data["company"]
    detail_url = reverse("platform-user", kwargs={"user_id": user_id}, query={"company": company_id} if company_id else None)
    try:
        if action in {"grant", "revoke"}:
            change_role(actor, target.pk, Role.ADMIN if action == "grant" else Role.USER)
        elif action in {"lock", "unlock"}:
            change_status(actor, target.pk, action == "unlock", form.cleaned_data["reason"])
        elif action in {"company_grant", "company_revoke"}:
            set_company_role(actor, target.pk, Membership.Role.ADMIN if action == "company_grant" else Membership.Role.PROCESSOR,
                             company_id=company_id)
        elif action in {"approve_join", "decline_join"}:
            applications = CompanyJoinRequest.objects.filter(
                user=target, company__isnull=False, status=CompanyJoinRequest.Status.PENDING,
            )
            application_id = form.cleaned_data["application"]
            if application_id is not None:
                application = get_object_or_404(applications, pk=application_id)
            else:
                matches = list(applications[:2])
                if len(matches) != 1:
                    raise Http404
                application = matches[0]
            approve = action == "approve_join"
            decide_join_request(actor, application.company_id, application.pk, approve=approve)
            messages.success(request, gettext("Join request approved.") if approve else gettext("Join request declined."))
            return redirect("platform-user", user_id=user_id)
        else:
            require_platform_role(request.user, owner_only=True)
            membership = (Membership.objects.filter(user=target, company_id=company_id).first()
                          if company_id is not None else sole_membership(target))
            transfer = OwnerTransferForm(target, membership, request.POST)
            if not transfer.is_valid():
                raise AccountChangeError("Choose an active member of the same company.")
            transfer_company_owner(actor, target.pk, transfer.cleaned_data["successor"].pk, company_id=company_id)
    except AccountChangeError as error:
        messages.error(request, gettext(str(error)))
    except (User.DoesNotExist, Company.DoesNotExist, CompanyJoinRequest.DoesNotExist) as error:
        raise Http404 from error
    else:
        messages.success(request, gettext("Account updated."))
    return redirect(detail_url)


@login_required
@require_GET
@never_cache
def audit(request):
    require_platform_role(request.user)
    return render_activity(request, PlatformAuditEvent.objects.all(), reverse("platform-audit"))


@login_required
@require_GET
@never_cache
def company_activity(request, company_id):
    require_platform_role(request.user, owner_only=True)
    company = get_object_or_404(Company, pk=company_id)
    return render_activity(
        request, PlatformAuditEvent.objects.filter(company=company),
        reverse("platform-company-activity", args=[company.pk]), company=company,
        back_url=reverse("platform-company", args=[company.pk]),
    )


@login_required
@require_GET
@never_cache
def company_creation_codes(request):
    require_platform_role(request.user)
    applications = CompanyCreationRequest.objects.select_related("creation_code")
    return render(request, "register/administration/company_codes.html", {
        "system_panel": True, "page": Paginator(applications, MANAGED_PAGE_SIZE).get_page(request.GET.get("page")),
        "now": timezone.now(),
    })


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
@sensitive_variables("code")
def company_code_request(request, request_id):
    role = require_platform_role(request.user, owner_only=request.method == "POST")
    application = get_object_or_404(CompanyCreationRequest.objects.select_related("creation_code"), pk=request_id)
    code = None
    if request.method == "POST":
        try:
            code = issue_company_code(request.user.pk, request_id, replace=request.POST.get("action") == "replace")
        except AccountChangeError as error:
            messages.error(request, str(error))
            return redirect("platform-company-code-request", request_id=request_id)
        application.refresh_from_db()
    return render(request, "register/administration/company_code_request.html", {
        "system_panel": True, "application": application, "code": code, "now": timezone.now(),
        "can_issue_code": role == Role.OWNER,
    })


@login_required
@require_GET
@never_cache
def company_detail(request, company_id):
    role = require_platform_role(request.user)
    company = get_object_or_404(Company, pk=company_id)
    member = Membership.objects.filter(company=company, user_id=OuterRef("pk"))
    accounts = User.objects.filter(membership__company=company).select_related("platformaccess").alias(
        workspace_role=Subquery(member.values("role")),
        workspace_disabled=Exists(member.filter(disabled_at__isnull=False)),
    ).prefetch_related(Prefetch(
        "memberships", queryset=Membership.objects.filter(company=company), to_attr="workspace_memberships",
    ))
    totals = accounts.aggregate(
        total=Count("pk"), locked=Count("pk", filter=locked_accounts(company)),
        enabled=Count("pk", filter=Q(is_active=True, workspace_disabled=False)),
    )
    members, filters = filter_accounts(request, accounts, company=company)
    page = Paginator(members, MANAGED_PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "register/administration/company_detail.html", {
        **filters, "system_panel": True, "target_company": company, "can_change_company": role == Role.OWNER,
        "own_company": role == Role.OWNER and accounts.filter(pk=request.user.pk).exists(),
        "page": page, "member_count": totals["total"], "active_count": totals["total"] - totals["locked"],
        "over_member_limit": totals["total"] > company.max_members,
        "restored_active_count": totals["enabled"],
        "member_limit_form": MemberLimitForm(initial={"max_members": company.max_members}) if role == Role.OWNER else None,
        "locked_count": totals["locked"],
        "pending_count": company.join_requests.filter(status=CompanyJoinRequest.Status.PENDING, user__is_active=True).count(),
    })


@login_required
@require_POST
@never_cache
def update_member_limit(request, company_id):
    require_platform_role(request.user, owner_only=True)
    get_object_or_404(Company, pk=company_id)
    form = MemberLimitForm(request.POST)
    if form.is_valid():
        try:
            if set_member_limit(request.user.pk, company_id, form.cleaned_data["max_members"]):
                messages.success(request, gettext("Member limit updated."))
        except (Company.DoesNotExist, User.DoesNotExist) as error:
            raise Http404 from error
    else:
        for error in form.errors["max_members"]:
            messages.error(request, error)
    return redirect("platform-company", company_id=company_id)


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
                               confirmed=request.POST.get("confirm_remove") == "yes")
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
