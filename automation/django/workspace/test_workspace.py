from datetime import timedelta
from hashlib import sha256

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from register.models import Document, Export, Invitation, Membership

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class WorkspaceTests(RegisterTestCase):
    def test_member_search_stays_company_scoped(self):
        self.user.membership.role = Membership.Role.OWNER
        self.user.membership.save(update_fields=["role"])
        for index in range(7):
            user = get_user_model().objects.create_user(username=f"local-worker-{index}")
            Membership.objects.create(company=self.company, user=user)
        response = self.client.get(reverse("people"), {"q": "worker", "sort": "username_desc"})
        self.assertEqual(response.context["member_count"], 9)
        self.assertEqual(len(response.context["members"]), 6)
        self.assertContains(response, "local-worker-6")
        self.assertNotContains(response, self.outsider.username + "</td>")

    def test_registration_roles_and_profile(self):
        self.client.logout()
        password = "secure-test-password-2026"
        account = {"username": "new-owner", "password1": password, "password2": password, "workspace": "New company",
                   "company_code": self.company_creation_code()}
        self.assertRedirects(self.client.post(reverse("sign-up"), account), reverse("login"))
        self.assertRedirects(self.client.post(reverse("login"), {
            "username": account["username"], "password": password,
        }), reverse("register"))
        owner = get_user_model().objects.get(username="new-owner")
        self.assertEqual(owner.membership.role, Membership.Role.OWNER)
        self.assertContains(self.client.post(reverse("profile"), {
            "action": "details", "first_name": "Demo", "email": "demo@example.com",
        }, follow=True), "Profile updated.")
        invite_page = self.client.post(reverse("people"), {"role": "viewer"})
        code = invite_page.context["code"]
        self.assertTrue(code)
        self.client.logout()
        account.update({"username": "new-viewer", "invite": code, "workspace": ""})
        self.assertRedirects(self.client.post(reverse("sign-up"), account), reverse("join-status"))
        viewer = get_user_model().objects.get(username="new-viewer")
        self.assertFalse(Membership.objects.filter(user=viewer).exists())
        owner_client = Client()
        owner_client.force_login(owner)
        self.assertRedirects(owner_client.post(reverse("review-join-request", args=[viewer.join_request.pk]), {
            "action": "approve",
        }), reverse("company-join-requests"))
        member = Membership.objects.get(user=viewer)
        self.assertEqual(member.role, Membership.Role.VIEWER)
        self.assertEqual(member.company, owner.membership.company)
        self.assertNotContains(self.client.get(reverse("register")), reverse("import-batch"))
        self.assertEqual(self.client.post(reverse("import-batch")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reconcile")).status_code, 403)
        self.assertEqual(self.client.get(reverse("people")).status_code, 403)
        self.client.logout()
        account["username"] = "cannot-redeem"
        self.assertContains(self.client.post(reverse("sign-up"), account), "invitation is unavailable")
        self.client.force_login(owner)
        self.assertRedirects(self.client.post(reverse("change-role", args=[member.pk]), {"role": "processor"}),
                             reverse("people"))
        member.refresh_from_db()
        self.assertEqual(member.role, Membership.Role.PROCESSOR)

    def test_expired_invitation_does_not_create_a_user(self):
        invite = "synthetic-expired-invitation"
        expired = Invitation.objects.create(
            company=self.company, role=Membership.Role.VIEWER,
            code_hash=sha256(invite.encode()).hexdigest(), expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.client.logout()
        response = self.client.post(reverse("sign-up"), {
            "username": "expired-invite-user", "password1": "example-test-password",
            "password2": "example-test-password", "invite": invite,
        })
        self.assertContains(response, "invitation is unavailable or has expired")
        self.assertFalse(get_user_model().objects.filter(username="expired-invite-user").exists())
        expired.refresh_from_db()
        self.assertIsNone(expired.used_at)

    def test_viewer_can_only_download_existing_exports(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        original_export = b"".join(response.streaming_content)
        export = Export.objects.get(batch=batch)
        invoice = Document.objects.get()
        membership = self.reviewer.membership
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        self.client.force_login(self.reviewer)
        saved = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(saved.streaming_content), original_export)
        self.assertEqual(self.client.post(reverse("batch-export", args=[batch.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("batch-review", args=[batch.pk, invoice.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("calculation-settings")).status_code, 403)
        self.assertEqual(Export.objects.count(), 1)
