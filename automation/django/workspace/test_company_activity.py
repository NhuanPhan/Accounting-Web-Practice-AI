from django.test import Client
from django.urls import reverse

from register.models import Membership, PlatformAuditEvent

from ..support.base import CompanyTestCase


Role = Membership.Role


class CompanyActivityTests(CompanyTestCase):
    def test_activity_filters_stay_company_scoped(self):
        activity = reverse("company-activity")
        foreign = self.outsider.memberships.get().company
        old_name = self.company.name
        self.client.post(reverse("update-company-name"), {"name": "Bến Gió Transport"})
        admin = Client()
        admin.force_login(self.company_admin)
        invite = admin.post(reverse("people"), {"role": Role.VIEWER}).context["code"]
        PlatformAuditEvent.objects.create(
            company=foreign, actor_name="another-owner", target_name="other-private-event",
            action=PlatformAuditEvent.Action.RENAME_COMPANY,
        )
        PlatformAuditEvent.objects.create(
            company=self.company, actor_name="system-owner", target_name="platform-private-event",
            action=PlatformAuditEvent.Action.GRANT_ADMIN,
        )
        for manager in self.client, admin:
            page = manager.get(activity, {"company": foreign.pk})
            self.assertContains(page, f"{old_name} → Bến Gió Transport")
            self.assertContains(page, "Generated company invitation")
            self.assertNotContains(page, invite)
            self.assertNotContains(page, "other-private-event")
            self.assertNotContains(page, "platform-private-event")
            self.assertNotContains(page, reverse("platform-company", args=[self.company.pk]))
        filtered = admin.get(activity, {"user": "company-adm", "action": "issue_invite"})
        self.assertEqual([event.action for event in filtered.context["page"].object_list],
                         [PlatformAuditEvent.Action.ISSUE_INVITATION])
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        self.assertEqual(ordinary.get(activity).status_code, 403)

    def test_rename_and_limit_are_audited(self):
        rename = reverse("update-company-name")
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertEqual(admin.post(rename, {"name": "Company Admin Rename"}).status_code, 403)
        self.assertContains(self.client.post(rename, {"name": self.outsider.memberships.get().company.name.upper()}, follow=True),
                            "This company name is already in use.")
        old_name = self.company.name
        name = "Bến Gió Vận tải"
        self.assertContains(self.client.post(rename, {"name": name}, follow=True), "Company name updated.")
        self.company.refresh_from_db()
        self.assertEqual(self.company.name, name)
        self.assertEqual(self.client.get(reverse("signup-company"), {"name": name.upper()}).json(),
                         {"company": self.company.pk})
        limit = reverse("platform-company-member-limit", args=[self.company.pk])
        self.assertEqual(self.client.post(limit, {"max_members": 5}).status_code, 403)
        founder = Client()
        founder.force_login(self.system_owner)
        self.assertContains(founder.post(limit, {"max_members": 0}, follow=True), "greater than or equal to 1")
        self.assertContains(founder.post(limit, {"max_members": 5}, follow=True), "Member limit updated.")
        activity = reverse("platform-company-activity", args=[self.company.pk])
        self.assertEqual(self.client.get(activity).status_code, 403)
        self.assertContains(founder.get(activity), f"{old_name} → {name}")
        self.assertContains(founder.get(activity), "4 → 5")
        self.assertNotContains(founder.get(reverse("platform-company-activity", args=[self.outsider.memberships.get().company_id])),
                               f"{old_name} → {name}")
