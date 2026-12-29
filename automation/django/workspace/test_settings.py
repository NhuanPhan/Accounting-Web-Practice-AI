from io import BytesIO

from django.test import Client
from django.urls import reverse
from openpyxl import load_workbook

from register.models import Membership, PlatformAccess

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class SettingsTests(RegisterTestCase):
    def test_theme_requires_valid_post_and_persists(self):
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

    def test_utilities_enforce_access_and_language(self):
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

        membership = self.user.memberships.get()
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

    def test_password_form_is_on_its_own_page(self):
        password_url = reverse("change-password")
        self.assertRedirects(Client().get(password_url), reverse("login") + "?next=" + password_url)
        settings = self.client.get(reverse("profile"))
        self.assertContains(settings, f'href="{password_url}"')
        self.assertNotContains(settings, 'type="password"')
        self.assertContains(self.client.get(password_url), "Current password")

    def test_password_change_rejects_incorrect_password(self):
        data = {"old_password": "incorrect", "new_password1": "new-test-password-2026",
                "new_password2": "new-test-password-2026"}
        invalid = self.client.post(reverse("change-password"), data)
        self.assertIn("old_password", invalid.context["password"].errors)
        self.assertTemplateUsed(invalid, "register/workspace/change_password.html")
        self.assertContains(invalid, "Your old password was entered incorrectly. Please enter it again.")
        legacy_invalid = self.client.post(reverse("profile"), {"action": "password", **data})
        self.assertTemplateUsed(legacy_invalid, "register/workspace/change_password.html")
        self.assertContains(legacy_invalid, "Your old password was entered incorrectly. Please enter it again.")

    def test_password_change_preserves_session(self):
        old_password = "example-test-password"
        new_password = "new-test-password-2026"
        changed = self.client.post(reverse("change-password"), {
            "old_password": old_password, "new_password1": new_password, "new_password2": new_password,
        }, follow=True)
        self.assertRedirects(changed, reverse("profile"))
        self.assertContains(changed, "Password updated.")
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username=self.user.username, password=old_password))
        self.assertTrue(self.client.login(username=self.user.username, password=new_password))

    def test_invalid_profile_email_preserves_details(self):
        invalid_email = self.client.post(reverse("profile"), {
            "action": "details", "email": "invalid-email", "first_name": "Unsaved",
        })
        self.assertContains(invalid_email, "Enter a valid email address.")
        self.assertContains(invalid_email, 'aria-invalid="true"')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "")
        self.assertEqual(self.user.first_name, "")

    def test_mismatched_confirmation_preserves_password(self):
        mismatch = self.client.post(reverse("change-password"), {
            "old_password": "example-test-password",
            "new_password1": "another-example-password-2026", "new_password2": "different-example-password-2026",
        })
        self.assertContains(mismatch, "The two password fields didn’t match.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("example-test-password"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
