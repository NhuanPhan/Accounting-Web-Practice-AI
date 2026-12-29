import logging

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Exists, F, OuterRef
from django.utils.translation import gettext

from ..models import (
    BusinessTransaction, Company, Document, Export, LedgerEntry, Membership, PlatformAccess, PlatformAuditEvent,
    ReconciliationRun, RemovedCompanyFile, Review, UploadBatch, UploadBatchItem,
)
from .access import SYSTEM_MANAGERS, require_platform_role
from .services import AccountChangeError

User = get_user_model()
logger = logging.getLogger(__name__)
SIGNING_SALT = "register.remove-archived-company"
STORAGE_FIELDS = {"original": Document._meta.get_field("original"), "export": Export._meta.get_field("file")}


def require_removable(actor, company):
    require_platform_role(actor, owner_only=True)
    if not company.archived_at or Membership.objects.filter(company=company, user=actor).exists():
        raise PermissionDenied(gettext("Only archived companies outside your own workspace can be removed."))


def company_inventory(company):
    return {
        "documents": Document.all_objects.filter(company=company).count(),
        "batches": UploadBatch.all_objects.filter(company=company).count(),
        "exports": Export.all_objects.filter(company=company).count(),
        "comparisons": ReconciliationRun.objects.filter(company=company).count(),
        "transactions": BusinessTransaction.objects.filter(company=company).count(),
        "ledger_entries": LedgerEntry.objects.filter(company=company).count(),
    }


def confirmation_state(actor, company, inventory):
    return {"actor": actor.pk, "company": company.pk, "archived": company.archived_at.isoformat(),
            "name": company.name, "inventory": inventory}


def sign_confirmation(actor, company, inventory, *, backup_confirmed):
    return signing.dumps({**confirmation_state(actor, company, inventory), "backup": backup_confirmed},
                         salt=SIGNING_SALT)


@transaction.atomic
def remove_company(actor_id, company_id, token, *, confirmed):
    actor = User.objects.select_for_update().get(pk=actor_id)
    company = Company.objects.select_for_update().get(pk=company_id)
    require_removable(actor, company)
    inventory = company_inventory(company)
    try:
        confirmation = signing.loads(token, salt=SIGNING_SALT, max_age=20 * 60)
    except signing.BadSignature as error:
        raise AccountChangeError(gettext("The removal confirmation expired. Review the company data again.")) from error
    backup_confirmed = confirmation.pop("backup", False)
    if confirmation != confirmation_state(actor, company, inventory) or (any(inventory.values()) and not backup_confirmed):
        raise AccountChangeError(gettext("The removal confirmation changed. Review the company data again."))
    if not confirmed:
        raise AccountChangeError(gettext("Confirm that you want to permanently remove this company."))

    documents = Document.all_objects.filter(company=company)
    batches = UploadBatch.all_objects.filter(company=company)
    exports = Export.all_objects.filter(company=company)
    RemovedCompanyFile.objects.bulk_create([
        RemovedCompanyFile(company_reference=company.pk, kind=kind, name=name)
        for kind, names in (
            ("original", documents.order_by().values_list("original", flat=True).distinct()),
            ("export", exports.values_list("file", flat=True)),
        )
        for name in names if name
    ])
    other_memberships = Membership.objects.filter(user_id=OuterRef("pk")).exclude(company=company)
    standard_users = User.objects.filter(membership__company=company, is_superuser=False, is_staff=False).exclude(
        platformaccess__role__in=SYSTEM_MANAGERS
    ).filter(~Exists(other_memberships))
    standard_users.update(is_active=False)
    PlatformAccess.objects.bulk_create([
        PlatformAccess(user_id=pk) for pk in standard_users.filter(platformaccess__isnull=True).values_list("pk", flat=True)
    ], ignore_conflicts=True)
    PlatformAccess.objects.filter(user__in=standard_users).update(session_version=F("session_version") + 1)

    ReconciliationRun.objects.filter(company=company).delete()
    LedgerEntry.objects.filter(company=company).delete()
    BusinessTransaction.objects.filter(company=company).delete()
    exports.delete()
    UploadBatchItem.objects.filter(batch__in=batches).delete()
    batches.delete()
    Review.objects.filter(document__in=documents).delete()
    documents.delete()
    Membership.objects.filter(company=company).delete()
    removed_name = company.name
    company.delete()
    PlatformAuditEvent.objects.create(actor=actor, actor_name=actor.username, target_name=removed_name,
                                      action=PlatformAuditEvent.Action.REMOVE_COMPANY, before="archived", after="removed")


def remove_queued_company_files(company_id=None):
    jobs = RemovedCompanyFile.objects.all()
    if company_id is not None:
        jobs = jobs.filter(company_reference=company_id)
    for job in jobs.iterator():
        try:
            STORAGE_FIELDS[job.kind].storage.delete(job.name)
        except Exception:
            logger.warning("Could not remove queued company file %s.", job.pk)
        else:
            job.delete()
    return jobs.count()
