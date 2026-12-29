from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.http import FileResponse

from ..models import Document, Export, Review
from ..documents.relationships import effective_relationships

RECONCILIATION_EXPORT = "reconciliation"
CONFIRMED_EXPORT = "confirmed"
EXPORT_PURPOSES = {RECONCILIATION_EXPORT, CONFIRMED_EXPORT}
CONFIRMED_RULES_VERSION = "approved-relationships-v1"


def approved_documents(documents):
    decisions = Review.objects.filter(
        document_id=OuterRef("pk"), revision=OuterRef("revision"), action=OuterRef("approval_state"), approved=True,
    ).order_by("-pk")
    return documents.filter(
        status=Document.Status.APPROVED, approval_state__in=Document.CONFIRMED_STATES,
    ).annotate(export_decision_id=Subquery(decisions.values("pk")[:1])).filter(export_decision_id__isnull=False)


def effective_purchase_documents(documents, company):
    applied, superseded = effective_relationships(company)
    return documents.exclude(direction=Document.Direction.SALE).exclude(pk__in=superseded).filter(
        ~Q(extracted__has_key="relationship") | Q(pk__in=applied),
    )


def exported_invoice(document, snapshot=None):
    header = (snapshot if snapshot is not None else document.current)["header"]
    return {
        "id": str(document.pk),
        "revision": document.revision,
        "filename": document.filename,
        "seller_name": document.seller_name,
        "seller_tax_code": document.seller_tax_code,
        "number": document.invoice_number,
        "symbol": document.invoice_symbol,
        "issued": document.invoice_date.isoformat(),
        "currency": header["currency"],
        "total": header["total"],
        "decision_id": getattr(document, "export_decision_id", None),
    }


def export_options(company, actor, purpose, invoices, options=None, *, invoice_range=None):
    dates = [invoice["issued"] for invoice in invoices]
    start, end = invoice_range or (min(dates), max(dates))
    return {
        **(options or {}),
        "purpose": purpose,
        "company_name": company.name,
        "actor_name": actor.get_username(),
        "invoice_date_from": start,
        "invoice_date_to": end,
    }


def export_filename(purpose, batch_id=None):
    stem = f"invoice-batch-{batch_id}" if batch_id else "purchase-register"
    suffix = f"-{purpose}" if purpose in EXPORT_PURPOSES else ""
    return f"{stem}{suffix}.xlsx"


def archive_export(workbook, **fields):
    record = Export(**fields)
    record.file.save("result.xlsx", ContentFile(workbook.getvalue()), save=False)
    try:
        with transaction.atomic():
            record.save(force_insert=True)
    except Exception:
        record.file.delete(save=False)
        raise


def excel_download(workbook, filename):
    response = FileResponse(workbook, as_attachment=True, filename=filename,
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Cache-Control"] = "private, no-store"
    return response
