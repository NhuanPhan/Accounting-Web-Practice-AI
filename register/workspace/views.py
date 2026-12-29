from datetime import timedelta
from secrets import token_urlsafe

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..administration.access import platform_role
from ..administration.forms import AccountActionForm
from ..administration.notifications import pending_join_request_count
from ..administration.services import AccountChangeError, audit_account_change, can_manage_company_account, change_status, locked_users
from ..models import Company, CompanyJoinRequest, Invitation, Membership, PlatformAccess, PlatformAuditEvent
from ..search import search_contains
from ..table_sort import sort_table
from .access import available_memberships, company_for, global_reverse, membership_for, requested_membership, workspace_reverse
from .forms import (
    COMPANY_ROLES, CalculationSettingsForm, CompanyNameForm, ExistingAccountInvitationForm,
    InvoiceApprovalSettingsForm, ProfileForm, RoleForm, TaxIdentifierForm,
)
from .membership import (
    decide_join_request, pending_company_requests, rename_company, set_company_role, set_invoice_approval_mode,
    set_tax_identifier,
)
from .registration import claim_invitation, hash_code

User = get_user_model()


@never_cache
def permission_denied(request, exception):
    membership = requested_membership(request)
    company = membership.company if membership else None
    archived = company is not None and company.archived_at is not None
    workspace = company if membership and not archived and not membership.disabled_at else None
    return render(request, "register/workspace/permission_denied.html", {
        "company": workspace,
        "system_panel": not workspace and platform_role(request.user) in {PlatformAccess.Role.OWNER, PlatformAccess.Role.ADMIN},
        "reason": str(exception),
        "has_join_request": request.user.is_authenticated and not request.user.memberships.exists()
        and request.user.join_requests.exists(),
    }, status=403)


@sensitive_post_parameters("invite")
@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def workspace_chooser(request):
    form = ExistingAccountInvitationForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            with transaction.atomic():
                user = locked_users(request.user.pk)[request.user.pk]
                if not user.is_active:
                    raise PermissionDenied
                claimed = claim_invitation(form.cleaned_data["invite"])
                if not claimed:
                    raise AccountChangeError(_("This invitation is no longer available."))
                company, role = claimed
                if Membership.objects.filter(user=user, company=company).exists():
                    raise AccountChangeError(_("This account already belongs to the company."))
                if pending_company_requests(company).filter(user=user).exists():
                    raise AccountChangeError(_("A request is already waiting for this company."))
                CompanyJoinRequest.objects.create(user=user, company=company, requested_role=role)
                audit_account_change(user, user, PlatformAuditEvent.Action.REQUEST_JOIN, after=role, company=company)
        except AccountChangeError as error:
            form.add_error("invite", str(error))
        else:
            messages.success(request, _("Join request sent. The company owner will review it."))
            return redirect(global_reverse("workspace-chooser"))
    memberships = available_memberships(request.user).order_by("company__name", "company_id")
    return render(request, "register/workspace/choose.html", {
        "invitation_form": form,
        "choices": [(member, workspace_reverse(member.company_id, "register")) for member in memberships],
        "requests": request.user.join_requests.filter(status=CompanyJoinRequest.Status.PENDING).select_related("company"),
    })


@sensitive_post_parameters()
@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def profile(request):
    if request.method == "POST" and request.POST.get("action") == "password":
        return change_password(request)
    member = membership_for(request)
    company = member.company
    details = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if details.is_valid():
        details.save()
        messages.success(request, _("Profile updated."))
        return redirect("profile")
    return render(request, "register/workspace/profile.html", {
        "company": company, "details": details,
        "settings_form": CalculationSettingsForm(instance=company) if member.can_manage else None,
        "approval_settings": InvoiceApprovalSettingsForm(initial={"approval_mode": company.approval_mode})
        if member.role == Membership.Role.OWNER else None,
        "tax_settings": TaxIdentifierForm(initial={"tax_identifier": company.tax_identifier})
        if member.role == Membership.Role.OWNER else None,
    })


