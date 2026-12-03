from datetime import timedelta
from secrets import token_urlsafe

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm, UsernameField
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..administration.access import platform_role
from ..administration.forms import AccountActionForm
from ..administration.services import AccountChangeError, audit_account_change, can_manage_company_account, can_manage_status, change_status
from ..models import (
    Company, CompanyCreationRequest, CompanyJoinRequest, Invitation, Membership, PlatformAccess,
    PlatformAuditEvent, company_registration_key,
)
from ..table_sort import sort_table
from .access import company_for
from .membership import decide_join_request, pending_company_requests, rename_company, set_company_role
from .registration import available_invitations, claim_company_code, claim_invitation, hash_code, registration_company

MEMBER_ROLES = [(Membership.Role.PROCESSOR, gettext_lazy("Processor")),
                (Membership.Role.VIEWER, gettext_lazy("Viewer"))]
COMPANY_ROLES = [*MEMBER_ROLES, (Membership.Role.ADMIN, Membership.Role.ADMIN.label)]
User = get_user_model()
COMPANY_ALREADY_EXISTS = gettext_lazy("This company already exists. Send a join request from Create an account.")
USERNAME_ALREADY_EXISTS = gettext_lazy("This username is already in use. Choose another username.")


@never_cache
def permission_denied(request, exception):
    membership = getattr(request.user, "membership", None)
    company = membership.company if membership else None
    archived = company is not None and company.archived_at is not None
    workspace = company if not archived else None
    return render(request, "register/permission_denied.html", {
        "company": workspace,
        "system_panel": not workspace and platform_role(request.user) in {PlatformAccess.Role.OWNER, PlatformAccess.Role.ADMIN},
        "archived_workspace": archived, "reason": str(exception),
        "has_join_request": request.user.is_authenticated and hasattr(request.user, "join_request"),
    }, status=403)


class RegistrationForm(UserCreationForm):
    workspace = forms.CharField(max_length=150, required=False, label=gettext_lazy("Company name"))
    invite = forms.CharField(max_length=100, required=False, label=gettext_lazy("Invitation code"))
    company_code = forms.CharField(max_length=100, required=False, label=gettext_lazy("Company creation code"),
                                   widget=forms.PasswordInput)
    confirm_company = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    confirm_join = forms.BooleanField(required=False)
    existing_company = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs["aria-describedby"] = "id_username_helptext signup-username-feedback"

    def clean(self):
        cleaned = super().clean()
        invite, workspace = cleaned.get("invite"), cleaned.get("workspace")
        if invite:
            if not available_invitations(invite, timezone.now()).exists():
                self.add_error("invite", _("This invitation is unavailable or has expired."))
        elif not workspace:
            self.add_error("workspace", _("Enter a company name or an invitation code."))
        else:
            try:
                self.existing_company = registration_company(workspace)
            except forms.ValidationError as error:
                self.add_error("workspace", error)
            else:
                if self.existing_company:
                    if self.existing_company.archived_at:
                        self.add_error("workspace", _("This company is archived and cannot accept join requests."))
                    elif not cleaned.get("confirm_join") or cleaned.get("confirm_company") != self.existing_company.pk:
                        self.add_error("workspace", _("Confirm that you want to send a join request."))
                elif cleaned.get("confirm_join"):
                    self.add_error("workspace", _("The company changed. Check the name and submit again."))
                elif not cleaned.get("company_code"):
                    self.add_error("company_code", _("A code from the system owner is required to create a company."))
        return cleaned


