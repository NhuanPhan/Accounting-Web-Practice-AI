from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext

from ..models import Membership


def company_for(request, write=False, owner=False, people=False):
    membership = Membership.objects.select_related("company").filter(user=request.user).first()
    if membership is None:
        raise PermissionDenied(gettext("Ask your administrator to add you to a company workspace."))
    if membership.company.archived_at:
        raise PermissionDenied(gettext("This company workspace is archived. Contact your system administrator."))
    if ((owner and not membership.can_manage) or (write and not membership.can_process)
            or (people and not membership.can_manage_people)):
        raise PermissionDenied(gettext("Your workspace role does not allow this action."))
    return membership.company
