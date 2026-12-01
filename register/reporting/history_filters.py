from django import forms
from django.db.models import CharField, Exists, OuterRef, Q, Value
from django.db.models.functions import Cast, Replace
from django.utils.translation import gettext_lazy as _

from ..models import UploadBatchItem


class HistoryFilters(forms.Form):
    q = forms.CharField(
        label=_("Search history"), required=False, max_length=150,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": _("Batch ID, filename, or username")}),
    )
    start = forms.DateField(
        label=_("Activity from"), required=False, widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    end = forms.DateField(
        label=_("Activity to"), required=False, widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    status = forms.ChoiceField(
        label=_("Batch status"), required=False,
        choices=[("", _("All statuses")), ("processed", _("Processed")), ("awaiting", _("Awaiting result"))],
    )

    def clean(self):
        fields = super().clean()
        start, end = fields.get("start"), fields.get("end")
        if start and end and end < start:
            self.add_error("end", _("Choose an end date on or after the start date."))
        return fields

    def filter(self, batches, exports):
        if not self.is_bound:
            return batches, exports
        if not self.is_valid():
            return batches.none(), exports.none()

        start, end = self.cleaned_data["start"], self.cleaned_data["end"]
        if start:
            batches = batches.filter(created_at__date__gte=start)
            exports = exports.filter(created_at__date__gte=start)
        if end:
            batches = batches.filter(created_at__date__lte=end)
            exports = exports.filter(created_at__date__lte=end)
        status = self.cleaned_data["status"]
        if status:
            batches = batches.filter(completed_at__isnull=status == "awaiting")

        query = self.cleaned_data["q"]
        if query:
            items = UploadBatchItem.objects.filter(filename__icontains=query)
            batch_match = Q(uploaded_by__username__icontains=query) | Q(Exists(items.filter(batch_id=OuterRef("pk"))))
            export_match = Q(actor__username__icontains=query) | Q(Exists(items.filter(batch_id=OuterRef("batch_id"))))
            reference = query.removeprefix("#").replace("-", "")
            if reference and all(char in "0123456789abcdefABCDEF" for char in reference):
                batches = batches.alias(code=compact_batch_id("pk"))
                exports = exports.alias(code=compact_batch_id("batch_id"))
                batch_match |= Q(code__istartswith=reference)
                export_match |= Q(code__istartswith=reference)
            batches = batches.filter(batch_match)
            exports = exports.filter(export_match)
        return batches, exports


def compact_batch_id(field):
    return Replace(Cast(field, CharField()), Value("-"), Value(""))
