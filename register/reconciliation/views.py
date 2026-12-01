from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from ..documents.ingestion import EXPORTABLE_STATUSES
from ..documents.invoice import HEADER_LABELS
from ..models import Document
from ..reporting.exports import excel_download
from ..workspace.access import company_for
from .forms import ReconciliationForm
from .service import FIELDS, MAX_WORKBOOK_ROWS, InvalidRegister, read_register, reconcile, template_workbook


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def reconcile_register(request):
    company = company_for(request, write=True)
    submitted = request.method == "POST"
    form = ReconciliationForm(request.POST if submitted else None, request.FILES if submitted else None)
    result = None
    if submitted and form.is_valid():
        start, end, workbook = (form.cleaned_data[key] for key in ("start", "end", "workbook"))
        try:
            rows, issues, unresolved_keys, outside_period, worksheet = read_register(workbook.read(), start, end)
        except InvalidRegister as error:
            form.add_error("workbook", gettext(str(error)))
        else:
            documents = list(Document.objects.filter(
                company=company, status__in=EXPORTABLE_STATUSES, invoice_date__range=(start, end)
            )[:MAX_WORKBOOK_ROWS + 1])
            if len(documents) > MAX_WORKBOOK_ROWS:
                form.add_error("end", gettext("Choose a shorter period with up to %(count)s workspace invoices.") %
                               {"count": f"{MAX_WORKBOOK_ROWS:,}"})
            else:
                matched, exceptions = reconcile(documents, rows, unresolved_keys)
                result = {"matched": matched, "exceptions": exceptions, "issues": issues,
                          "outside_period": outside_period, "workspace_count": len(documents), "usable": len(rows),
                          "start": start, "end": end, "workbook_name": workbook.name, "worksheet": worksheet}
    return render(request, "register/reconcile.html", {
        "company": company, "form": form, "result": result,
        "column_names": [HEADER_LABELS[field] for field in FIELDS],
    })


@login_required
@require_GET
def download_reconciliation_template(request):
    company_for(request)
    return excel_download(template_workbook(), "reconciliation-template.xlsx")
