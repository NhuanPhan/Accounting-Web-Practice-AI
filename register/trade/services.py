from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import DecimalValidator
from django.db import IntegrityError, transaction
from django.db.models.fields.json import KeyTextTransform, KeyTransform
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

from ..administration.services import locked_users
from ..documents.invoice import decimal_value
from ..documents.relationships import approved_review, effective_relationships
from ..models.documents import Document
from ..models.trade import BusinessTransaction, BusinessTransactionEvent, CatalogItem, ExpenseCategory, Partner
from ..models.workspace import Company, Membership


INVOICE_IDENTITY_FIELDS = ("seller_tax_code", "symbol", "number")


def normalized_tax_identifier(value):
    return re.sub(r"[-\s]", "", value).upper()


def locked_trade_context(company, actor):
    actor = locked_users(actor.pk)[actor.pk]
    company = Company.objects.select_for_update().get(pk=company.pk)
    member = Membership.objects.select_for_update().filter(
        user=actor, company=company, disabled_at__isnull=True,
    ).first()
    if company.archived_at or not actor.is_active or member is None or not member.can_process:
        raise PermissionDenied
    return company, member


def eligible_purchase_documents(company):
    _, superseded = effective_relationships(company)
    return Document.objects.filter(company=company, direction=Document.Direction.PURCHASE).exclude(
        extracted__has_key="relationship",
    ).exclude(pk__in=superseded)


def current_purchase_source(company, document_id, *, lock=False):
    sources = eligible_purchase_documents(company)
    if lock:
        sources = sources.select_for_update()
    document = sources.filter(pk=document_id).first()
    review = approved_review(document) if document is not None else None
    if review is None or review.snapshot.get("direction") != Document.Direction.PURCHASE:
        raise ValidationError(gettext("Choose a current approved purchase invoice without a related change."))
    return review


def invoice_identity(values):
    # Match the source invoice index without converting an identifier to a number.
    return tuple(str(value or "").strip().upper() for value in values)


def ensure_new_purchase(company, source):
    purchases = BusinessTransaction.objects.filter(
        company=company, kind=BusinessTransaction.Kind.PURCHASE,
    ).exclude(status=BusinessTransaction.Status.CANCELLED)
    header = source.snapshot.get("header")
    if not isinstance(header, dict):
        raise ValidationError(gettext("The approved invoice must have a valid invoice header."))
    identity = invoice_identity(header.get(key) for key in INVOICE_IDENTITY_FIELDS)
    if not all(identity):
        raise ValidationError(gettext("The approved invoice must have a valid invoice header."))
    if not purchases.filter(source_document_id=source.document_id).exists():
        # The invoice can have a different document ID after removal and reimport.
        # Read past identities from immutable decisions, not editable document fields.
        previous_header = KeyTransform("header", "source_review__snapshot")
        previous = purchases.order_by().values_list(
            *(KeyTextTransform(key, previous_header) for key in INVOICE_IDENTITY_FIELDS),
        )
        if not any(invoice_identity(values) == identity for values in previous.iterator()):
            return
    raise ValidationError(gettext("A purchase record already uses this invoice."))


def exact_amounts(subtotal, tax, total):
    amounts = (subtotal, tax, total)
    if any(value is None for value in amounts):
        raise ValidationError(gettext("The source must include subtotal, tax and total."))
    # SQLite stores fixed-point fields through NUMERIC affinity. Keep accepted values exact on both engines.
    for amount in amounts:
        DecimalValidator(26, 8)(amount)
        if len(amount.normalize().as_tuple().digits) > 15 or amount.adjusted() > 14:
            raise ValidationError(gettext("The amount exceeds the supported precision."))
    if min(amounts) < 0 or not total or subtotal + tax != total:
        raise ValidationError(gettext("Subtotal and tax must add up to a positive total."))
    return dict(zip(("subtotal", "tax", "total"), amounts, strict=True))


