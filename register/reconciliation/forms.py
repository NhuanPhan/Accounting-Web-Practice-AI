from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from ..documents.invoice import MAX_FILE_BYTES
from ..models.reconciliation import ReconciliationFollowUp
from ..models.workspace import Membership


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


def available_assignees(company):
    return get_user_model().objects.filter(
        Q(membership__role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.PROCESSOR])
        | Q(is_superuser=True),
        membership__company=company, membership__disabled_at__isnull=True, is_active=True,
    ).order_by("username")


class ReconciliationFollowUpForm(forms.Form):
    status = forms.ChoiceField(label=_("Follow-up status"), choices=ReconciliationFollowUp.Status.choices)
    assignee = forms.ModelChoiceField(queryset=get_user_model().objects.none(), label=_("Assigned to"),
                                      required=False, empty_label=_("Unassigned"))
    note = forms.CharField(label=_("Follow-up note"), max_length=500, widget=forms.Textarea(attrs={"rows": 3}))
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)

    def __init__(self, company, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = available_assignees(company)
