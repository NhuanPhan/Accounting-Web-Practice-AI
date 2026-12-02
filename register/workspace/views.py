from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from ..administration.access import platform_role
from ..models import Company, Invitation, Membership, PlatformAccess
from ..table_sort import sort_table
from .access import company_for

MEMBER_ROLES = [(Membership.Role.PROCESSOR, gettext_lazy("Processor")),
                (Membership.Role.VIEWER, gettext_lazy("Viewer"))]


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
    }, status=403)


def hash_code(code):
    return sha256(code.encode("utf-8")).hexdigest()


class RegistrationForm(UserCreationForm):
    workspace = forms.CharField(max_length=150, required=False, label=gettext_lazy("New company name"))
    invite = forms.CharField(max_length=100, required=False, label=gettext_lazy("Invitation code"))

    def clean(self):
        cleaned = super().clean()
        invite, workspace = cleaned.get("invite"), cleaned.get("workspace")
        if invite:
            if not Invitation.objects.filter(code_hash=hash_code(invite), used_at__isnull=True,
                                             expires_at__gt=timezone.now(), company__archived_at__isnull=True).exists():
                self.add_error("invite", _("This invitation is unavailable or has expired."))
        elif not workspace:
            self.add_error("workspace", _("Enter a company name or an invitation code."))
        elif Company.objects.filter(name=workspace).exists():
            self.add_error("workspace", _("Choose a different company name or use an invitation."))
        return cleaned


class ProfileForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ["first_name", "last_name", "email"]


class RoleForm(forms.Form):
    role = forms.ChoiceField(label=gettext_lazy("Role"), choices=MEMBER_ROLES)


class CalculationSettingsForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = ["group_by_supplier", "include_source_tax"]
        labels = {
            "group_by_supplier": gettext_lazy("Break down totals by supplier within each currency"),
            "include_source_tax": gettext_lazy("Include source subtotals and tax totals"),
        }


@require_http_methods(["GET", "POST"])
@never_cache
def sign_up(request):
    if request.user.is_authenticated:
        return redirect("register")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                code = form.cleaned_data["invite"]
                if code:
                    now = timezone.now()
                    invitation = Invitation.objects.select_for_update().filter(
                        code_hash=hash_code(code), used_at__isnull=True, expires_at__gt=now,
                    ).first()
                    company = (Company.objects.select_for_update().get(pk=invitation.company_id)
                               if invitation else None)
                    if company is None or company.archived_at or not Invitation.objects.filter(
                        pk=invitation.pk, used_at__isnull=True, expires_at__gt=now,
                    ).update(used_at=now):
                        form.add_error("invite", _("This invitation is no longer available."))
                        return render(request, "registration/sign_up.html", {"form": form})
                    role = invitation.role
                else:
                    company = Company.objects.create(name=form.cleaned_data["workspace"])
                    role = Membership.Role.OWNER
                user = form.save()
                Membership.objects.create(user=user, company=company, role=role)
        except IntegrityError:
            form.add_error(None, _("That company or username was registered by another request. Try a new one."))
        else:
            login(request, user)
            return redirect("register")
    return render(request, "registration/sign_up.html", {"form": form})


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
    company = company_for(request, owner=True)
    form = RoleForm(request.POST if request.method == "POST" else None)
    code = ""
    if request.method == "POST" and form.is_valid():
        code = token_urlsafe(24)
        Invitation.objects.create(company=company, role=form.cleaned_data["role"],
                                  code_hash=hash_code(code), expires_at=timezone.now() + timedelta(days=7))
    members = Membership.objects.filter(company=company).select_related("user")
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
    return render(request, "register/people.html", {
        "company": company, "members": Paginator(members, 6).get_page(request.GET.get("page")),
        "role_choices": MEMBER_ROLES, "member_roles": Membership.Role.choices, "form": form, "code": code,
        "member_count": member_count, "query": query, "role": role, "sort": sort,
    })


@login_required
@require_POST
def change_role(request, member_id):
    company = company_for(request, owner=True)
    member = get_object_or_404(Membership, pk=member_id, company=company)
    form = RoleForm(request.POST)
    if member.pk == request.user.membership.pk or member.role == Membership.Role.OWNER or member.user.is_superuser:
        messages.error(request, _("Choose a processor or viewer in this company."))
    elif form.is_valid():
        Membership.objects.filter(pk=member.pk, company=company, role__in=[value for value, _ in MEMBER_ROLES]).update(
            role=form.cleaned_data["role"])
        messages.success(request, _("Role updated."))
    else:
        messages.error(request, _("Choose a valid role."))
    return redirect("people")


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
