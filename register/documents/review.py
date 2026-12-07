from django.db import transaction
from django.utils.translation import gettext

from ..models import Company, Document, Review
from ..reporting.costing import InvalidAllocation, purchase_cost
from .approval import REVIEWABLE_STATUSES, locked_review_record, review_warnings, validate_for_approval
from .ingestion import matching_documents
from .invoice import LINE_LABELS


def save_purchase_cost(document, user, form):
    with transaction.atomic():
        locked, company, _ = locked_review_record(document, user)
        revision = form.cleaned_data["revision"]
        changed_message = gettext("This invoice changed while you were reviewing it. Reload the page.")
        if locked is None or locked.revision != revision or locked.approval_state != Document.ApprovalState.DRAFT:
            form.add_error(None, changed_message)
            return False

        invoice = locked.current
        parameters = form.parameters(invoice["header"]["currency"].upper())
        if parameters:
            try:
                purchase_cost(invoice, parameters)
            except InvalidAllocation as error:
                form.add_error(None, gettext(str(error)))
                return False
        if parameters != locked.costing:
            updated = Document.objects.filter(pk=locked.pk, revision=revision, approval_state=Document.ApprovalState.DRAFT).update(
                costing=parameters, revision=revision + 1,
            )
            if not updated:
                form.add_error(None, changed_message)
                return False
            Review.objects.create(document=locked, actor=user, snapshot={"costing": parameters},
                                  action=Review.Action.COSTING, revision=revision + 1,
                                  approval_mode=company.approval_mode)
    return True


def save_review(document, user, header_form, lines, approve, batch_mode=False):
    header = header_form.invoice_header()
    items = [{key: form.cleaned_data.get(key, "") for key in LINE_LABELS} for form in lines]
    note = header_form.cleaned_data["note"]
    with transaction.atomic():
        locked, company, _ = locked_review_record(document, user)
        if locked is None:
            header_form.add_error(None, gettext("This document was deleted from the workspace."))
            return False
        initial_status = locked.status
        if (initial_status not in REVIEWABLE_STATUSES or locked.approval_state != Document.ApprovalState.DRAFT
                or locked.revision != header_form.cleaned_data["revision"]):
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        before = locked.current
        direction = header_form.cleaned_data["direction"] if "direction" in header_form.data else locked.direction
        invoice = {**locked.extracted, **before, "header": header, "lines": items}
        if not note and (before.get("header") != header or before.get("lines") != items or direction != locked.direction):
            header_form.add_error("note", gettext("Describe your correction or how you resolved the exception."))
            return False
        locked.index_invoice(invoice)
        if approve:
            if company.approval_mode != Company.ApprovalMode.SOLO:
                header_form.add_error(None, gettext("This approval action is unavailable for this invoice."))
                return False
            if not validate_for_approval(locked, invoice, note, batch_mode=batch_mode, form=header_form):
                return False
        locked.reviewed = invoice
        locked.revision += 1
        if approve:
            locked.status = Document.Status.APPROVED
            locked.approval_state = Document.ApprovalState.CONFIRMED
        elif batch_mode and not review_warnings(locked, invoice, batch_mode=True) and not matching_documents(locked).exists():
            locked.status = Document.Status.READY
        else:
            locked.status = Document.Status.REVIEW
        updated = Document.objects.filter(pk=locked.pk, revision=locked.revision - 1,
                                          status=initial_status, approval_state=Document.ApprovalState.DRAFT).update(
            invoice_number=locked.invoice_number, invoice_symbol=locked.invoice_symbol,
            seller_name=locked.seller_name, seller_tax_code=locked.seller_tax_code,
            invoice_date=locked.invoice_date, direction=direction, reviewed=locked.reviewed, revision=locked.revision,
            status=locked.status, approval_state=locked.approval_state)
        if not updated:
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        Review.objects.create(document=locked, actor=user, note=note, snapshot={**invoice, "direction": direction}, approved=approve,
                              action=Review.Action.CONFIRMED if approve else Review.Action.SAVED,
                              revision=locked.revision, approval_mode=company.approval_mode)
    return True
