from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from ..models.trade import BusinessTransaction
from ..reporting.exports import excel_download
from ..search import search_contains
from ..workspace.access import company_for, membership_for
from .forms import CATALOGS, PurchaseForm, SaleForm, TradeFilter, TradeStateForm
from .reporting import effective_transactions, trade_totals, trade_workbook
from .services import ACTIONS, available_actions, change_status, create_transaction, locked_trade_context

TRADE_EXPORT_LIMIT = 2000


@login_required
@require_GET
@never_cache
def home(request):
    company = company_for(request)
    selection = TradeFilter(request.GET, company=company)
    scope = selection.scope(BusinessTransaction.objects.filter(company=company))
    approved = effective_transactions(company, scope)
    rows = Paginator(scope, 20).get_page(request.GET.get("page"))
    eligible = set(approved.filter(pk__in=[row.pk for row in rows]).values_list("pk", flat=True))
    for row in rows:
        row.source_changed = row.status == BusinessTransaction.Status.APPROVED and row.pk not in eligible
    return render(request, "register/trade/home.html", {
        "company": company, "selection": selection, "rows": rows, "totals": trade_totals(approved),
        "can_process": membership_for(request).can_process, "query": request.GET.urlencode(),
    })


@login_required
@require_GET
@never_cache
def export(request):
    company = company_for(request, write=True)
    filters = TradeFilter(request.GET, company=company)
    scope = filters.scope(BusinessTransaction.objects.filter(company=company))
    if not filters.is_valid():
        messages.error(request, gettext("Check the selected report filters."))
        return redirect("trade-home")
    approved = effective_transactions(company, scope)
    ids = list(approved.values_list("pk", flat=True)[:TRADE_EXPORT_LIMIT + 1])
    if not ids:
        messages.error(request, gettext("There are no approved internal documents to export."))
        return redirect("trade-home")
    if len(ids) > TRADE_EXPORT_LIMIT:
        messages.error(request, gettext("Select a shorter period with at most 2,000 records."))
        return redirect("trade-home")
    return excel_download(trade_workbook(scope.filter(pk__in=ids)), "chung-tu-mua-ban.xlsx")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def catalog(request, catalog_type, record_id=None):
    company = company_for(request, write=request.method == "POST" or record_id is not None)
    if catalog_type not in CATALOGS:
        raise Http404
    form_type, title = CATALOGS[catalog_type]
    model = form_type._meta.model
    records = model.objects.filter(company=company)
    instance = get_object_or_404(records, pk=record_id) if record_id else model(company=company, is_active=True)
    can_process = membership_for(request).can_process
    query = request.GET.get("q", "").strip()[:150]
    listing = records.filter(search_contains(query, "name", "code")) if query else records
    form = form_type(request.POST if request.method == "POST" else None, instance=instance) if can_process else None
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                locked_trade_context(company, request.user)
                if record_id:
                    get_object_or_404(records.select_for_update(), pk=record_id)
                form.save()
        except IntegrityError:
            form.add_error(None, gettext("This code or tax identifier is already in use."))
        else:
            messages.success(request, gettext("Catalog entry saved."))
            return redirect("trade-catalog", catalog_type=catalog_type)
    return render(request, "register/trade/catalog.html", {
        "company": company, "title": title, "catalog_type": catalog_type, "form": form, "editing": record_id,
        "rows": Paginator(listing, 20).get_page(request.GET.get("page")), "query": query,
    })


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def create(request, kind):
    company = company_for(request, write=True)
    if kind not in BusinessTransaction.Kind.values:
        raise Http404
    purchase = kind == BusinessTransaction.Kind.PURCHASE
    form_type = PurchaseForm if purchase else SaleForm
    form = form_type(request.POST if request.method == "POST" else None, company=company)
    if request.method == "POST" and form.is_valid():
        try:
            document = create_transaction(company, request.user, kind, form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            return redirect("trade-detail", transaction_id=document.pk)
    return render(request, "register/trade/create.html", {
        "company": company, "form": form, "purchase": purchase,
    })


@login_required
@require_GET
@never_cache
def detail(request, transaction_id):
    company = company_for(request)
    document = get_object_or_404(BusinessTransaction.objects.select_related(
        "source_review", "source_document", "created_by", "approved_by",
    ), company=company, pk=transaction_id)
    return render_detail(request, company, document, TradeStateForm())


def render_detail(request, company, document, form):
    member = membership_for(request)
    actions = available_actions(document, member, company)
    approved = document.status == BusinessTransaction.Status.APPROVED
    source_changed = approved and document.source_review_id and not effective_transactions(
        company, BusinessTransaction.objects.filter(company=company, pk=document.pk),
    ).exists()
    return render(request, "register/trade/detail.html", {
        "company": company, "document": document, "form": form,
        "actions": [(key, ACTIONS[key]) for key in actions],
        "events": document.events.select_related("actor"),
        "source_changed": source_changed,
        "can_prepare_ledger": (approved and document.kind == BusinessTransaction.Kind.PURCHASE
                               and document.currency == "VND" and member.can_process and not source_changed),
    })


@login_required
@require_POST
@never_cache
def transition(request, transaction_id):
    company = company_for(request, write=True)
    document = get_object_or_404(BusinessTransaction, company=company, pk=transaction_id)
    form = TradeStateForm(request.POST)
    if form.is_valid():
        try:
            change_status(company, request.user, document.pk, request.POST.get("action"), form.cleaned_data["note"])
        except BusinessTransaction.DoesNotExist as error:
            raise Http404 from error
        except ValidationError as error:
            document.refresh_from_db()
            form.add_error(None, error)
        else:
            return redirect("trade-detail", transaction_id=document.pk)
    return render_detail(request, company, document, form)
