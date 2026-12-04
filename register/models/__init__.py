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
from .documents import Document, Review, original_path
from .imports import ActiveImportRecords, ImportRecord
from .reconciliation import ReconciliationRun
from .reporting import Export, export_path
from .workspace import Company, CompanyJoinRequest, Invitation, Membership, company_registration_key

# Historical migrations import the upload path callables from register.models.
__all__ = [
    "ActiveImportRecords",
    "Company",
    "CompanyCreationCode",
    "CompanyCreationRequest",
    "CompanyJoinRequest",
    "Document",
    "Export",
    "ImportRecord",
    "Invitation",
    "Membership",
    "PlatformAccess",
    "PlatformAuditEvent",
    "PlatformNotificationRead",
    "ReconciliationRun",
    "RemovedCompanyFile",
    "Review",
    "UploadBatch",
    "UploadBatchItem",
    "company_registration_key",
    "export_path",
    "original_path",
]
