from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils.translation import gettext, gettext_noop

from ..administration.services import locked_users
from ..models import Company, Document, Membership, Review
from .ingestion import EXPORTABLE_STATUSES, matching_documents
from .invoice import (
    REQUIRED_HEADER, batch_validation, invoice_warnings, normalized_invoice, xml_financial_warnings, xml_vat_warnings,
)


State = Document.ApprovalState
Action = Review.Action
Mode = Company.ApprovalMode
REVIEWABLE_STATUSES = (Document.Status.REVIEW, *EXPORTABLE_STATUSES)
APPROVAL_ACTIONS = {
    "confirm": (State.CONFIRMED, Action.CONFIRMED, gettext_noop("Confirm and lock")),
    "submit": (State.PENDING, Action.SUBMITTED, gettext_noop("Submit for approval")),
    "approve_final": (State.APPROVED, Action.APPROVED, gettext_noop("Approve and lock")),
    "return": (State.DRAFT, Action.RETURNED, gettext_noop("Return for review")),
    "withdraw": (State.DRAFT, Action.WITHDRAWN, gettext_noop("Withdraw submission")),
    "exclude": (State.EXCLUDED, Action.EXCLUDED, gettext_noop("Exclude from accounting")),
    "reopen": (State.DRAFT, Action.REOPENED, gettext_noop("Start a new revision")),
}


def locked_review_record(document, actor):
    actor = locked_users(actor.pk)[actor.pk]
    company = Company.objects.select_for_update().get(pk=document.company_id)
    member = Membership.objects.filter(user=actor, company=company, disabled_at__isnull=True).first()
    if not actor.is_active or not member or company.archived_at or not member.can_process:
        raise PermissionDenied
    return Document.objects.select_for_update().filter(pk=document.pk, company=company).first(), company, member


def review_warnings(document, invoice, *, batch_mode=False):
    checks = batch_validation(invoice) if batch_mode else invoice_warnings(invoice)
    return list(dict.fromkeys([*checks, *xml_vat_warnings(document.extracted)]))


def validate_for_approval(document, invoice, note, *, batch_mode, form):
    # The same checks protect the read-only confirmation form and legacy combined posts.
    complete = all(invoice["header"].get(key, "").strip() for key in REQUIRED_HEADER)
    try:
        normalized_invoice(invoice)
    except (KeyError, ValueError):
        complete = False
    if not complete or set(batch_validation(invoice)).difference(invoice_warnings(invoice)) or xml_financial_warnings(invoice):
        form.add_error(None, gettext("Correct missing or invalid invoice fields before continuing."))
        return False
    matches = matching_documents(document)
    if matches.filter(status__in=EXPORTABLE_STATUSES).exists():
        form.add_error(None, gettext("An invoice with this seller tax code, symbol, and number is already approved or ready to export."))
        return False
    if not note:
        if matches.exists():
            form.add_error("note", gettext("Explain why this invoice should be used for the duplicate key."))
            return False
        if review_warnings(document, invoice, batch_mode=batch_mode):
            form.add_error("note", gettext("Describe your correction or how you resolved the exception."))
            return False
    return True


def pending_submission(document):
    if document.approval_state == State.PENDING:
        return document.reviews.filter(action=Action.SUBMITTED, revision=document.revision).first()
    return None


def available_approval_actions(document, company, member, submission):
    if document.status not in REVIEWABLE_STATUSES or not member.can_process:
        return ()
    if document.approval_state == State.DRAFT:
        action = "confirm" if company.approval_mode == Mode.SOLO else "submit"
        return (action, "exclude")
    if document.approval_state != State.PENDING:
        return ("reopen",)
    if not submission:
        return ()
    if submission.actor_id == member.user_id:
        return ("withdraw",)
    if member.role != member.Role.OWNER:
        return ()
    prepared = document.reviews.filter(
        revision=document.revision, action__in=(Action.SAVED, Action.COSTING),
        actor_id=member.user_id,
    ).exists()
    return ("return",) if prepared else ("approve_final", "return", "exclude")


@transaction.atomic
def change_approval(document, actor, action, form, *, batch_mode=False):
    locked, company, member = locked_review_record(document, actor)
    revision, note = form.cleaned_data["revision"], form.cleaned_data["note"]
    if locked is None or locked.revision != revision:
        form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
        return False
    submission = pending_submission(locked)
    if form.cleaned_data["submission"] != (submission.pk if submission else None):
        form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
        return False
    if action not in available_approval_actions(locked, company, member, submission):
        form.add_error(None, gettext("This approval action is unavailable for this invoice."))
        return False
    if action in {"return", "exclude", "reopen"} and not note:
        form.add_error("note", gettext("Enter a reason for this decision."))
        return False
    invoice = locked.current
    if action in {"confirm", "submit", "approve_final"}:
        check_note = note or (submission.note if submission else "")
        if not validate_for_approval(locked, invoice, check_note, batch_mode=batch_mode, form=form):
            return False
    next_state, review_action, _ = APPROVAL_ACTIONS[action]
    mode = submission.approval_mode if submission else company.approval_mode
    status = locked.status
    if next_state in Document.CONFIRMED_STATES:
        status = Document.Status.APPROVED
    if action == "reopen":
        revision += 1
        status = Document.Status.REVIEW
    if action == "exclude":
        status = Document.Status.REVIEW
    updated = Document.objects.filter(pk=locked.pk, revision=locked.revision, approval_state=locked.approval_state).update(
        revision=revision, approval_state=next_state, status=status,
    )
    if not updated:
        form.add_error(None, gettext("This invoice changed while you were reviewing it. Reload the page."))
        return False
    Review.objects.create(document=locked, actor=actor, note=note, snapshot={**invoice, "direction": locked.direction},
                          action=review_action, revision=revision, approval_mode=mode,
                          approved=next_state in Document.CONFIRMED_STATES)
    return True
