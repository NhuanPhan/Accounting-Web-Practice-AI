from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from ..documents.ingestion import EXPORTABLE_STATUSES
from ..models import Document, Export, ReconciliationRun
from ..models.reconciliation import ReconciliationFollowUp
from ..search import search_contains
from ..table_sort import sort_table
from ..reporting.exports import EXPORT_PURPOSES, effective_purchase_documents, excel_download, exported_invoice
from ..workspace.access import company_for
from .follow_up import save_follow_up
from .forms import ReconciliationFollowUpForm, ReconciliationForm, ReconciliationHistoryForm, ReconciliationPeriodForm
from .service import (
    KEY_FIELDS, MAX_WORKBOOK_ROWS, RECONCILIATION_COLUMNS, InvalidRegister, exception_fields, read_register, reconcile,
    template_workbook,
)


def saved_export_for_comparison(company, raw_id):
    try:
        export_id = int(raw_id)
    except ValueError as error:
        raise Http404 from error
    if not 0 < export_id < 2**63:
        raise Http404
    record = get_object_or_404(Export, company=company, pk=export_id)
    if record.calculation_options.get("purpose") not in EXPORT_PURPOSES:
        raise Http404
    return record


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def reconcile_register(request):
    company = company_for(request, write=True)
    submitted = request.method == "POST"
    params = request.POST if submitted else request.GET
    period_form = ReconciliationPeriodForm(params or None)
    form = ReconciliationForm(request.POST, request.FILES) if submitted else ReconciliationForm()
    period = None
    selected_export = None
    oversized_export = False
    active_source_ids = set()
    if "export" in params:
        selected_export = saved_export_for_comparison(company, params["export"])
        metadata = selected_export.calculation_options
        start = date.fromisoformat(metadata["invoice_date_from"])
        end = date.fromisoformat(metadata["invoice_date_to"])
        invoices = selected_export.documents
        oversized_export = len(invoices) > MAX_WORKBOOK_ROWS
        if not oversized_export:
            period = {"start": start, "end": end, "invoices": invoices}
            active_source_ids = {str(pk) for pk in Document.objects.filter(
                company=company, pk__in={invoice["id"] for invoice in invoices},
            ).values_list("pk", flat=True)}
    elif period_form.is_valid():
        start, end = period_form.cleaned_data["start"], period_form.cleaned_data["end"]
        scope = Document.objects.filter(
            company=company, status__in=EXPORTABLE_STATUSES, invoice_date__range=(start, end),
        )
        invoices = effective_purchase_documents(scope, company).order_by("invoice_date", "invoice_number", "id")
        if not submitted:
            invoices = invoices.only("filename", "seller_name", "seller_tax_code", "invoice_symbol",
                                     "invoice_number", "invoice_date")
        invoices = list(invoices[:MAX_WORKBOOK_ROWS + 1])
        if len(invoices) > MAX_WORKBOOK_ROWS:
            period_form.add_error("end", gettext("Choose a shorter period with up to %(count)s workspace invoices.")
                                  % {"count": f"{MAX_WORKBOOK_ROWS:,}"})
        else:
            period = {"start": start, "end": end, "invoices": invoices}

    if submitted and period and form.is_valid():
        if selected_export is None:
            invoices = [exported_invoice(invoice) for invoice in invoices]
        workbook = form.cleaned_data["workbook"]
        try:
            rows, issues, unresolved_keys, outside_period, worksheet, structure = read_register(workbook.read(), start, end)
        except InvalidRegister as error:
            form.add_error("workbook", gettext(str(error)))
        else:
            if not rows and outside_period and not issues:
                form.add_error("workbook", gettext(
                    "All invoice dates in %(workbook)s are outside the selected period. Change the period or "
                    "choose the company register for these dates."
                ) % {"workbook": workbook.name})
            else:
                matches, exceptions = reconcile(invoices, rows, unresolved_keys)
                workspace_keys = {tuple(invoice[field] for field in KEY_FIELDS) for invoice in invoices}
                no_shared_invoices = bool(workspace_keys and rows and not any(row.key in workspace_keys for row in rows))
                run = ReconciliationRun.objects.create(
                    company=company, actor=request.user, invoice_date_from=start, invoice_date_to=end,
                    workbook_name=workbook.name, worksheet=worksheet, matched_count=len(matches),
                    exception_count=len(exceptions),
                    snapshot={"matches": matches, "exceptions": exceptions, "issues": issues,
                              "outside_period": outside_period, "workspace_count": len(invoices), "usable": len(rows),
                              "no_shared_invoices": no_shared_invoices,
                              "source_export_id": selected_export.pk if selected_export else None, **structure},
                )
                return redirect("reconcile-result", run_id=run.id)
    return render(request, "register/reconciliation/compare.html", {
        "company": company, "period_form": period_form, "form": form, "period": period,
        "column_names": RECONCILIATION_COLUMNS, "result": None, "selected_export": selected_export,
        "oversized_export": oversized_export, "active_source_ids": active_source_ids,
    })


