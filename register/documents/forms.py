from django import forms
from django.forms import formset_factory
from django.utils.translation import gettext, gettext_lazy as _

from ..models import Document
from .invoice import HEADER_LABELS, HEADER_LIMITS, LINE_LABELS, MAX_LINES, REQUIRED_HEADER, decimal_text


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
    direction = forms.ChoiceField(label=_("Invoice direction"), choices=Document.Direction.choices, required=False)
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


class ApprovalActionForm(forms.Form):
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    submission = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)
    note = forms.CharField(label=_("Note"), max_length=500, required=False,
                           widget=forms.Textarea(attrs={"rows": 2}))


LineFormSet = formset_factory(LineForm, extra=0, max_num=MAX_LINES, validate_max=True, absolute_max=MAX_LINES)
