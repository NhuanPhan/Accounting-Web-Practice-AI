from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..administration.services import audit_account_change
from ..models import Company, CompanyCreationRequest, CompanyJoinRequest, Membership, PlatformAuditEvent, company_registration_key
from .forms import COMPANY_ALREADY_EXISTS, USERNAME_ALREADY_EXISTS, CompanyCodeRequestForm, RegistrationForm
from .registration import available_invitations, claim_company_code, claim_invitation, registration_company

User = get_user_model()


@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@never_cache
def sign_up(request):
    if request.user.is_authenticated:
        return redirect("join-status" if request.user.join_requests.exists() and not request.user.memberships.exists()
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
                        raise ValidationError(_("The company changed. Check the name and submit again."))
                    if company:
                        company = Company.objects.select_for_update().filter(pk=company.pk, archived_at__isnull=True).first()
                        if company is None:
                            raise ValidationError(_("This company is archived and cannot accept join requests."))
                        if company_registration_key(company.name) != company_registration_key(form.cleaned_data["workspace"]):
                            raise ValidationError(_("The company changed. Check the name and submit again."))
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
        except ValidationError as error:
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
    except ValidationError as error:
        return JsonResponse({"company": None, "message": error.messages[0]})
    if company and company.archived_at:
        return JsonResponse({"company": None,
                             "message": _("This company is archived and cannot accept join requests.")})
    if company and request.GET.get("purpose") == "creation-code":
        return JsonResponse({"company": None, "message": COMPANY_ALREADY_EXISTS})
    return JsonResponse({"company": company.pk if company else None})


@sensitive_post_parameters("code")
@require_POST
@never_cache
def check_invitation(request):
    code = request.POST.get("code", "").strip()
    if not code or len(code) > 100:
        return JsonResponse({"message": _("This invitation is unavailable or has expired.")})
    name = available_invitations(code, timezone.now()).values_list("company__name", flat=True).first()
    if name is None:
        return JsonResponse({"message": _("This invitation is unavailable or has expired.")})
    message = _("Invitation for %(company)s. The company owner will review your request.") % {"company": name}
    return JsonResponse({"invited_company": name, "message": message})


@require_GET
@never_cache
def check_username(request):
    try:
        username = CompanyCodeRequestForm.base_fields["username"].clean(request.GET.get("name", ""))
    except ValidationError:
        return JsonResponse({})
    if User.objects.filter(username__iexact=username).exists():
        return JsonResponse({"message": USERNAME_ALREADY_EXISTS})
    return JsonResponse({})


@login_required
@require_GET
@never_cache
def join_status(request):
    if request.user.memberships.exists():
        return redirect("register")
    entries = request.user.join_requests.select_related("company")
    join_request = entries.first()
    if join_request is None:
        raise Http404
    return render(request, "registration/join_status.html", {"join_request": join_request})