@sensitive_post_parameters()
@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def change_password(request):
    company = company_for(request)
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None, label_suffix="")
    form.fields["old_password"].label = _("Current password")
    form.fields["old_password"].widget.attrs.pop("autofocus", None)
    form.fields["new_password2"].label = _("Confirm new password")
    if form.is_valid():
        form.save()
        update_session_auth_hash(request, request.user)
        messages.success(request, _("Password updated."))
        return redirect("profile")
    return render(request, "register/workspace/change_password.html", {"company": company, "password": form})


@login_required
@require_POST
def calculation_settings(request):
    company = company_for(request, owner=True)
    settings = CalculationSettingsForm(request.POST, instance=company)
    if settings.is_valid():
        settings.save()
        messages.success(request, _("Calculation settings saved."))
    return redirect("profile")


@login_required
@require_POST
def invoice_approval_settings(request):
    member = membership_for(request)
    company = member.company
    if member.role != Membership.Role.OWNER:
        raise PermissionDenied
    form = InvoiceApprovalSettingsForm(request.POST)
    if form.is_valid():
        set_invoice_approval_mode(request.user.pk, company.pk, form.cleaned_data["approval_mode"])
        messages.success(request, _("Invoice approval mode saved."))
    else:
        messages.error(request, _("Select an available invoice approval mode."))
    return redirect("profile")


@login_required
@require_POST
def company_tax_settings(request):
    member = membership_for(request)
    company = member.company
    if member.role != Membership.Role.OWNER:
        raise PermissionDenied
    form = TaxIdentifierForm(request.POST)
    if form.is_valid():
        set_tax_identifier(request.user.pk, company.pk, form.cleaned_data["tax_identifier"])
        messages.success(request, _("Workspace tax identifier saved."))
    else:
        for error in form.errors.get("tax_identifier", []):
            messages.error(request, error)
    return redirect("profile")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def people(request):
    company = company_for(request, people=True)
    form = RoleForm(request.POST if request.method == "POST" else None)
    code = ""
    if request.method == "POST" and form.is_valid():
        code = token_urlsafe(24)
        invitation_role = form.cleaned_data["role"]
        with transaction.atomic():
            Invitation.objects.create(company=company, role=invitation_role,
                                      code_hash=hash_code(code), expires_at=timezone.now() + timedelta(days=7))
            PlatformAuditEvent.objects.create(
                actor=request.user, actor_name=request.user.username, company=company, target_name=company.name,
                action=PlatformAuditEvent.Action.ISSUE_INVITATION, after=invitation_role,
            )
    members = Membership.objects.filter(company=company).select_related("user__platformaccess")
    member_count = members.count()
    query = request.GET.get("q", "").strip()[:150]
    role = request.GET.get("role", "")
    if query:
        members = members.filter(search_contains(query, "user__username", "user__email"))
    if role in Membership.Role.values:
        members = members.filter(role=role)
    members, sort = sort_table(
        members, request.GET.get("sort", ""), {"username": Lower("user__username"), "role": "role"},
        default="username", aliases={"username_desc": "-username"},
    )
    current = request.workspace_member
    page = Paginator(members, 6).get_page(request.GET.get("page"))
    for member in page:
        member.can_change_status = can_manage_company_account(current, member)
        member.can_change_role = current.can_manage and member.can_change_status
    return render(request, "register/workspace/people.html", {
        "company": company, "members": page,
        "company_name_form": CompanyNameForm(initial={"name": company.name}) if current.role == Membership.Role.OWNER else None,
        "role_choices": COMPANY_ROLES, "member_roles": Membership.Role.choices, "form": form, "code": code,
        "member_count": member_count, "query": query, "role": role, "sort": sort,
        "pending_joins": pending_join_request_count(company),
    })


