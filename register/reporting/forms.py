from django import forms
from django.utils.translation import gettext_lazy as _

from .costing import METHODS, VALUE


class PurchaseCostForm(forms.Form):
    target = forms.CharField(label=_("Project or trip code"), max_length=60, required=False)
    category = forms.CharField(label=_("Expense category"), max_length=80, required=False)
    charge = forms.DecimalField(
        label=_("Additional cost before tax"), max_digits=26, decimal_places=8, min_value=0, required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text=_("Use the invoice currency and a period for decimals."),
    )
    method = forms.ChoiceField(
        label=_("Allocation method"), choices=[(key, _(label)) for key, label in METHODS.items()], initial=VALUE,
    )
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)

    def parameters(self, currency):
        values = self.cleaned_data
        charge = values["charge"] or 0
        target = values["target"].upper()
        category = " ".join(values["category"].split())
        if not (target or category or charge):
            return {}
        return {"target": target, "category": category, "charge": format(charge, "f"),
                "method": values["method"], "currency": currency}
