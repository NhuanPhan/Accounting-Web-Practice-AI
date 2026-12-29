from django.test import Client
from django.urls import reverse

from register.models import Membership, PlatformAccess, PlatformAuditEvent

from ..support.base import CompanyTestCase


Role = Membership.Role


class CompanyRoleTests(CompanyTestCase):
    def test_delegation_grants_only_company_admin(self):
        self.assertRedirects(self.client.post(reverse("change-role", args=[self.reviewer.memberships.get().pk]), {
            "role": Role.ADMIN,
        }), reverse("people"))
        founder = Client()
        founder.force_login(self.system_owner)
        update = reverse("platform-user-update", args=[self.reviewer.pk])
        self.assertRedirects(founder.post(update, {"action": "company_revoke"}), reverse("platform-user", args=[self.reviewer.pk]))
        self.assertRedirects(founder.post(update, {"action": "company_grant"}), reverse("platform-user", args=[self.reviewer.pk]))
        self.assertEqual(Membership.objects.get(user=self.reviewer).role, Role.ADMIN)
        self.assertFalse(PlatformAccess.objects.filter(user=self.reviewer).exists())
        outside_member = self.outsider.memberships.get()
        self.assertEqual(self.client.post(reverse("change-role", args=[outside_member.pk]), {
            "role": Role.ADMIN,
        }).status_code, 404)
        Membership.objects.create(user=self.system_owner, company=self.company, role=Role.OWNER)
        detail = reverse("platform-user", args=[self.outsider.pk])
        self.assertContains(founder.get(detail), "Grant company admin access")
        self.assertRedirects(founder.post(reverse("platform-user-update", args=[self.outsider.pk]), {
            "action": "company_grant",
        }), detail)
        self.assertEqual(Membership.objects.get(user=self.outsider).role, Role.ADMIN)
        self.assertFalse(PlatformAccess.objects.filter(user=self.outsider).exists())

    def test_company_admin_locks_only_own_members(self):
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertContains(admin.get(reverse("people")), self.reviewer.username)
        self.assertEqual(admin.get(reverse("platform-users")).status_code, 403)
        self.assertEqual(admin.get(reverse("platform-company", args=[self.outsider.memberships.get().company_id])).status_code, 403)
        self.assertEqual(admin.post(reverse("change-role", args=[self.reviewer.memberships.get().pk]),
                                    {"role": Role.ADMIN}).status_code, 403)
        status = reverse("company-member-status", args=[self.reviewer.memberships.get().pk])
        self.assertEqual(admin.post(reverse("company-member-status", args=[self.outsider.memberships.get().pk]),
                                    {"action": "lock", "reason": "Outside company"}).status_code, 404)
        self.assertEqual(admin.post(reverse("company-member-status", args=[self.user.memberships.get().pk]),
                                    {"action": "lock", "reason": "Owner protected"}).status_code, 403)
        self.assertContains(admin.post(status, {"action": "lock"}, follow=True), "enter a reason")
        member = Client()
        member.force_login(self.reviewer)
        self.assertRedirects(admin.post(status, {"action": "lock", "reason": "Access review"}), reverse("people"))
        self.reviewer.refresh_from_db()
        self.assertTrue(self.reviewer.is_active)
        self.assertIsNotNone(self.reviewer.memberships.get(company=self.company).disabled_at)
        self.assertRedirects(member.get(reverse("register")), reverse("login") + "?next=/")
        self.assertRedirects(admin.post(status, {"action": "unlock", "reason": "Access restored"}), reverse("people"))
        self.reviewer.refresh_from_db()
        self.assertTrue(self.reviewer.is_active)
        self.assertIsNone(self.reviewer.memberships.get(company=self.company).disabled_at)
        self.assertTrue(PlatformAuditEvent.objects.filter(
            company=self.company, actor=self.company_admin, action=PlatformAuditEvent.Action.LOCK,
        ).exists())
