from decimal import Decimal, localcontext

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from ..models.ledger import LedgerAccount, LedgerEntry, LedgerLine, LedgerPeriod
from ..models.trade import BusinessTransaction
from ..models.workspace import Membership
from ..trade.services import current_purchase_source, locked_trade_context

MAX_AMOUNT = Decimal("999999999999999")


def lock_ledger_workspace(company, actor, *, owner=True):
    _, member = locked_trade_context(company, actor)
    if owner and member.role != Membership.Role.OWNER:
        raise PermissionDenied


@transaction.atomic
def create_account(company, actor, code, name):
    lock_ledger_workspace(company, actor)
    if LedgerAccount.objects.filter(company=company, code=code).exists():
        raise ValidationError(_("An account already uses this code."))
    return LedgerAccount.objects.create(company=company, code=code, name=name)


@transaction.atomic
def create_period(company, actor, name, start, end):
    lock_ledger_workspace(company, actor)
    if start > end:
        raise ValidationError(_("The period start date must be on or before its end date."))
    if LedgerPeriod.objects.filter(company=company).filter(
        Q(start__lte=end, end__gte=start) | Q(name=name),
    ).exists():
        raise ValidationError(_("This period overlaps an existing period or reuses its name."))
    return LedgerPeriod.objects.create(company=company, name=name, start=start, end=end)


@transaction.atomic
def close_period(company, period, actor):
    lock_ledger_workspace(company, actor)
    period = LedgerPeriod.objects.select_for_update().get(company=company, pk=period.pk)
    if period.closed_at:
        return
    if period.entries.filter(status=LedgerEntry.Status.DRAFT).exists():
        raise ValidationError(_("Post or cancel all drafts before closing the period."))
    period.closed_at = timezone.now()
    period.closed_by = actor
    period.save(update_fields=("closed_at", "closed_by"))


def locked_period(company, period, posting_date):
    period = LedgerPeriod.objects.select_for_update().filter(company=company, pk=period.pk).first()
    if period is None or period.closed_at or not period.start <= posting_date <= period.end:
        raise ValidationError(_("Choose an open period that includes the posting date."))
    return period


def check_source(company, source):
    if (source.company_id != company.pk or source.kind != BusinessTransaction.Kind.PURCHASE
            or source.status != BusinessTransaction.Status.APPROVED):
        raise ValidationError(_("Choose an approved purchase from this company."))
    if source.currency != "VND":
        raise ValidationError(_("This ledger accepts purchases in VND."))
    amounts = (source.subtotal, source.tax, source.total)
    if any(value < 0 or value > MAX_AMOUNT or value != value.to_integral_value() for value in amounts):
        raise ValidationError(_("Use nonnegative whole-unit amounts within the ledger limit."))
    if source.subtotal <= 0 or source.subtotal + source.tax != source.total:
        raise ValidationError(_("The purchase subtotal plus tax must equal its positive total."))
    if (not source.source_document_id or
            current_purchase_source(company, source.source_document_id, lock=True).pk != source.source_review_id):
        raise ValidationError(_("The source invoice is no longer the current approved purchase."))


def new_line(entry, account, side, amount):
    return LedgerLine(entry=entry, account=account, account_code=account.code,
                      account_name=account.name, side=side, amount=amount)


def validate_lines(entry, lines, *, allow_inactive=False):
    if len(lines) < 2 or any(
        line.account.company_id != entry.company_id
        or (not allow_inactive and not line.account.active)
        or line.side not in LedgerLine.Side.values
        or not 0 < line.amount <= MAX_AMOUNT
        or line.amount != line.amount.to_integral_value()
        for line in lines
    ):
        raise ValidationError(_("Each ledger line needs a valid account and a positive whole-unit amount."))
    debit = sum(line.amount for line in lines if line.side == LedgerLine.Side.DEBIT)
    credit = sum(line.amount for line in lines if line.side == LedgerLine.Side.CREDIT)
    if debit <= 0 or debit != credit:
        raise ValidationError(_("Debits and credits must balance."))


@transaction.atomic
def draft_purchase(company, actor, source, period, debit_account, credit_account, tax_account=None):
    lock_ledger_workspace(company, actor, owner=False)
    source = BusinessTransaction.objects.select_for_update().get(company=company, pk=source.pk)
    existing = LedgerEntry.objects.filter(company=company, source=source).exclude(
        status=LedgerEntry.Status.CANCELED,
    ).first()
    if existing:
        return existing, False
    check_source(company, source)
    period = locked_period(company, period, source.issued_on)
    selected = [debit_account, credit_account]
    if source.tax > 0 and tax_account is None:
        raise ValidationError(_("Select a separate tax account for this purchase."))
    if source.tax == 0 and tax_account is not None:
        raise ValidationError(_("Clear the separate tax account for a purchase with zero tax."))
    if tax_account:
        selected.append(tax_account)
    ids = {account.pk for account in selected}
    accounts = LedgerAccount.objects.select_for_update().filter(company=company, active=True, pk__in=ids).in_bulk()
    if len(accounts) != len(selected):
        raise ValidationError(_("Select different active accounts from this company."))
    entry = LedgerEntry.objects.create(company=company, source=source, period=period, created_by=actor,
                                       posting_date=source.issued_on, description=source.reference)
    lines = [
        new_line(entry, accounts[debit_account.pk], LedgerLine.Side.DEBIT, source.subtotal),
        new_line(entry, accounts[credit_account.pk], LedgerLine.Side.CREDIT, source.total),
    ]
    if tax_account:
        lines.append(new_line(entry, accounts[tax_account.pk], LedgerLine.Side.DEBIT, source.tax))
    validate_lines(entry, lines)
    LedgerLine.objects.bulk_create(lines)
    return entry, True


