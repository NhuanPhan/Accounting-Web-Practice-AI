from django import forms
from django.utils.translation import gettext_lazy as _

from ..models.ledger import LedgerAccount, LedgerPeriod
from ..models.trade import BusinessTransaction


class AccountForm(forms.Form):
    code = forms.RegexField(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,19}$", max_length=20, label=_("Account code"))
    name = forms.CharField(max_length=120, label=_("Account name"))

    def clean_code(self):
        return self.cleaned_data["code"].upper()


class PeriodForm(forms.Form):
    name = forms.CharField(max_length=80, label=_("Period name"))
    start = forms.DateField(label=_("Start date"), widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label=_("End date"), widget=forms.DateInput(attrs={"type": "date"}))


class ClosePeriodForm(forms.Form):
    confirm = forms.BooleanField(label=_("Confirm period closure"))


def open_periods(company):
    return LedgerPeriod.objects.filter(company=company, closed_at__isnull=True)


class PurchaseDraftForm(forms.Form):
    source = forms.ModelChoiceField(queryset=BusinessTransaction.objects.none(), label=_("Approved purchase"))
    period = forms.ModelChoiceField(queryset=LedgerPeriod.objects.none(), label=_("Accounting period"))
    debit_account = forms.ModelChoiceField(queryset=LedgerAccount.objects.none(), label=_("Debit account"))
    credit_account = forms.ModelChoiceField(queryset=LedgerAccount.objects.none(), label=_("Credit account"))
    tax_account = forms.ModelChoiceField(queryset=LedgerAccount.objects.none(), label=_("Separate tax account"),
                                         required=False)

    def __init__(self, company, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source"].queryset = BusinessTransaction.objects.filter(
            company=company, status=BusinessTransaction.Status.APPROVED, kind=BusinessTransaction.Kind.PURCHASE,
        ).order_by("-issued_on", "reference")
        self.fields["period"].queryset = open_periods(company)
        accounts = LedgerAccount.objects.filter(company=company, active=True)
        for field in ("debit_account", "credit_account", "tax_account"):
            self.fields[field].queryset = accounts


class ReverseForm(forms.Form):
    period = forms.ModelChoiceField(queryset=LedgerPeriod.objects.none(), label=_("Accounting period"))
    posting_date = forms.DateField(label=_("Reversal date"), widget=forms.DateInput(attrs={"type": "date"}))
    reason = forms.CharField(max_length=250, label=_("Reason"))

    def __init__(self, company, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["period"].queryset = open_periods(company)
