from django.contrib.auth.decorators import login_required
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from ..administration.activity import render_activity
from ..models import PlatformAuditEvent
from .access import company_for

Action = PlatformAuditEvent.Action
COMPANY_ACTIONS = {
    Action.CREATE_COMPANY, Action.RENAME_COMPANY, Action.ISSUE_INVITATION, Action.REQUEST_JOIN,
    Action.APPROVE_JOIN, Action.DECLINE_JOIN, Action.COMPANY_ROLE, Action.LOCK, Action.UNLOCK,
    Action.TRANSFER, Action.MEMBER_LIMIT, Action.INVOICE_POLICY, Action.TAX_IDENTIFIER,
}


@login_required
@require_GET
@never_cache
def company_activity(request):
    company = company_for(request, people=True)
    events = PlatformAuditEvent.objects.filter(company=company, action__in=COMPANY_ACTIONS)
    return render_activity(
        request, events, reverse("company-activity"),
        actions=[(value, label) for value, label in Action.choices if value in COMPANY_ACTIONS],
        company=company, workspace=company, back_url=reverse("people"),
    )
