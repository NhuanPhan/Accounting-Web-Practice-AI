from django import template

from ..administration.access import SYSTEM_MANAGERS, platform_role
from ..administration.notifications import notification_snapshot

register = template.Library()


@register.simple_tag
def management_notifications(request, company):
    user = request.user
    membership = getattr(request, "workspace_member", None)
    can_manage_company = company and membership and membership.company_id == company.pk and membership.can_manage_people
    workspace = notification_snapshot(user, include_items=True, company=company) if can_manage_company else None
    system = (notification_snapshot(user, include_items=workspace is None)
              if platform_role(user) in SYSTEM_MANAGERS else None)
    return {"company": workspace, "system": system, "bell": workspace or system}