class CompanyCodeRequestForm(forms.Form):
    workspace = forms.CharField(
        max_length=150, label=gettext_lazy("New company name"),
        widget=forms.TextInput(attrs={"aria-describedby": "request-company-feedback"}),
    )
    username = UsernameField(max_length=150, label=gettext_lazy("Desired username"), validators=[UnicodeUsernameValidator()])
    contact_email = forms.EmailField(label=gettext_lazy("Contact email"))

    def clean_workspace(self):
        name = self.cleaned_data["workspace"]
        company = registration_company(name)
        if company and company.archived_at:
            raise forms.ValidationError(_("This company is archived and cannot accept join requests."))
        if company:
            raise forms.ValidationError(COMPANY_ALREADY_EXISTS)
        return name

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError(USERNAME_ALREADY_EXISTS)
        return username

    def clean_contact_email(self):
        email = self.cleaned_data["contact_email"]
        if email.rsplit("@", 1)[-1].casefold() == "gmail.co":
            raise forms.ValidationError(_("gmail.co does not accept email. If you use Gmail, check for @gmail.com."))
        return email


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]


class RoleForm(forms.Form):
    role = forms.ChoiceField(label=gettext_lazy("Role"), choices=MEMBER_ROLES)


class CompanyNameForm(forms.Form):
    name = forms.CharField(max_length=150, label=gettext_lazy("Company name"))


class CalculationSettingsForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = ["group_by_supplier", "include_source_tax"]
        labels = {
            "group_by_supplier": gettext_lazy("Break down totals by supplier within each currency"),
            "include_source_tax": gettext_lazy("Include source subtotals and tax totals"),
        }


@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@never_cache
def sign_up(request):
    if request.user.is_authenticated:
        return redirect("join-status" if hasattr(request.user, "join_request") and not hasattr(request.user, "membership")
                        else "register")
    requesting_code = (request.POST.get("action") == "request_code" if request.method == "POST"
                       else request.GET.get("request_code") == "1")
    code_request = CompanyCodeRequestForm(
        request.POST if requesting_code and request.method == "POST" else None, prefix="request",
    )
    form = RegistrationForm(request.POST if request.method == "POST" and not requesting_code else None)
    context = {"form": form, "code_request": code_request, "requesting_code": requesting_code}
    if requesting_code:
        if request.method == "POST" and code_request.is_valid():
            fields = code_request.cleaned_data
            name = fields["workspace"]
            CompanyCreationRequest.objects.get_or_create(
                company_key=company_registration_key(name), username=fields["username"],
                contact_email=fields["contact_email"], defaults={"company_name": name},
            )
            messages.success(request, _("Code request sent. Return here with the code the system owner gives you."))
            return redirect("sign-up")
        return render(request, "registration/sign_up.html", context)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                code = form.cleaned_data["invite"]
                if code:
                    claimed = claim_invitation(code)
                    if not claimed:
                        form.add_error("invite", _("This invitation is no longer available."))
                        return render(request, "registration/sign_up.html", context)
                    company, requested_role = claimed
                else:
                    company = registration_company(form.cleaned_data["workspace"])
                    if company != form.existing_company:
                        raise forms.ValidationError(_("The company changed. Check the name and submit again."))
                    if company:
                        company = Company.objects.select_for_update().filter(pk=company.pk, archived_at__isnull=True).first()
                        if company is None:
                            raise forms.ValidationError(_("This company is archived and cannot accept join requests."))
                        if company_registration_key(company.name) != company_registration_key(form.cleaned_data["workspace"]):
                            raise forms.ValidationError(_("The company changed. Check the name and submit again."))
                    requested_role = Membership.Role.PROCESSOR
                waiting = company is not None
                if waiting:
                    user = form.save()
                    CompanyJoinRequest.objects.create(user=user, company=company, requested_role=requested_role)
                    audit_account_change(user, user, PlatformAuditEvent.Action.REQUEST_JOIN,
                                         after=requested_role, company=company)
                else:
                    name = form.cleaned_data["workspace"]
                    provisioning = claim_company_code(form.cleaned_data["company_code"], name, form.cleaned_data["username"])
                    if not provisioning:
                        form.add_error("company_code", _(
                            "This company creation code is invalid for this company and username, expired, or already used."
                        ))
                        return render(request, "registration/sign_up.html", context)
                    application = provisioning.creation_request
                    if application:
                        name = application.company_name
                        form.instance.email = application.contact_email
                    user = form.save()
                    company = Company.objects.create(name=name, registration_key=company_registration_key(name))
                    Membership.objects.create(user=user, company=company, role=Membership.Role.OWNER)
                    PlatformAuditEvent.objects.create(
                        actor=user, actor_name=user.username, company=company, target_name=name,
                        action=PlatformAuditEvent.Action.CREATE_COMPANY, after=name,
                    )
        except forms.ValidationError as error:
            form.add_error("workspace", error)
        except IntegrityError:
            form.add_error(None, _("That company or username was registered by another request. Try a new one."))
        else:
            if waiting:
                login(request, user)
                return redirect("join-status")
            messages.success(request, _("Company and owner account created successfully. Sign in to open your workspace."))
            return redirect("login")
    return render(request, "registration/sign_up.html", context)


