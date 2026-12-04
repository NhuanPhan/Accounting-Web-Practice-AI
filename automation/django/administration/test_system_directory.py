from django.contrib.auth import get_user_model
from django.urls import reverse

from register.models import Company, Membership, PlatformAuditEvent

from ..support.base import PlatformTestCase


User = get_user_model()
Action = PlatformAuditEvent.Action


class SystemDirectoryTests(PlatformTestCase):
    def test_directory_filters_members_and_audit(self):
        for index in range(6):
            member = User.objects.create_user(username=f"team-member-{index}")
            Membership.objects.create(user=member, company=self.company)
        founder = self.open_as(self.owner)
        companies = founder.get(reverse("platform-users"), {"q": "am-m"})
        self.assertEqual(list(companies.context["page"]), [self.company])
        self.assertNotContains(companies, "team-member-1")
        members_url = reverse("platform-company", args=[self.company.pk])
        members = founder.get(members_url)
        self.assertEqual((members.context["member_count"], len(members.context["page"])), (8, 6))
        filtered = founder.get(members_url, {"q": "m-m", "sort": "username_desc"})
        self.assertEqual(filtered.context["page"][0].username, "team-member-5")
        self.update(founder, self.reviewer, "grant")
        audit = founder.get(reverse("platform-audit"), {"user": "found", "action": Action.GRANT_ADMIN})
        self.assertEqual(list(audit.context["page"].object_list)[0].actor_id, self.owner.id)
        self.assertContains(audit, 'sort=user')

    def test_owner_and_audit_sort_cycles(self):
        company = Company.objects.create(name="Sorting example")
        new_owner = User.objects.create_user(username="alpha-owner")
        Membership.objects.create(company=company, user=new_owner, role=Membership.Role.OWNER)
        Membership.objects.filter(user=self.reviewer).update(role=Membership.Role.OWNER)
        founder = self.open_as(self.owner)
        users_url = reverse("platform-users")
        result = founder.get(users_url, {"sort": "owner"})
        self.assertEqual([row.pk for row in result.context["page"]][:2], [company.pk, self.company.pk])
        self.assertContains(result, reverse("platform-user", args=[new_owner.pk]))
        self.assertContains(result, reverse("platform-user", args=[self.reviewer.pk]))
        self.assertContains(result, 'aria-sort="ascending"')
        reverse_result = founder.get(users_url, {"sort": "-owner"})
        self.assertEqual([row.pk for row in reverse_result.context["page"]][:2], [self.company.pk, company.pk])
        self.assertContains(reverse_result, f'href="{users_url}?"')
        default_result = founder.get(users_url)
        self.assertEqual(default_result.context["sort"], "")
        self.assertEqual([item.name for item in default_result.context["page"]],
                         sorted(item.name for item in default_result.context["page"]))
        self.assertNotContains(default_result, "aria-sort=")

        for actor_name in ("zulu", "alpha"):
            PlatformAuditEvent.objects.create(actor_name=actor_name, target_name="Sorting check",
                                              action=Action.LOCK)
        audit_url = reverse("platform-audit")
        params = {"q": "Sorting check"}
        for sort, names in (("user", ["alpha", "zulu"]), ("-user", ["zulu", "alpha"]),
                            ("date", ["zulu", "alpha"]), ("-date", ["alpha", "zulu"])):
            with self.subTest(sort=sort):
                result = founder.get(audit_url, {**params, "sort": sort})
                self.assertEqual([event.actor_name for event in result.context["page"]], names)
        page = founder.get(audit_url, {**params, "sort": "user", "page": 2})
        self.assertContains(page, f'href="{audit_url}?q=Sorting+check&amp;sort=-user"')
        descending = founder.get(audit_url, {**params, "sort": "-user", "page": 2})
        self.assertContains(descending, f'href="{audit_url}?q=Sorting+check"')
        for sort in ("", "not-a-column"):
            restored = founder.get(audit_url, {**params, "sort": sort})
            self.assertEqual(restored.context["sort"], "")
            self.assertEqual([event.actor_name for event in restored.context["page"]], ["alpha", "zulu"])
            self.assertNotContains(restored, "aria-sort=")
