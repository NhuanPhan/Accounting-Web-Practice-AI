from django import forms
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _

from ..models import Membership

User = get_user_model()


def available_successors(target, membership):
    if not membership or membership.role != Membership.Role.OWNER:
        return User.objects.none()
    return User.objects.filter(
        is_active=True, membership__company_id=membership.company_id, membership__disabled_at__isnull=True,
    ).exclude(
        pk=target.pk,
    ).order_by("username")


class AccountActionForm(forms.Form):
    action = forms.ChoiceField(choices=[(item, item) for item in (
        "grant", "revoke", "lock", "unlock", "transfer", "company_grant", "company_revoke",
        "approve_join", "decline_join",
    )])
    reason = forms.CharField(label=_("Reason"), max_length=500, required=False, widget=forms.TextInput)
    company = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1, widget=forms.HiddenInput)
    application = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1, widget=forms.HiddenInput)

    def clean(self):
        fields = super().clean()
        if fields.get("action") in {"lock", "unlock"} and not fields.get("reason") and "reason" not in self.errors:
            self.add_error("reason", _("Enter a reason for changing the account status."))
        return fields


class OwnerTransferForm(forms.Form):
    successor = forms.ModelChoiceField(queryset=User.objects.none(), label=_("New company owner"))

    def __init__(self, target, membership, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["successor"].queryset = available_successors(target, membership)


class CompanyStatusForm(forms.Form):
    action = forms.ChoiceField(choices=[("archive", "archive"), ("restore", "restore")])
    reason = forms.CharField(label=_("Reason"), max_length=500)
    confirm = forms.BooleanField(required=False)

    def clean(self):
        fields = super().clean()
        if fields.get("action") == "archive" and not fields.get("confirm"):
            self.add_error("confirm", _("Confirm that all members will lose access to this workspace."))
        return fields


class MemberLimitForm(forms.Form):
    max_members = forms.IntegerField(label=_("Maximum members"), min_value=1, max_value=2_147_483_647)
