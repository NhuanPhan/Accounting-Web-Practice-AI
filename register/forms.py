from django import forms
from django.forms import formset_factory
from django.utils.translation import gettext, gettext_lazy as _

from .costing import METHODS, VALUE
from .invoices import (HEADER_LABELS, HEADER_LIMITS, LINE_LABELS, MAX_FILE_BYTES, MAX_LINES,
                       REQUIRED_HEADER, decimal_text)


class ExactNumberField(forms.CharField):
    def clean(self, value):
        value = super().clean(value)
        try:
            return decimal_text(value)
        except ValueError as error:
            raise forms.ValidationError(gettext(str(error))) from error


class HeaderForm(forms.Form):
    number = forms.CharField(max_length=50)
    symbol = forms.CharField(max_length=50)
    date = forms.DateField(input_formats=["%Y-%m-%d"],
                           widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    seller_tax_code = forms.CharField(max_length=30)
    seller_name = forms.CharField(max_length=300)
    buyer_tax_code = forms.CharField(max_length=30, required=False)
    buyer_name = forms.CharField(max_length=300, required=False)
    currency = forms.RegexField(regex=r"^[A-Za-z]{3}$", max_length=3)
    subtotal = ExactNumberField(max_length=28, required=False)
    tax = ExactNumberField(max_length=28, required=False)
    total = ExactNumberField(max_length=28)
    note = forms.CharField(label=_("Note"), max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 2}))
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in HEADER_LABELS.items():
            self.fields[name].label = gettext(label)
            self.fields[name].required = name in REQUIRED_HEADER

    def clean(self):
        cleaned = super().clean()
        for name, limit in HEADER_LIMITS.items():
            if len(cleaned.get(name, "").upper()) > limit:
                self.add_error(name, _("Enter at most %(limit)s characters after normalization.") % {"limit": limit})
        return cleaned

    def invoice_header(self):
        header = {name: self.cleaned_data[name] for name in HEADER_LABELS}
        header["date"] = header["date"].isoformat()
        header["currency"] = header["currency"].upper()
        return header


class LineForm(forms.Form):
    description = forms.CharField(max_length=500, required=False)
    unit = forms.CharField(max_length=50, required=False)
    quantity = ExactNumberField(max_length=28, required=False)
    unit_price = ExactNumberField(max_length=28, required=False)
    amount = ExactNumberField(max_length=28, required=False)
    tax_rate = forms.CharField(max_length=50, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in LINE_LABELS.items():
            self.fields[name].label = gettext(label)


LineFormSet = formset_factory(LineForm, extra=0, max_num=MAX_LINES, validate_max=True, absolute_max=MAX_LINES)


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


class ReconciliationForm(forms.Form):
    start = forms.DateField(label=_("Invoice date from"), input_formats=["%Y-%m-%d"],
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end = forms.DateField(label=_("Invoice date to"), input_formats=["%Y-%m-%d"],
                          widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    workbook = forms.FileField(label=_("External purchase register"), widget=forms.ClearableFileInput(
        attrs={"accept": ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}))

    def clean_workbook(self):
        workbook = self.cleaned_data["workbook"]
        if not workbook.name.lower().endswith(".xlsx") or workbook.size > MAX_FILE_BYTES:
            raise forms.ValidationError(_("Choose an .xlsx workbook no larger than 2 MB."))
        return workbook

    def clean(self):
        values = super().clean()
        start, end = values.get("start"), values.get("end")
        if start and end and start > end:
            self.add_error("end", _("Choose an end date on or after the start date."))
        return values