def purchase_values(review, partner):
    header = review.snapshot.get("header", {})
    if not isinstance(header, dict):
        raise ValidationError(gettext("The approved invoice must have a valid invoice header."))
    source_tax = normalized_tax_identifier(str(header.get("seller_tax_code") or ""))
    if not source_tax or source_tax != normalized_tax_identifier(partner.tax_identifier):
        raise ValidationError(gettext("Choose a supplier whose tax identifier matches the approved invoice."))
    try:
        issued_on = date.fromisoformat(header.get("date") or "")
    except (TypeError, ValueError) as error:
        raise ValidationError(gettext("The approved invoice must have a valid invoice date.")) from error
    currency = str(header.get("currency") or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValidationError(gettext("The approved invoice must have a valid currency code."))
    amounts = exact_amounts(*(decimal_value(str(header.get(field, ""))) for field in ("subtotal", "tax", "total")))
    return {"source_document": review.document, "source_review": review, "issued_on": issued_on,
            "currency": currency, **amounts}


def sale_values(data):
    quantity, price, rate = (data[name] for name in ("quantity", "unit_price", "tax_rate"))
    if quantity <= 0 or price <= 0 or not 0 <= rate <= 100:
        raise ValidationError(gettext("Enter positive quantities and prices and a tax rate from 0 to 100."))
    with localcontext() as context:
        context.prec = 45
        subtotal = (quantity * price).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        tax = (subtotal * rate / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        amounts = exact_amounts(subtotal, tax, subtotal + tax)
    return {"issued_on": data["issued_on"], "currency": "VND", "description": data["description"],
            "quantity": quantity, "unit_price": price, "tax_rate": rate, **amounts}


@transaction.atomic
def create_transaction(company, actor, kind, data):
    company, _ = locked_trade_context(company, actor)
    if kind not in BusinessTransaction.Kind.values:
        raise ValidationError(gettext("Choose a valid internal document type."))
    purchase = kind == BusinessTransaction.Kind.PURCHASE
    role = {"is_supplier" if purchase else "is_customer": True}
    partner = Partner.objects.select_for_update().filter(company=company, is_active=True,
                                                         pk=data["partner"].pk, **role).first()
    if partner is None:
        raise ValidationError(gettext("Choose an active partner with the appropriate role."))
    product = None
    if data.get("product"):
        product = CatalogItem.objects.select_for_update().filter(
            company=company, pk=data["product"].pk, kind=CatalogItem.Kind.SERVICE, is_active=True,
        ).first()
        if product is None:
            raise ValidationError(gettext("Choose an active service item."))
    category = None
    if purchase:
        category = ExpenseCategory.objects.select_for_update().filter(
            company=company, is_active=True, pk=data["expense_category"].pk,
        ).first()
        if category is None:
            raise ValidationError(gettext("Choose an active expense category."))
        selected = data["source_review"]
        source = current_purchase_source(company, selected.document_id, lock=True)
        if selected.pk != source.pk:
            raise ValidationError(gettext("The approved invoice version changed. Select it again."))
        ensure_new_purchase(company, source)
        values = purchase_values(source, partner)
    else:
        if product is None:
            raise ValidationError(gettext("Choose an active service item."))
        values = sale_values(data)
    reference = data["reference"].upper()
    records = BusinessTransaction.objects.filter(company=company, kind=kind)
    if records.filter(reference__iexact=reference).exists():
        raise ValidationError(gettext("This internal reference is already in use."))
    catalog = {
        "partner": {"code": partner.code, "name": partner.name, "tax_identifier": partner.tax_identifier},
        "product": {"code": product.code, "name": product.name, "unit": product.unit} if product else None,
        "expense_category": {"code": category.code, "name": category.name} if category else None,
    }
    try:
        with transaction.atomic():
            document = records.create(company=company, kind=kind, reference=reference, partner=partner,
                                      product=product, expense_category=category, catalog_snapshot=catalog,
                                      created_by=actor, **values)
    except IntegrityError as error:
        raise ValidationError(gettext("The internal reference or source invoice is already in use.")) from error
    document.events.create(actor=actor, status=document.status)
    return document


ACTIONS = {
    "confirm": gettext_noop("Confirm internal document"),
    "submit": gettext_noop("Submit for approval"),
    "approve": gettext_noop("Approve internal document"),
    "return": gettext_noop("Return to draft"),
    "cancel": gettext_noop("Cancel internal document"),
}


def available_actions(document, member, company):
    if not member.can_process:
        return []
    if document.status == BusinessTransaction.Status.DRAFT:
        actions = ["confirm" if company.approval_mode == Company.ApprovalMode.SOLO else "submit"]
        if member.can_manage or member.user_id == document.created_by_id:
            actions.append("cancel")
        return actions
    if document.status == BusinessTransaction.Status.PENDING:
        actions = []
        if member.role == Membership.Role.OWNER and member.user_id not in {
            document.created_by_id, document.submitted_by_id,
        }:
            actions.extend(["approve", "return"])
        if member.can_manage or member.user_id == document.submitted_by_id:
            actions.append("cancel")
        return actions
    return []


@transaction.atomic
def change_status(company, actor, document_id, action, note):
    company, member = locked_trade_context(company, actor)
    document = BusinessTransaction.objects.select_for_update().get(company=company, pk=document_id)
    if action not in available_actions(document, member, company):
        raise ValidationError(gettext("This action is unavailable for the current role or status."))
    if action in {"return", "cancel"} and not note:
        raise ValidationError(gettext("Enter a reason for this action."))
    if action in {"submit", "confirm", "approve"} and document.source_document_id:
        source = current_purchase_source(company, document.source_document_id, lock=True)
        if source.pk != document.source_review_id:
            raise ValidationError(gettext("The approved invoice version changed. Cancel and recreate the draft."))
    status = BusinessTransaction.Status
    if action == "submit":
        document.status = status.PENDING
        document.submitted_by = member.user
        document.submitted_at = timezone.now()
    elif action in {"confirm", "approve"}:
        document.status = status.APPROVED
        document.approved_by = member.user
        document.approved_at = timezone.now()
    elif action == "return":
        document.status = status.DRAFT
        document.submitted_by = None
        document.submitted_at = None
    else:
        document.status = status.CANCELLED
    document.save(update_fields=["status", "submitted_by", "submitted_at", "approved_by", "approved_at"])
    document.events.create(actor=member.user, status=document.status, note=note)
    return document
