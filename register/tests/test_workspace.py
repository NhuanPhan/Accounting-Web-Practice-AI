from datetime import timedelta
from hashlib import sha256
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from ..models import Document, Export, Invitation, Membership, PlatformAccess
from .base import RegisterTestCase
from .fixtures import SAMPLE


class WorkspaceTests(RegisterTestCase):
    def test_people_search_and_pagination_are_limited_to_the_workspace(self):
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

    def test_theme_preference_requires_a_valid_post_and_applies_across_pages(self):
        url = reverse("set-theme")
        self.assertContains(self.client.get(reverse("utilities")), 'data-theme="light"')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(Client().post(url, {"theme": "dark"}).status_code, 302)
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.user)
        self.assertEqual(guarded.post(url, {"theme": "dark"}).status_code, 403)

        applied = self.client.post(url, {"theme": "dark"}, follow=True)
        self.assertContains(applied, 'data-theme="dark"')
        self.assertEqual(self.client.cookies["smartledger_theme"].value, "dark")
        self.assertTrue(self.client.cookies["smartledger_theme"]["httponly"])
        self.assertContains(self.client.get(reverse("history")), 'data-theme="dark"')
        invalid = self.client.post(url, {"theme": "invalid"}, follow=True)
        self.assertContains(invalid, "Choose a valid color theme.")
        self.assertContains(invalid, 'data-theme="dark"')
        changed = self.client.post(url, {"theme": "light"}, follow=True)
        self.assertContains(changed, 'data-theme="light"')

    def test_utilities_respects_access_and_updates_the_browser_language(self):
        url = reverse("utilities")
        self.assertRedirects(Client().get(url), reverse("login") + "?next=" + url)
        self.assertContains(self.client.get(url), "User guide")

        changed = self.client.post(reverse("set_language"), {"language": "vi", "next": url}, follow=True)
        self.assertEqual(changed.headers["Content-Language"], "vi")
        self.assertContains(changed, "Hướng dẫn sử dụng")
        self.assertContains(self.client.get(reverse("documents")), "Tệp hóa đơn")

        response, batch = self.upload_batch(("sample.xml", SAMPLE))
        self.assertContains(response, "Sẵn sàng")
        review = self.client.get(reverse("batch-review", args=[batch.pk, batch.items.get().document_id]))
        self.assertContains(review, "Số hóa đơn")
        self.assertContains(review, 'value="2026-11-25"')
        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(exported.streaming_content)))
        self.assertEqual(workbook["Invoices"]["B1"].value, "Số hóa đơn")

        membership = self.user.membership
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        guide = self.client.get(url)
        self.assertContains(guide, "Vai trò người xem")
        self.assertNotContains(guide, reverse("invoice-template"))
        self.assertNotContains(guide, reverse("reconcile-template"))
        self.assertNotContains(guide, reverse("platform-users"))

        changed = self.client.post(reverse("set_language"), {"language": "en", "next": url}, follow=True)
        self.assertEqual(changed.headers["Content-Language"], "en")
        self.assertContains(changed, "User guide")

        access = PlatformAccess.objects.create(user=self.user, role=PlatformAccess.Role.ADMIN)
        admin_guide = self.client.get(url)
        self.assertContains(admin_guide, "System admins can lock or unlock eligible standard accounts")
        self.assertNotContains(admin_guide, "The system owner can grant or revoke")
        access.role = PlatformAccess.Role.OWNER
        access.save(update_fields=["role"])
        self.assertContains(self.client.get(url), "The system owner can grant or revoke")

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

    def test_password_change_validates_the_current_password_and_keeps_the_session(self):
        password_url = reverse("change-password")
        new_password = "new-test-password-2026"
        data = {"old_password": "incorrect",
                "new_password1": new_password, "new_password2": new_password}
        self.assertRedirects(Client().get(password_url), reverse("login") + "?next=" + password_url)
        settings = self.client.get(reverse("profile"))
        self.assertContains(settings, f'href="{password_url}"')
        self.assertNotContains(settings, 'type="password"')
        self.assertContains(self.client.get(password_url), "Current password")
        invalid = self.client.post(password_url, data)
        self.assertIn("old_password", invalid.context["password"].errors)
        self.assertTemplateUsed(invalid, "register/change_password.html")
        self.assertContains(invalid, "Your old password was entered incorrectly. Please enter it again.")
        legacy_invalid = self.client.post(reverse("profile"), {"action": "password", **data})
        self.assertTemplateUsed(legacy_invalid, "register/change_password.html")
        self.assertContains(legacy_invalid, "Your old password was entered incorrectly. Please enter it again.")
        data["old_password"] = "example-test-password"
        changed = self.client.post(password_url, data, follow=True)
        self.assertRedirects(changed, reverse("profile"))
        self.assertContains(changed, "Password updated.")
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username=self.user.username, password=data["old_password"]))
        self.assertTrue(self.client.login(username=self.user.username, password=new_password))

    def test_invalid_profile_details_and_password_confirmation_leave_account_unchanged(self):
        invalid_email = self.client.post(reverse("profile"), {
            "action": "details", "email": "invalid-email", "first_name": "Unsaved",
        })
        self.assertContains(invalid_email, "Enter a valid email address.")
        self.assertContains(invalid_email, 'aria-invalid="true"')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "")
        self.assertEqual(self.user.first_name, "")

        mismatch = self.client.post(reverse("change-password"), {
            "old_password": "example-test-password",
            "new_password1": "another-example-password-2026", "new_password2": "different-example-password-2026",
        })
        self.assertContains(mismatch, "The two password fields didn’t match.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("example-test-password"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)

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

    def test_viewer_can_download_existing_export_but_cannot_create_or_edit(self):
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
