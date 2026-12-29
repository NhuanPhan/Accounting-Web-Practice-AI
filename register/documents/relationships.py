from decimal import localcontext

from django import forms
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext, gettext_lazy

from ..models.documents import Document, InvoiceRelationship
from .approval import locked_review_record
from .invoice import decimal_value, xml_financial_warnings
from .provenance import original_invoice_candidates


class ApplyRelationshipForm(forms.Form):
    original_review = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    related_review = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    note = forms.CharField(label=gettext_lazy("Reason"), max_length=500, widget=forms.Textarea(attrs={"rows": 2}))


class RelationshipUnavailable(ValueError):
    pass


def current_relationships(company):
    conditions = {}
    for key in ("original_review", "related_review"):
        conditions.update({
            f"{key}__document__company": company,
            f"{key}__document__deleted_at__isnull": True,
            f"{key}__document__status": Document.Status.APPROVED,
            f"{key}__document__approval_state__in": Document.CONFIRMED_STATES,
            f"{key}__revision": F(f"{key}__document__revision"),
            f"{key}__action": F(f"{key}__document__approval_state"),
            f"{key}__approved": True,
        })
    return InvoiceRelationship.objects.filter(**conditions)


def effective_relationships(company):
    """Return the current applied relationships and the originals they replace."""
    applied, superseded = set(), set()
    for original, related, kind in current_relationships(company).order_by().values_list(
        "original_review__document_id", "related_review__document_id", "kind",
    ):
        applied.add(related)
        if kind == InvoiceRelationship.Kind.REPLACEMENT:
            superseded.add(original)
    return applied, superseded


def approved_review(document):
    if document.status != Document.Status.APPROVED or document.approval_state not in Document.CONFIRMED_STATES:
        return None
    return document.reviews.filter(approved=True, action=document.approval_state,
                                   revision=document.revision).order_by("-pk").first()


def relationship_preview(document, candidates=None):
    kind = document.extracted.get("relationship", {}).get("kind")
    if kind not in InvoiceRelationship.Kind.values:
        raise RelationshipUnavailable(gettext("Only replacement and adjustment invoices can be applied."))
    if candidates is None:
        candidates = list(original_invoice_candidates(document))
    if len(candidates) != 1:
        raise RelationshipUnavailable(gettext("A single matching original invoice is required."))
    original = candidates[0]
    if original.extracted.get("relationship"):
        raise RelationshipUnavailable(gettext("Review connected invoice chains before applying this change."))
    original_review, related_review = approved_review(original), approved_review(document)
    if not original_review or not related_review:
        raise RelationshipUnavailable(gettext("Approve both invoice versions before applying this relationship."))
    if not document.invoice_date or not original.invoice_date or (
        (document.invoice_date.year, document.invoice_date.month) !=
        (original.invoice_date.year, original.invoice_date.month)
    ) or document.invoice_date < original.invoice_date:
        raise RelationshipUnavailable(gettext("This relationship requires dates in the same month, in invoice order."))

    before, after = original_review.snapshot, related_review.snapshot
    first, second = before.get("header", {}), after.get("header", {})
    currency = first.get("currency", "").strip().upper()
    direction = before.get("direction")
    if not currency or currency != second.get("currency", "").strip().upper() or (
        direction not in (Document.Direction.PURCHASE, Document.Direction.SALE)
        or direction != after.get("direction")
    ):
        raise RelationshipUnavailable(gettext("Both invoices must use the same currency and invoice direction."))
    if first.get("seller_tax_code", "").upper() != second.get("seller_tax_code", "").upper():
        raise RelationshipUnavailable(gettext("Both invoices must identify the same seller."))
    first_buyer, second_buyer = (snapshot.get("buyer_tax_code", "").upper() for snapshot in (first, second))
    if first_buyer and second_buyer and first_buyer != second_buyer:
        raise RelationshipUnavailable(gettext("Both invoices must identify the same buyer."))
    old_total, new_total = (decimal_value(header.get("total", "")) for header in (first, second))
    if old_total is None or new_total is None or xml_financial_warnings(before) or xml_financial_warnings(after):
        raise RelationshipUnavailable(gettext("Both approved versions must have valid amounts."))

    existing = current_relationships(document.company_id)
    if existing.filter(related_review__document_id=document.pk).exists():
        raise RelationshipUnavailable(gettext("This relationship is already applied."))
    incoming = existing.filter(original_review__document_id=original.pk)
    if kind == InvoiceRelationship.Kind.ADJUSTMENT:
        incoming = incoming.filter(kind=InvoiceRelationship.Kind.REPLACEMENT)
    if incoming.exists():
        raise RelationshipUnavailable(gettext("Review connected invoice chains before applying this change."))

    with localcontext() as context:
        context.prec = 64
        difference = new_total - old_total if kind == InvoiceRelationship.Kind.REPLACEMENT else new_total
    return {"kind": kind, "original_review": original_review, "related_review": related_review,
            "original_amount": old_total, "related_amount": new_total, "difference": difference, "currency": currency}


@transaction.atomic
def apply_relationship(document, actor, form):
    locked, _, member = locked_review_record(document, actor)
    if not member.can_manage:
        raise PermissionDenied
    if locked is None:
        form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
        return False
    try:
        approval = relationship_preview(locked, list(original_invoice_candidates(locked, lock=True)))
    except RelationshipUnavailable as error:
        form.add_error(None, str(error))
        return False
    original_review, related_review = approval["original_review"], approval["related_review"]
    if original_review.pk != form.cleaned_data["original_review"] or related_review.pk != form.cleaned_data["related_review"]:
        form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
        return False
    InvoiceRelationship.objects.create(original_review=original_review, related_review=related_review,
                                       kind=approval["kind"], actor=actor, note=form.cleaned_data["note"])
    return True
