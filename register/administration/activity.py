from django.core.paginator import Paginator
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Lower, NullIf
from django.shortcuts import render
from django.utils.translation import gettext

from ..models import PlatformAuditEvent
from ..search import folded_search_text, search_contains
from ..table_sort import sort_table


def render_activity(request, events, url, *, actions=PlatformAuditEvent.Action.choices,
                    company=None, workspace=None, back_url=None):
    query = request.GET.get("q", "").strip()[:150]
    user = request.GET.get("user", "").strip()[:150]
    action = request.GET.get("action", "")
    if query:
        events = events.filter(search_contains(query, "actor_name", "target_name", "reason", "before", "after"))
    if user:
        named = search_contains(user, "actor_name")
        if folded_search_text(user) in folded_search_text(gettext("Server operator")):
            named |= Q(actor_name="")
        events = events.filter(named)
    if action in dict(actions):
        events = events.filter(action=action)
    events, sort = sort_table(
        events, request.GET.get("sort", ""),
        {"date": "created_at", "user": Lower(Coalesce(NullIf("actor_name", Value("")), Value(gettext("Server operator")))),
         "target": Lower("target_name"), "action": "action", "reason": Lower("reason")},
        default="-date", aliases={"oldest": "date"},
    )
    return render(request, "register/administration/audit.html", {
        "system_panel": workspace is None, "company": workspace,
        "page": Paginator(events, 6).get_page(request.GET.get("page")),
        "target_company": company, "audit_url": url, "back_url": back_url,
        "query": query, "audit_user": user, "action": action, "actions": actions, "sort": sort,
    })