@login_required
@require_GET
@never_cache
def reconciliation_history(request):
    company = company_for(request, write=True)
    runs = ReconciliationRun.objects.filter(company=company).select_related("actor").defer("snapshot")
    filter_params = {key: request.GET[key] for key in ReconciliationHistoryForm.base_fields if request.GET.get(key)}
    filters = ReconciliationHistoryForm(filter_params or None)
    if filters.is_valid():
        values = filters.cleaned_data
        if values["q"]:
            runs = runs.filter(search_contains(values["q"], "workbook_name", "actor__username"))
        if values["start"]:
            runs = runs.filter(created_at__date__gte=values["start"])
        if values["end"]:
            runs = runs.filter(created_at__date__lte=values["end"])
        if values["status"] == "matched":
            runs = runs.filter(matched_count__gt=0)
        if values["status"] == "exceptions":
            runs = runs.filter(exception_count__gt=0)
    elif filters.is_bound:
        runs = runs.none()
    runs, sort = sort_table(
        runs, request.GET.get("sort", ""),
        {"workbook": Lower("workbook_name"), "date": "created_at",
         "period": ("invoice_date_from", "invoice_date_to"), "matched": "matched_count", "exceptions": "exception_count"},
        default="-date", aliases={"oldest": "date", "file": "workbook"},
    )
    page = Paginator(runs, 6).get_page(request.GET.get("page"))
    return render(request, "register/reconciliation/history.html", {
        "company": company, "runs": page, "filters": filters,
        "has_filters": bool(filter_params), "sort": sort,
        "page_numbers": page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1),
    })


@login_required
@require_GET
@never_cache
def reconciliation_result(request, run_id):
    company = company_for(request, write=True)
    run = get_object_or_404(ReconciliationRun.objects.select_related("actor"), company=company, pk=run_id)
    result = {**run.snapshot, "matched": run.matched_count}
    result["issue_row_count"] = len({issue["row"] for issue in result["issues"]})
    extra_columns = result.get("extra_columns", [])
    extra_cells = result.get("extra_cells", {})
    for item in result["matches"] + result["exceptions"]:
        rows = [item["workbook"]["number"]] if item["workbook"] else item.get("row_numbers", [])
        item["excel_rows"] = [
            {"number": row, "fields": [
                {"header": column["header"], "cell": f"{column['column']}{row}",
                 "value": extra_cells.get(str(row), {}).get(column["column"], "")}
                for column in extra_columns
            ]}
            for row in rows
        ]
    result["has_extra_cell_values"] = "extra_cells" in run.snapshot
    follow_ups = {item.position: item for item in run.follow_ups.select_related("assignee")}
    for position, item in enumerate(result["exceptions"], start=1):
        item["fields"] = exception_fields(item, result.get("columns", {}))
        item["follow_up"] = follow_ups.get(position)
    source_ids = {item["invoice"]["id"] for item in result["matches"] + result["exceptions"] if item["invoice"]}
    active_source_ids = {
        str(source_id) for source_id in Document.objects.filter(company=company, pk__in=source_ids).values_list("pk", flat=True)
    }
    repeat_export_id = result.get("source_export_id")
    if repeat_export_id and not Export.objects.filter(company=company, pk=repeat_export_id).exists():
        repeat_export_id = None
    return render(request, "register/reconciliation/result.html", {
        "company": company, "run": run, "result": result, "active_source_ids": active_source_ids,
        "repeat_export_id": repeat_export_id,
    })


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def reconciliation_follow_up(request, run_id, position):
    company = company_for(request, write=True)
    run = get_object_or_404(ReconciliationRun, company=company, pk=run_id)
    exceptions = run.snapshot["exceptions"]
    if not 1 <= position <= len(exceptions):
        raise Http404
    item = run.follow_ups.select_related("assignee").filter(position=position).first()
    form = ReconciliationFollowUpForm(
        company, request.POST if request.method == "POST" else None,
        initial={
            "status": item.status if item else ReconciliationFollowUp.Status.OPEN,
            "assignee": item.assignee_id if item else None,
            "revision": item.revision if item else 0,
        },
    )
    if form.is_valid() and save_follow_up(run, position, request.user, form):
        messages.success(request, gettext("Reconciliation follow-up saved."))
        return redirect("reconcile-follow-up", run_id=run.pk, position=position)
    return render(request, "register/reconciliation/follow_up.html", {
        "company": company, "run": run, "exception": exceptions[position - 1], "form": form,
        "item": item, "events": item.events.all() if item else (),
    })


@login_required
@require_GET
def download_reconciliation_template(request):
    company_for(request)
    return excel_download(template_workbook(), "reconciliation-template.xlsx")
