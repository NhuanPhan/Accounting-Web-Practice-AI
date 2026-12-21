from hashlib import sha256

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction

from ..models import Document
from .classification import infer_direction
from .formats import parse_invoice_file
from .invoice import InvalidInvoice, UnsupportedInvoice, indexable_invoice

EXPORTABLE_STATUSES = (Document.Status.READY, Document.Status.APPROVED)


def ingest(company, user, filename, raw):
    digest = sha256(raw).hexdigest()
    existing = Document.objects.filter(company=company, digest=digest).first()
    if existing is not None:
        return existing, False

    document = Document(company=company, uploaded_by=user, filename=filename, digest=digest)
    try:
        document.schema_version, document.extracted = parse_invoice_file(filename, raw)
    except InvalidInvoice as error:
        document.status, document.error = Document.Status.INVALID, str(error)
    except UnsupportedInvoice as error:
        document.status, document.error = Document.Status.UNSUPPORTED, str(error)
    else:
        document.status = Document.Status.REVIEW
        document.index_invoice(indexable_invoice(document.extracted))
        document.direction = infer_direction(document.extracted, company.tax_identifier)

    document.original.save(filename, ContentFile(raw), save=False)
    try:
        with transaction.atomic():
            document.save(force_insert=True)
    except IntegrityError:
        document.original.delete(save=False)
        existing = Document.objects.filter(company=company, digest=digest).first()
        if existing is not None:
            return existing, False
        raise
    except Exception:
        document.original.delete(save=False)
        raise
    return document, True


def matching_documents(document):
    if not all((document.seller_tax_code, document.invoice_symbol, document.invoice_number)):
        return Document.objects.none()
    return Document.objects.filter(company_id=document.company_id, seller_tax_code=document.seller_tax_code,
                                   invoice_symbol=document.invoice_symbol,
                                   invoice_number=document.invoice_number).exclude(pk=document.pk)
