"""Load all models for the register app and preserve historical imports."""

from .administration import (
    CompanyCreationCode,
    CompanyCreationRequest,
    PlatformAccess,
    PlatformAuditEvent,
    PlatformNotificationRead,
    RemovedCompanyFile,
)
from .batches import UploadBatch, UploadBatchItem
from .documents import Document, InvoiceRelationship, Review, original_path
from .imports import ActiveImportRecords, ImportRecord
from .ledger import LedgerAccount, LedgerEntry, LedgerLine, LedgerPeriod
from .reconciliation import ReconciliationFollowUp, ReconciliationFollowUpEvent, ReconciliationRun
from .reporting import Export, export_path
from .trade import BusinessTransaction, BusinessTransactionEvent, CatalogItem, ExpenseCategory, Partner
from .workspace import Company, CompanyJoinRequest, Invitation, Membership, WorkbookColumnMapping, company_registration_key

# Historical migrations import the upload path callables from register.models.
__all__ = [
    "ActiveImportRecords",
    "BusinessTransaction",
    "BusinessTransactionEvent",
    "CatalogItem",
    "Company",
    "CompanyCreationCode",
    "CompanyCreationRequest",
    "CompanyJoinRequest",
    "Document",
    "Export",
    "ExpenseCategory",
    "ImportRecord",
    "Invitation",
    "InvoiceRelationship",
    "LedgerAccount",
    "LedgerEntry",
    "LedgerLine",
    "LedgerPeriod",
    "Membership",
    "Partner",
    "PlatformAccess",
    "PlatformAuditEvent",
    "PlatformNotificationRead",
    "ReconciliationFollowUp",
    "ReconciliationFollowUpEvent",
    "ReconciliationRun",
    "RemovedCompanyFile",
    "Review",
    "UploadBatch",
    "UploadBatchItem",
    "WorkbookColumnMapping",
    "company_registration_key",
    "export_path",
    "original_path",
]
