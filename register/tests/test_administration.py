from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse

from ..administration.access import platform_role
from ..models import Membership, PlatformAccess, PlatformAuditEvent
from .base import RegisterTestCase
from .fixtures import SAMPLE

User = get_user_model()
Role = PlatformAccess.Role
Action = PlatformAuditEvent.Action


class PlatformAdministrationTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.user.membership.role = Membership.Role.OWNER
        cls.user.membership.save(update_fields=["role"])
        cls.owner = User.objects.create_user(username="system-founder", password="example-test-password")
        call_command("platform_owner", cls.owner.username, stdout=StringIO())

    def open_as(self, user):
        client = Client()
        client.force_login(user)
        return client

    def update(self, client, user, action, **fields):
        return client.post(reverse("platform-user-update", args=[user.pk]), {"action": action, **fields})

    def test_owner_cli_lookup_and_login(self):
        output = StringIO()
        call_command("platform_owner", stdout=output)
        self.assertEqual(output.getvalue().strip(), self.owner.username)
        call_command("platform_owner", self.owner.username, stdout=StringIO())
        self.assertEqual(PlatformAuditEvent.objects.filter(action=Action.BOOTSTRAP).count(), 1)
        with self.assertRaises(CommandError):
            call_command("platform_owner", self.user.username, stdout=StringIO())
        self.assertEqual(PlatformAccess.objects.filter(role=Role.OWNER).count(), 1)

        client = Client()
        response = client.post(reverse("login"), {"username": self.owner.username, "password": "example-test-password"})
        self.assertRedirects(response, reverse("platform-users"))
        self.assertEqual(client.get(reverse("register")).status_code, 403)

    def test_standard_and_new_accounts_cannot_open_system_administration(self):
        url = reverse("platform-users")
        self.assertRedirects(Client().get(url), reverse("login") + "?next=" + url)
        self.assertContains(self.client.get(url), "Only the system owner and system admins can open user administration.",
                            status_code=403)
        vietnamese = self.client.get(url, headers={"Accept-Language": "vi"})
        self.assertContains(vietnamese, "Quyền truy cập bị từ chối", status_code=403)
        self.assertEqual(self.client.get(reverse("platform-audit")).status_code, 403)
        self.assertEqual(self.update(self.client, self.reviewer, "grant").status_code, 403)
        stock_admin = User.objects.create_superuser(username="technical-operator", password="example-test-password")
        self.assertEqual(self.open_as(stock_admin).get(url).status_code, 403)

        client = Client()
        response = client.post(reverse("sign-up"), {
            "username": "another-company-owner", "password1": "long-example-password-2026",
            "password2": "long-example-password-2026", "workspace": "Independent company",
        })
        self.assertRedirects(response, reverse("register"))
        registered = User.objects.get(username="another-company-owner")
        self.assertEqual(registered.membership.role, Membership.Role.OWNER)
        self.assertEqual(platform_role(registered), Role.USER)
        self.assertEqual(client.get(url).status_code, 403)

    def test_only_founder_changes_admin_role_and_invoice_isolation_stays_in_force(self):
        _, batch = self.upload_batch(("restricted.xml", SAMPLE))
        document = batch.items.get().document
        founder = self.open_as(self.owner)
        url = reverse("platform-users")
        self.assertContains(founder.get(url), self.user.username)
        filtered = founder.get(url, {"company": self.outsider.membership.company_id, "role": Role.USER})
        self.assertEqual(list(filtered.context["page"].object_list), [self.outsider])
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(self.update(csrf_client, self.outsider, "grant").status_code, 403)
        self.assertEqual(self.update(founder, self.outsider, "grant").status_code, 302)
        self.assertContains(self.update(founder, self.owner, "revoke"), "The system owner&#x27;s role is protected.",
                            status_code=403)

        admin = self.open_as(self.outsider)
        self.assertContains(admin.get(url), self.user.username)
        for target in (self.owner, self.outsider):
            self.assertEqual(self.update(admin, target, "lock", reason="Forbidden action").status_code, 403)
        self.assertContains(self.update(admin, self.reviewer, "grant"), "Only the system owner can perform this action.",
                            status_code=403)
        self.assertEqual(self.update(admin, self.outsider, "revoke").status_code, 403)
        self.assertEqual(admin.get(reverse("original", args=[document.pk])).status_code, 404)
        self.assertEqual(founder.get(reverse("original", args=[document.pk])).status_code, 403)

        self.assertEqual(self.update(founder, self.outsider, "revoke").status_code, 302)
        self.assertEqual(admin.get(url).status_code, 403)
        changes = PlatformAuditEvent.objects.filter(target=self.outsider)
        self.assertEqual(list(changes.values_list("action", "actor_id", "before", "after")), [
            (Action.REVOKE_ADMIN, self.owner.pk, Role.ADMIN, Role.USER),
            (Action.GRANT_ADMIN, self.owner.pk, Role.USER, Role.ADMIN),
        ])

    def test_lock_keeps_old_session_revoked_after_unlock(self):
        founder = self.open_as(self.owner)
        self.update(founder, self.outsider, "grant")
        admin = self.open_as(self.outsider)
        old_session = self.open_as(self.reviewer)
        self.assertEqual(old_session.get(reverse("profile")).status_code, 200)
        missing_reason = admin.post(reverse("platform-user-update", args=[self.reviewer.pk]), {
            "action": "lock", "reason": "   ",
        }, follow=True)
        self.assertContains(missing_reason, "Enter a reason for changing the account status.")
        self.reviewer.refresh_from_db()
        self.assertTrue(self.reviewer.is_active)
        self.assertFalse(PlatformAuditEvent.objects.filter(target=self.reviewer).exists())

        self.assertEqual(self.update(admin, self.reviewer, "lock", reason="Access review").status_code, 302)
        self.reviewer.refresh_from_db()
        self.assertFalse(self.reviewer.is_active)
        login_data = {"username": self.reviewer.username, "password": "example-test-password"}
        locked = Client().post(reverse("login"), login_data)
        incorrect_password = Client().post(reverse("login"), {**login_data, "password": "incorrect"})
        self.assertFormError(locked.context["form"], None,
                             "Please enter a correct username and password. Note that both fields may be case-sensitive.")
        self.assertEqual(locked.context["form"].non_field_errors(), incorrect_password.context["form"].non_field_errors())

        denied_grant = founder.post(reverse("platform-user-update", args=[self.reviewer.pk]), {
            "action": "grant",
        }, follow=True)
        self.assertContains(denied_grant, "Unlock this account before granting admin access.")
        self.assertFalse(PlatformAuditEvent.objects.filter(target=self.reviewer, action=Action.GRANT_ADMIN).exists())
        self.assertEqual(self.update(admin, self.reviewer, "unlock", reason="Review complete").status_code, 302)
        profile = reverse("profile")
        self.assertRedirects(old_session.get(profile), reverse("login") + "?next=" + profile)
        self.assertTrue(Client().login(**login_data))
        self.assertEqual(list(PlatformAuditEvent.objects.filter(target=self.reviewer).values_list(
            "action", "actor_id", "before", "after", "reason",
        )), [
            (Action.UNLOCK, self.outsider.pk, "locked", "active", "Review complete"),
            (Action.LOCK, self.outsider.pk, "active", "locked", "Access review"),
        ])

    def test_transfer_only_to_active_company_member_before_locking_sole_owner(self):
        founder = self.open_as(self.owner)
        self.update(founder, self.outsider, "grant")
        admin = self.open_as(self.outsider)
        protected = admin.post(reverse("platform-user-update", args=[self.user.pk]), {
            "action": "lock", "reason": "Account departure",
        }, follow=True)
        self.assertContains(protected, "Transfer company ownership before locking its last active owner.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertEqual(self.update(admin, self.user, "transfer", successor=self.reviewer.pk).status_code, 403)
        invalid_successor = founder.post(reverse("platform-user-update", args=[self.user.pk]), {
            "action": "transfer", "successor": self.outsider.pk,
        }, follow=True)
        self.assertContains(invalid_successor, "Choose an active member of the same company.")
        self.assertEqual(self.user.membership.role, Membership.Role.OWNER)

        self.update(founder, self.user, "transfer", successor=self.reviewer.pk)
        self.user.membership.refresh_from_db()
        self.reviewer.membership.refresh_from_db()
        self.assertEqual(self.user.membership.role, Membership.Role.PROCESSOR)
        self.assertEqual(self.reviewer.membership.role, Membership.Role.OWNER)
        self.update(admin, self.user, "lock", reason="Account departure")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        transfer = PlatformAuditEvent.objects.get(action=Action.TRANSFER)
        self.assertEqual((transfer.actor, transfer.before, transfer.after),
                         (self.owner, self.user.username, self.reviewer.username))
