from django.db import transaction
from django.utils.translation import gettext

from ..models import Document, Review
from ..reporting.costing import InvalidAllocation, purchase_cost
from .ingestion import EXPORTABLE_STATUSES, matching_documents
from .invoice import LINE_LABELS, batch_validation, invoice_warnings


def save_purchase_cost(document, user, form):
    with transaction.atomic():
        locked = Document.objects.select_for_update().filter(pk=document.pk).first()
        revision = form.cleaned_data["revision"]
        changed_message = gettext("This invoice changed while you were reviewing it. Reload the page.")
        if locked is None or locked.revision != revision:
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
            updated = Document.objects.filter(pk=locked.pk, revision=revision).update(
                costing=parameters, revision=revision + 1,
            )
            if not updated:
                form.add_error(None, changed_message)
                return False
            Review.objects.create(document=locked, actor=user, snapshot={"costing": parameters})
    return True


def save_review(document, user, header_form, lines, approve, batch_mode=False):
    invoice = {"header": header_form.invoice_header(),
               "lines": [{key: form.cleaned_data.get(key, "") for key in LINE_LABELS} for form in lines]}
    note = header_form.cleaned_data["note"]
    warnings = batch_validation(invoice) if batch_mode else invoice_warnings(invoice)
    if (invoice != document.current or (approve and warnings)) and not note:
        header_form.add_error("note", gettext("Describe your correction or how you resolved the exception."))
        return False

    with transaction.atomic():
        locked = Document.objects.select_for_update().filter(pk=document.pk).first()
        if locked is None:
            header_form.add_error(None, gettext("This document was deleted from the workspace."))
            return False
        initial_status = locked.status
        editable_statuses = (Document.Status.REVIEW, Document.Status.READY) if batch_mode else (Document.Status.REVIEW,)
        if initial_status not in editable_statuses or locked.revision != header_form.cleaned_data["revision"]:
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        locked.index_invoice(invoice)
        matches = matching_documents(locked)
        if approve and matches.filter(status__in=EXPORTABLE_STATUSES).exists():
            header_form.add_error(None, gettext("An invoice with this seller tax code, symbol, and number is already approved or ready to export."))
            return False
        if batch_mode and approve and not note and matches.exists():
            header_form.add_error("note", gettext("Explain why this invoice should be used for the duplicate key."))
            return False
        locked.reviewed = invoice
        locked.revision += 1
        if approve:
            locked.status = Document.Status.APPROVED
        elif batch_mode:
            locked.status = Document.Status.READY if not warnings and not matches.exists() else Document.Status.REVIEW
        updated = Document.objects.filter(pk=locked.pk, revision=locked.revision - 1,
                                          status=initial_status).update(
            invoice_number=locked.invoice_number, invoice_symbol=locked.invoice_symbol,
            seller_name=locked.seller_name, seller_tax_code=locked.seller_tax_code,
            invoice_date=locked.invoice_date, reviewed=locked.reviewed, revision=locked.revision,
            status=locked.status)
        if not updated:
            header_form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
            return False
        Review.objects.create(document=locked, actor=user, note=note, snapshot=invoice, approved=approve)
    return True
