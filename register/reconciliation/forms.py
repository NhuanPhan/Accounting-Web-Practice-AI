from django import forms
from django.utils.translation import gettext_lazy as _

from ..documents.invoice import MAX_FILE_BYTES


class ReconciliationPeriodForm(forms.Form):
    start = forms.DateField(label=_("Invoice date from"), input_formats=["%Y-%m-%d"],
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end = forms.DateField(label=_("Invoice date to"), input_formats=["%Y-%m-%d"],
                          widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))

    def clean(self):
        values = super().clean()
        start, end = values.get("start"), values.get("end")
        if start and end and start > end:
            self.add_error("end", _("Choose an end date on or after the start date."))
        return values


class ReconciliationForm(forms.Form):
    workbook = forms.FileField(label=_("External purchase register"), widget=forms.ClearableFileInput(
        attrs={"accept": ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}))

    def clean_workbook(self):
        workbook = self.cleaned_data["workbook"]
        if not workbook.name.lower().endswith(".xlsx") or workbook.size > MAX_FILE_BYTES:
            raise forms.ValidationError(_("Choose an .xlsx workbook no larger than 2 MB."))
        return workbook


class ReconciliationHistoryForm(forms.Form):
    q = forms.CharField(label=_("Search history"), required=False, max_length=150, widget=forms.TextInput(
        attrs={"type": "search", "placeholder": _("Excel file or user")}))
    start = forms.DateField(label=_("Activity from"), required=False,
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end = forms.DateField(label=_("Activity to"), required=False,
                          widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    status = forms.ChoiceField(label=_("Result"), required=False, choices=[
        ("", _("All results")), ("matched", _("Has matched invoices")), ("exceptions", _("Has invoice exceptions")),
    ])

    def clean(self):
        values = super().clean()
        if values.get("start") and values.get("end") and values["start"] > values["end"]:
            self.add_error("end", _("Choose an end date on or after the start date."))
        return values
