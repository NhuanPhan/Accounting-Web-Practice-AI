from calendar import monthrange
from urllib.parse import urlencode

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from ..models import Document
from ..workspace.access import company_for
from .exports import excel_download
from .period import invoice_period_data, period_workbook


class InvoicePeriodForm(forms.Form):
    start = forms.DateField(label=_("Invoice date from"), input_formats=["%Y-%m-%d"],
                            widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end = forms.DateField(label=_("Invoice date to"), input_formats=["%Y-%m-%d"],
                          widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    direction = forms.ChoiceField(label=_("Invoice direction"), required=False, choices=())
    currency = forms.RegexField(label=_("Currency"), regex=r"^[A-Za-z]{3}$", max_length=3, required=False,
                                widget=forms.TextInput(attrs={"placeholder": "VND", "autocomplete": "off"}))
    supplier = forms.CharField(label=_("Supplier"), max_length=150, required=False,
                               widget=forms.SearchInput(attrs={"placeholder": _("Supplier name or tax code")}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["direction"].choices = [("", _("All directions")), *(
            (direction.value, direction.label) for direction in Document.Direction if direction.value
        )]

    def clean_currency(self):
        return self.cleaned_data["currency"].upper()

    def clean(self):
        values = super().clean()
        start, end = values.get("start"), values.get("end")
        if start and end and start > end:
            self.add_error("end", _("The end date must be on or after the start date."))
        return values


@login_required
@require_GET
@never_cache
def invoice_period(request):
    download = request.GET.get("download") == "xlsx"
    company = company_for(request, write=download)
    today = timezone.localdate()
    defaults = {"start": today.replace(day=1).isoformat(),
                "end": today.replace(day=monthrange(today.year, today.month)[1]).isoformat()}
    params = {field: request.GET.get(field, defaults.get(field, "")) for field in InvoicePeriodForm.base_fields}
    form = InvoicePeriodForm(params)
    section = "review" if request.GET.get("view") == "review" else "invoices"
    data = {"company": company, "form": form, "section": section}
    valid = form.is_valid()
    if valid:
        filters = form.cleaned_data
        report = invoice_period_data(company, filters)
        if download:
            filename = f"tong-hop-hoa-don-{filters['start']}_{filters['end']}.xlsx"
            return excel_download(period_workbook(company, filters, report), filename)
        rows = report["exceptions"] if section == "review" else report["included"]
        data.update({"report": report, "rows": Paginator(rows, 15).get_page(request.GET.get("page")),
                     "filter_query": urlencode({key: value for key, value in filters.items() if value})})
    return render(request, "register/reporting/invoice_period.html", data, status=400 if download and not valid else 200)