def save_finalization(entry, actor, status):
    entry.status = status
    entry.finalized_by = actor
    entry.finalized_at = timezone.now()
    entry.save(update_fields=("status", "finalized_by", "finalized_at"))


@transaction.atomic
def post_entry(company, entry, actor):
    lock_ledger_workspace(company, actor)
    entry = LedgerEntry.objects.select_for_update().get(company=company, pk=entry.pk)
    if entry.status == LedgerEntry.Status.POSTED:
        return False
    if entry.status != LedgerEntry.Status.DRAFT or not entry.source_id:
        raise ValidationError(_("Only an active purchase draft can be posted."))
    locked_period(company, entry.period, entry.posting_date)
    source = BusinessTransaction.objects.select_for_update().get(company=company, pk=entry.source_id)
    check_source(company, source)
    lines = list(entry.lines.select_related("account"))
    validate_lines(entry, lines)
    debits = sorted(line.amount for line in lines if line.side == LedgerLine.Side.DEBIT)
    credits = [line.amount for line in lines if line.side == LedgerLine.Side.CREDIT]
    expected_debits = sorted([source.subtotal] + ([source.tax] if source.tax else []))
    if debits != expected_debits or credits != [source.total]:
        raise ValidationError(_("The draft amounts differ from the approved purchase."))
    save_finalization(entry, actor, LedgerEntry.Status.POSTED)
    return True


@transaction.atomic
def cancel_draft(company, entry, actor):
    lock_ledger_workspace(company, actor)
    entry = LedgerEntry.objects.select_for_update().get(company=company, pk=entry.pk)
    if entry.status == LedgerEntry.Status.CANCELED:
        return
    if entry.status != LedgerEntry.Status.DRAFT:
        raise ValidationError(_("Only a draft can be canceled."))
    save_finalization(entry, actor, LedgerEntry.Status.CANCELED)


@transaction.atomic
def reverse_entry(company, entry, actor, period, posting_date, reason):
    lock_ledger_workspace(company, actor)
    entry = LedgerEntry.objects.select_for_update().get(company=company, pk=entry.pk)
    if entry.status != LedgerEntry.Status.POSTED or entry.reverses_id:
        raise ValidationError(_("Choose a posted original entry to reverse."))
    existing = LedgerEntry.objects.filter(company=company, reverses=entry).first()
    if existing:
        return existing, False
    if posting_date < entry.posting_date:
        raise ValidationError(_("The reversal date cannot precede the original posting date."))
    period = locked_period(company, period, posting_date)
    old_lines = list(entry.lines.select_related("account"))
    validate_lines(entry, old_lines, allow_inactive=True)
    reversal = LedgerEntry.objects.create(
        company=company, reverses=entry, period=period, posting_date=posting_date, created_by=actor, description=reason,
        status=LedgerEntry.Status.POSTED, finalized_by=actor, finalized_at=timezone.now(),
    )
    LedgerLine.objects.bulk_create([
        LedgerLine(entry=reversal, account=line.account, account_code=line.account_code, account_name=line.account_name,
                   side=LedgerLine.Side.CREDIT if line.side == LedgerLine.Side.DEBIT else LedgerLine.Side.DEBIT,
                   amount=line.amount)
        for line in old_lines
    ])
    return reversal, True


def posted_lines(company, period):
    return LedgerLine.objects.filter(
        entry__company=company, entry__period=period, entry__status=LedgerEntry.Status.POSTED,
    ).select_related("entry", "account")


def trial_balance(company, period):
    rows = {}
    with localcontext() as context:
        context.prec = 40
        for line in posted_lines(company, period).iterator(chunk_size=500):
            row = rows.setdefault(line.account_id, {"account": line.account, "debit": Decimal(0), "credit": Decimal(0)})
            row[line.side] += line.amount
        for row in rows.values():
            row["net"] = row["debit"] - row["credit"]
        debit = sum((row["debit"] for row in rows.values()), Decimal(0))
        credit = sum((row["credit"] for row in rows.values()), Decimal(0))
    return sorted(rows.values(), key=lambda row: row["account"].code), debit, credit