@login_required
@require_POST
def update_company_name(request):
    company = company_for(request, owner=True)
    form = CompanyNameForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Enter a company name of up to 150 characters."))
        return redirect("people")
    try:
        changed = rename_company(request.user.pk, company.pk, form.cleaned_data["name"])
    except AccountChangeError as error:
        messages.error(request, str(error))
    except IntegrityError:
        messages.error(request, _("This company name is already in use."))
    except (Company.DoesNotExist, User.DoesNotExist) as error:
        raise Http404 from error
    else:
        if changed:
            messages.success(request, _("Company name updated."))
    return redirect("people")


@login_required
@require_POST
def change_role(request, member_id):
    company = company_for(request, owner=True)
    member = get_object_or_404(Membership, pk=member_id, company=company)
    form = RoleForm(request.POST)
    form.fields["role"].choices = COMPANY_ROLES
    if not form.is_valid():
        messages.error(request, _("Choose a valid role."))
        return redirect("people")
    try:
        set_company_role(request.user.pk, member.user_id, form.cleaned_data["role"], company_id=company.pk)
    except AccountChangeError as error:
        messages.error(request, _(str(error)))
    except (User.DoesNotExist, Company.DoesNotExist) as error:
        raise Http404 from error
    else:
        messages.success(request, _("Role updated."))
    return redirect("people")


@login_required
@require_POST
def company_member_status(request, member_id):
    company = company_for(request, people=True)
    member = get_object_or_404(Membership, pk=member_id, company=company)
    form = AccountActionForm(request.POST)
    if not form.is_valid() or form.cleaned_data["action"] not in {"lock", "unlock"}:
        messages.error(request, _("Choose Lock or Unlock and enter a reason."))
        return redirect("people")
    try:
        change_status(request.user.pk, member.user_id, form.cleaned_data["action"] == "unlock",
                      form.cleaned_data["reason"], company_id=company.pk)
    except AccountChangeError as error:
        messages.error(request, _(str(error)))
    except (User.DoesNotExist, Company.DoesNotExist) as error:
        raise Http404 from error
    else:
        messages.success(request, _("Account updated."))
    return redirect("people")


@login_required
@require_GET
@never_cache
def join_requests(request):
    company = company_for(request, people=True)
    request_id = request.GET.get("request", "")
    if request_id:
        if not request_id.isascii() or not request_id.isdigit() or len(request_id) > 18:
            raise Http404
        entries = [get_object_or_404(company.join_requests.select_related("user"), pk=int(request_id))]
    else:
        entries = pending_company_requests(company).select_related("user")
    return render(request, "register/workspace/join_requests.html", {
        "company": company, "requests": Paginator(entries, 6).get_page(request.GET.get("page")),
        "single_request": bool(request_id),
        "can_review": request.workspace_member.role == Membership.Role.OWNER,
        "member_limit_reached": Membership.objects.filter(company=company).count() >= company.max_members,
    })


@login_required
@require_GET
@never_cache
def company_alerts(request):
    company = company_for(request, people=True)
    return JsonResponse({"pending_join_count": pending_company_requests(company).count()})


@login_required
@require_POST
@never_cache
def review_join_request(request, request_id):
    company = company_for(request, owner=True)
    action = request.POST.get("action")
    if action not in {"approve", "decline"}:
        raise PermissionDenied
    try:
        decide_join_request(request.user.pk, company.pk, request_id, approve=action == "approve")
    except (CompanyJoinRequest.DoesNotExist, Company.DoesNotExist, User.DoesNotExist) as error:
        raise Http404 from error
    except AccountChangeError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, _("Join request approved.") if action == "approve" else _("Join request declined."))
    return redirect("company-join-requests")


@login_required
@require_GET
def utilities(request):
    return render(request, "register/workspace/utilities.html", {"company": company_for(request)})


@login_required
@require_POST
def set_theme(request):
    company_for(request)
    theme = request.POST.get("theme")
    response = redirect("utilities")
    if theme in {"light", "dark"}:
        response.set_cookie("smartledger_theme", theme, max_age=timedelta(days=365), httponly=True,
                            secure=settings.SESSION_COOKIE_SECURE, samesite="Lax")
    else:
        messages.error(request, _("Choose a valid color theme."))
    return response
