from django.urls import reverse
from django.utils import timezone

from register.administration.company_removal import company_inventory, remove_company, sign_confirmation
from register.administration.services import AccountChangeError, change_status
from register.models import Company, CompanyJoinRequest, Membership

from ..support.base import PlatformTestCase


class WorkspaceAdministrationTests(PlatformTestCase):
    def test_platform_cannot_lock_the_last_owner_of_either_company(self):
        another = Company.objects.create(name="Another workspace")
        Membership.objects.create(user=self.user, company=another, role=Membership.Role.OWNER)
        Membership.objects.filter(company=self.company, user=self.reviewer).update(role=Membership.Role.OWNER)
        with self.assertRaisesMessage(AccountChangeError, "last active owner"):
            change_status(self.owner.pk, self.user.pk, False, "Access review")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_archived_company_removal_keeps_other_memberships_and_global_login(self):
        another = Company.objects.create(name="Kept workspace")
        other = Membership.objects.create(user=self.reviewer, company=another)
        self.company.archived_at = timezone.now()
        self.company.save(update_fields=["archived_at"])
        token = sign_confirmation(self.owner, self.company, company_inventory(self.company), backup_confirmed=True)
        remove_company(self.owner.pk, self.company.pk, token, confirmed=True)

        self.reviewer.refresh_from_db()
        self.assertTrue(self.reviewer.is_active)
        self.assertTrue(Membership.objects.filter(pk=other.pk, disabled_at__isnull=True).exists())
        self.assertEqual(self.open_as(self.reviewer).get(reverse("register")).status_code, 200)

    def test_pending_system_directory_shows_a_request_from_existing_account(self):
        another = Company.objects.create(name="Requested workspace")
        application = CompanyJoinRequest.objects.create(user=self.reviewer, company=another)
        platform = self.open_as(self.owner)
        page = platform.get(reverse("platform-users"), {"company": "unassigned", "status": "pending"})
        self.assertContains(page, self.reviewer.username)
        self.assertContains(page, another.name)
        self.assertContains(page, f"?application={application.pk}#join-request")