@require_GET
@never_cache
def check_company(request):
    name = request.GET.get("name", "").strip()
    if not name or len(name) > 150:
        return JsonResponse({"company": None})
    try:
        company = registration_company(name)
    except forms.ValidationError as error:
        return JsonResponse({"company": None, "message": error.messages[0]})
    if company and company.archived_at:
        return JsonResponse({"company": None,
                             "message": _("This company is archived and cannot accept join requests.")})
    if company and request.GET.get("purpose") == "creation-code":
        return JsonResponse({"company": None, "message": COMPANY_ALREADY_EXISTS})
    return JsonResponse({"company": company.pk if company else None})


@require_GET
@never_cache
def check_username(request):
    try:
        username = CompanyCodeRequestForm.base_fields["username"].clean(request.GET.get("name", ""))
    except forms.ValidationError:
        return JsonResponse({})
    if User.objects.filter(username__iexact=username).exists():
        return JsonResponse({"message": USERNAME_ALREADY_EXISTS})
    return JsonResponse({})


@login_required
@require_GET
@never_cache
def join_status(request):
    join_request = get_object_or_404(CompanyJoinRequest.objects.select_related("company"), user=request.user)
    if hasattr(request.user, "membership"):
        return redirect("register")
    return render(request, "registration/join_status.html", {"join_request": join_request})


@sensitive_post_parameters()
@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def profile(request):
    if request.method == "POST" and request.POST.get("action") == "password":
        return change_password(request)
    company = company_for(request)
    details = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if details.is_valid():
        details.save()
        messages.success(request, _("Profile updated."))
        return redirect("profile")
    return render(request, "register/profile.html", {
        "company": company, "details": details,
        "settings_form": CalculationSettingsForm(instance=company) if request.user.membership.can_manage else None,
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
    return render(request, "register/change_password.html", {"company": company, "password": form})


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
        members = members.filter(Q(user__username__icontains=query) | Q(user__email__icontains=query))
    if role in Membership.Role.values:
        members = members.filter(role=role)
    members, sort = sort_table(
        members, request.GET.get("sort", ""), {"username": Lower("user__username"), "role": "role"},
        default="username", aliases={"username_desc": "-username"},
    )
    current = request.user.membership
    page = Paginator(members, 6).get_page(request.GET.get("page"))
    for member in page:
        member.can_change_status = can_manage_company_account(current, member)
        member.can_change_role = current.can_manage and member.can_change_status
    return render(request, "register/people.html", {
        "company": company, "members": page,
        "company_name_form": CompanyNameForm(initial={"name": company.name}) if current.role == Membership.Role.OWNER else None,
        "role_choices": COMPANY_ROLES, "member_roles": Membership.Role.choices, "form": form, "code": code,
        "member_count": member_count, "query": query, "role": role, "sort": sort,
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
        set_company_role(request.user.pk, member.user_id, form.cleaned_data["role"])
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
    return render(request, "register/join_requests.html", {
        "company": company, "requests": Paginator(entries, 6).get_page(request.GET.get("page")),
        "single_request": bool(request_id),
        "can_review": request.user.membership.role == Membership.Role.OWNER,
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
    return render(request, "register/utilities.html", {"company": company_for(request)})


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
