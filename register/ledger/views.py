from functools import wraps
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import OperationalError, connection
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from ..models.ledger import LedgerAccount, LedgerEntry, LedgerPeriod
from ..models.workspace import Membership
from ..workspace.access import company_for, membership_for
from . import services
from .forms import AccountForm, ClosePeriodForm, PeriodForm, PurchaseDraftForm, ReverseForm


def may_manage(request):
    return membership_for(request).role == Membership.Role.OWNER


def owner_company(request):
    membership = membership_for(request)
    if membership.role != Membership.Role.OWNER:
        raise PermissionDenied
    return membership.company


def retryable_ledger_write(view):
    @wraps(view)
    def handle(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except OperationalError as error:
            code = getattr(error.__cause__, "sqlite_errorcode", None)
            if (request.method != "POST" or connection.vendor != "sqlite" or code is None
                    or (code & 0xFF) not in (SQLITE_BUSY, SQLITE_LOCKED)):
                raise
            return HttpResponse(
                _("The ledger is busy. Return to the form and try again."),
                status=409, content_type="text/plain; charset=utf-8",
                headers={"Retry-After": "1", "Cache-Control": "no-store"},
            )
    return handle


def page(request, queryset):
    return Paginator(queryset, 25).get_page(request.GET.get("page"))


@login_required
@require_GET
@never_cache
def dashboard(request):
    company = company_for(request)
    entries = LedgerEntry.objects.filter(company=company).select_related("period", "source", "reverses")
    return render(request, "register/ledger/dashboard.html", {
        "company": company, "entries": page(request, entries),
        "periods": LedgerPeriod.objects.filter(company=company), "can_manage": may_manage(request),
        "can_write": membership_for(request).can_process,
    })


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
@retryable_ledger_write
def settings(request):
    company = owner_company(request)
    action = request.POST.get("action")
    account_form = AccountForm(request.POST if action == "account" else None, auto_id="id_account_%s")
    period_form = PeriodForm(request.POST if action == "period" else None, auto_id="id_period_%s")
    for form, service in ((account_form, services.create_account), (period_form, services.create_period)):
        if form.is_bound and form.is_valid():
            try:
                service(company, request.user, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return redirect("ledger-settings")
    return render(request, "register/ledger/settings.html", {
        "company": company, "account_form": account_form, "period_form": period_form,
        "accounts": LedgerAccount.objects.filter(company=company), "periods": LedgerPeriod.objects.filter(company=company),
    })


@login_required
@require_POST
@retryable_ledger_write
def close_period(request, period_id):
    company = owner_company(request)
    period = get_object_or_404(LedgerPeriod, company=company, pk=period_id)
    form = ClosePeriodForm(request.POST)
    try:
        if not form.is_valid():
            raise ValidationError(_("Confirm that you want to close this accounting period."))
        services.close_period(company, period, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("ledger-settings")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
@retryable_ledger_write
def draft(request):
    company = company_for(request, write=True)
    initial = {"source": request.GET.get("source")}
    form = PurchaseDraftForm(company, request.POST if request.method == "POST" else None, initial=initial)
    if form.is_valid():
        try:
            entry, created = services.draft_purchase(company, request.user, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if not created:
                messages.info(request, _("An active entry already exists for this purchase."))
            return redirect("ledger-entry", entry_id=entry.pk)
    return render(request, "register/ledger/draft.html", {"company": company, "form": form})


def load_entry(company, entry_id):
    return get_object_or_404(LedgerEntry.objects.select_related("source", "period", "reverses", "reversal"),
                             company=company, pk=entry_id)


def entry_page(request, company, entry, reverse_form=None, can_manage=None):
    if can_manage is None:
        can_manage = may_manage(request)
    return render(request, "register/ledger/entry.html", {
        "company": company, "entry": entry, "lines": entry.lines.all(), "can_manage": can_manage,
        "reverse_form": reverse_form if reverse_form is not None else ReverseForm(company),
    })


@login_required
@require_GET
@never_cache
def entry_detail(request, entry_id):
    company = company_for(request)
    return entry_page(request, company, load_entry(company, entry_id))


@login_required
@require_POST
@retryable_ledger_write
def post(request, entry_id):
    company = owner_company(request)
    entry = load_entry(company, entry_id)
    try:
        posted = services.post_entry(company, entry, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, _("Entry posted.") if posted else _("This entry is already posted."))
    return redirect("ledger-entry", entry_id=entry.pk)


@login_required
@require_POST
@retryable_ledger_write
def cancel(request, entry_id):
    company = owner_company(request)
    entry = load_entry(company, entry_id)
    try:
        services.cancel_draft(company, entry, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("ledger-entry", entry_id=entry.pk)


@login_required
@require_POST
@never_cache
@retryable_ledger_write
def reverse(request, entry_id):
    company = owner_company(request)
    entry = load_entry(company, entry_id)
    form = ReverseForm(company, request.POST)
    if form.is_valid():
        try:
            reversal, created = services.reverse_entry(company, entry, request.user, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if not created:
                messages.info(request, _("This entry already has a reversal."))
            return redirect("ledger-entry", entry_id=reversal.pk)
    return entry_page(request, company, entry, reverse_form=form, can_manage=True)


@login_required
@require_GET
@never_cache
def period_report(request, period_id):
    company = company_for(request)
    period = get_object_or_404(LedgerPeriod, company=company, pk=period_id)
    rows, debit, credit = services.trial_balance(company, period)
    entries = LedgerEntry.objects.filter(company=company, period=period, status=LedgerEntry.Status.POSTED)
    return render(request, "register/ledger/report.html", {
        "company": company, "period": period, "rows": rows, "debit": debit, "credit": credit,
        "entries": page(request, entries),
    })


@login_required
@require_GET
@never_cache
def account_report(request, period_id, account_id):
    company = company_for(request)
    period = get_object_or_404(LedgerPeriod, company=company, pk=period_id)
    account = get_object_or_404(LedgerAccount, company=company, pk=account_id)
    lines = services.posted_lines(company, period).filter(account=account).order_by("entry__posting_date", "pk")
    return render(request, "register/ledger/account_report.html", {
        "company": company, "period": period, "account": account, "lines": page(request, lines),
    })
