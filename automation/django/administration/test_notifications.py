from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from register.models import CompanyCreationRequest, CompanyJoinRequest, Membership, PlatformAccess

from ..support.base import CompanyTestCase


User = get_user_model()
Role = Membership.Role


class NotificationTests(CompanyTestCase):
    def test_pending_badge_is_company_scoped(self):
        applicant = User.objects.create_user(username="pending-company-alert")
        join_request = CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        url = reverse("company-alerts")
        self.assertEqual(self.client.get(url).json(), {"pending_join_count": 1})
        self.assertContains(self.client.get(reverse("register")),
                            'data-notification-scope="company" data-notification-count="total" aria-hidden="true">1</span>')
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertEqual(admin.get(url).json(), {"pending_join_count": 1})
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        self.assertEqual(ordinary.get(url).status_code, 403)
        self.assertNotContains(ordinary.get(reverse("register")), "data-notifications-url")
        outsider = Client()
        Membership.objects.filter(user=self.outsider).update(role=Role.OWNER)
        outsider.force_login(self.outsider)
        self.assertEqual(outsider.get(url, {"company": self.company.pk}).json(), {"pending_join_count": 0})
        self.client.post(reverse("review-join-request", args=[join_request.pk]), {"action": "approve"})
        self.assertEqual(admin.get(url).json(), {"pending_join_count": 0})

    def test_system_reads_are_per_manager(self):
        applicant = User.objects.create_user(username="notification-applicant")
        join = CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        self.request_company_code(Client(), company="Harbor Transport")
        creation = CompanyCreationRequest.objects.get()
        admin_user = User.objects.create_user(username="notification-admin")
        PlatformAccess.objects.create(user=admin_user, role=PlatformAccess.Role.ADMIN)
        admin = Client()
        admin.force_login(admin_user)
        founder = Client()
        founder.force_login(self.system_owner)
        endpoint = reverse("platform-notifications")
        read_code = reverse("platform-notification-read", args=["company-code", creation.pk])
        mark_all = reverse("platform-notifications-read-all")
        self.assertEqual(self.client.get(endpoint).status_code, 403)
        self.assertEqual(self.client.post(read_code).status_code, 403)
        self.assertEqual(self.client.post(mark_all).status_code, 403)

        expected = {"codes": 1, "joins": 1, "total": 2}
        before = founder.get(endpoint, {"panel": 1}).json()
        self.assertEqual(before["counts"], expected)
        self.assertIn(creation.company_name, before["panel"])
        self.assertIn(applicant.username, before["panel"])
        self.assertEqual(founder.get(read_code).status_code, 405)
        self.assertEqual(founder.get(endpoint).json()["counts"], expected)
        target = reverse("platform-company-code-request", args=[creation.pk])
        self.assertRedirects(founder.post(read_code), target)
        self.assertRedirects(founder.post(read_code), target)
        self.assertEqual(founder.get(endpoint).json()["counts"], {"codes": 0, "joins": 1, "total": 1})
        self.assertEqual(admin.get(endpoint).json()["counts"], expected)

        result = founder.post(mark_all, headers={"Accept": "application/json"}).json()
        self.assertEqual(result["counts"], {"codes": 0, "joins": 0, "total": 0})
        self.assertEqual((result["pending_joins"], result["pending_codes"]), (1, 1))
        self.assertIn("No unread notifications.", result["panel"])
        self.assertEqual(admin.get(endpoint).json()["counts"], expected)
        join.refresh_from_db()
        self.assertEqual(join.status, CompanyJoinRequest.Status.PENDING)
        self.assertContains(founder.get(reverse("platform-company-codes")), creation.company_name)

        founder.logout()
        founder.force_login(self.system_owner)
        self.assertEqual(founder.get(endpoint).json()["counts"]["total"], 0)
        self.request_company_code(Client(), company="New Rail Services", username="rail-owner")
        self.assertEqual(founder.get(endpoint).json()["counts"], {"codes": 1, "joins": 0, "total": 1})

    def test_preview_preserves_unread_total(self):
        for index in range(9):
            applicant = User.objects.create_user(username=f"queue-applicant-{index}")
            CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        response = self.client.get(reverse("company-notifications"), {"panel": 1}).json()
        self.assertEqual(response["counts"], {"codes": 0, "joins": 9, "total": 9})
        self.assertIn("Showing 6 of 9 unread notifications.", response["panel"])
        self.assertIn("queue-applicant-8", response["panel"])
        self.assertNotIn("queue-applicant-0", response["panel"])

    def test_company_reads_preserve_pending_requests(self):
        own = CompanyJoinRequest.objects.create(user=User.objects.create_user(username="local-applicant"),
                                                company=self.company)
        foreign = CompanyJoinRequest.objects.create(user=User.objects.create_user(username="external-applicant"),
                                                    company=self.outsider.memberships.get().company)
        self.request_company_code(Client())
        admin = Client()
        admin.force_login(self.company_admin)
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        endpoint = reverse("company-notifications")
        mark_all = reverse("company-notifications-read-all")
        read = reverse("company-notification-read", args=[own.pk])
        self.assertEqual(ordinary.get(endpoint).status_code, 403)
        self.assertEqual(ordinary.post(read).status_code, 403)
        self.assertEqual(ordinary.post(mark_all).status_code, 403)
        self.assertEqual(admin.get(reverse("platform-notifications")).status_code, 403)
        initial = admin.get(endpoint, {"panel": 1, "company": foreign.company_id}).json()
        self.assertEqual(initial["counts"], {"codes": 0, "joins": 1, "total": 1})
        self.assertNotIn("system_counts", initial)
        self.assertIn(own.user.username, initial["panel"])
        self.assertNotIn(foreign.user.username, initial["panel"])
        self.assertNotIn("New business", initial["panel"])
        self.assertEqual(admin.post(reverse("company-notification-read", args=[foreign.pk])).status_code, 404)
        self.assertEqual(admin.get(reverse("company-join-requests"), {"request": foreign.pk}).status_code, 404)

        opened = admin.post(read, follow=True)
        self.assertRedirects(opened, reverse("company-join-requests", query={"request": own.pk}))
        self.assertContains(opened, own.user.username)
        self.assertNotContains(opened, "Approve request")
        after_read = admin.get(endpoint).json()
        self.assertEqual(after_read["counts"]["total"], 0)
        self.assertEqual(after_read["pending_joins"], 1)
        self.assertContains(admin.get(reverse("people")), 'data-pending-request-count="pending_joins"> · 1</span>')
        self.assertEqual(self.client.get(endpoint).json()["counts"]["total"], 1)
        self.assertEqual(self.client.post(mark_all, headers={"Accept": "application/json"}).json()["counts"]["total"], 0)
        self.assertContains(admin.get(reverse("company-join-requests")), own.user.username)

        Membership.objects.filter(user=self.outsider).update(role=Role.OWNER)
        outsider = Client()
        outsider.force_login(self.outsider)
        self.assertEqual(outsider.get(endpoint).json()["counts"]["total"], 1)
        own.refresh_from_db()
        self.assertEqual(own.status, CompanyJoinRequest.Status.PENDING)
