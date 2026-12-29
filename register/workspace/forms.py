from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm, UsernameField
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy

from ..models import Company, Membership
from .registration import available_invitations, registration_company

User = get_user_model()
MEMBER_ROLES = [(Membership.Role.PROCESSOR, gettext_lazy("Processor")),
                (Membership.Role.VIEWER, gettext_lazy("Viewer"))]
COMPANY_ROLES = [*MEMBER_ROLES, (Membership.Role.ADMIN, Membership.Role.ADMIN.label)]
COMPANY_ALREADY_EXISTS = gettext_lazy("This company already exists. Send a join request from Create an account.")
USERNAME_ALREADY_EXISTS = gettext_lazy("This username is already in use. Choose another username.")


class RegistrationForm(UserCreationForm):
    workspace = forms.CharField(max_length=150, required=False, label=gettext_lazy("Company name"))
    invite = forms.CharField(max_length=100, required=False, label=gettext_lazy("Invitation code"),
                             widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}))
    company_code = forms.CharField(max_length=100, required=False, label=gettext_lazy("Company creation code"),
                                   widget=forms.PasswordInput)
    confirm_company = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)
    confirm_join = forms.BooleanField(required=False)
    existing_company = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(["workspace", "invite", "username", "password1", "password2"])
        self.fields["username"].widget.attrs["aria-describedby"] = "id_username_helptext signup-username-feedback"
        self.fields["username"].widget.attrs.pop("autofocus", None)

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


class ExistingAccountInvitationForm(forms.Form):
    invite = forms.CharField(max_length=100, label=gettext_lazy("Invitation code"),
                             widget=forms.PasswordInput(attrs={"autocomplete": "off"}))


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


class InvoiceApprovalSettingsForm(forms.Form):
    approval_mode = forms.ChoiceField(choices=Company.ApprovalMode.choices,
                                      label=gettext_lazy("Invoice approval mode"))


class TaxIdentifierForm(forms.Form):
    tax_identifier = forms.RegexField(
        regex=r"\A(?:[0-9]{10}(?:-?[0-9]{3})?|[0-9]{12})\Z", max_length=30, required=False,
        label=gettext_lazy("Workspace tax identifier"),
        error_messages={"invalid": gettext_lazy("Enter a 10-digit tax code, a 13-digit branch tax code (10-3), or a 12-digit identifier.")},
    )
