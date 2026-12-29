from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.utils.translation import gettext

from ..administration.services import locked_users
from ..models.reconciliation import ReconciliationFollowUp, ReconciliationFollowUpEvent, ReconciliationRun
from ..models.workspace import Company, Membership
from .forms import available_assignees


@transaction.atomic
def save_follow_up(run, position, actor, form):
    values = form.cleaned_data
    assignee = values["assignee"]
    user_ids = [actor.pk, assignee.pk] if assignee else [actor.pk]
    try:
        users = locked_users(*user_ids)
    except get_user_model().DoesNotExist:
        form.add_error(None, gettext("The selected participant is no longer available."))
        return False
    company = Company.objects.select_for_update().filter(pk=run.company_id, archived_at__isnull=True).first()
    member = Membership.objects.filter(company=company, user=users[actor.pk], disabled_at__isnull=True).first()
    if not users[actor.pk].is_active or not member or not member.can_process:
        raise PermissionDenied
    if assignee and not available_assignees(company).filter(pk=assignee.pk).exists():
        form.add_error("assignee", gettext("Choose an active member who can process invoices in this company."))
        return False
    assignee = users[assignee.pk] if assignee else None
    locked_run = ReconciliationRun.objects.select_for_update().filter(company=company, pk=run.pk).first()
    if locked_run is None:
        raise Http404
    item = ReconciliationFollowUp.objects.filter(run=locked_run, position=position).first()
    if (item.revision if item else 0) != values["revision"]:
        form.add_error(None, gettext("This follow-up changed while you were reviewing it. Reload the page."))
        return False
    if item is None:
        item = ReconciliationFollowUp.objects.create(run=locked_run, position=position)
    ReconciliationFollowUpEvent.objects.create(
        follow_up=item, actor=users[actor.pk], actor_name=users[actor.pk].get_username(),
        before_status=item.status, after_status=values["status"],
        before_assignee=item.assignee.get_username() if item.assignee_id else "",
        after_assignee=assignee.get_username() if assignee else "", note=values["note"],
    )
    item.status = values["status"]
    item.assignee = assignee
    item.revision += 1
    item.save(update_fields=["status", "assignee", "revision"])
    return True
