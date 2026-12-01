from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ..administration.access import platform_role
from ..models import Document, Export, Invitation, Membership, PlatformAccess, PlatformAuditEvent
from ..workspace.views import hash_code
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

    def test_archive_and_restore_protect_workspace_routes_and_preserve_files(self):
        _, batch = self.upload_batch(("retained.xml", SAMPLE))
        document = batch.items.get().document
        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        expected_workbook = b"".join(exported.streaming_content)
        export = Export.objects.get(batch=batch)
        invitation_code = "example-archive-invitation"
        invitation = Invitation.objects.create(
            company=self.company, role=Membership.Role.VIEWER, code_hash=hash_code(invitation_code),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        founder = self.open_as(self.owner)
        review_client = self.open_as(self.reviewer)
        system_admin = User.objects.create_user(username="workspace-system-admin")
        Membership.objects.create(user=system_admin, company=self.company, role=Membership.Role.PROCESSOR)
        self.update(founder, system_admin, "grant")
        admin_client = self.open_as(system_admin)
        detail = reverse("platform-company", args=[self.company.pk])
        update = reverse("platform-company-update", args=[self.company.pk])
        self.assertContains(founder.get(detail), self.reviewer.username)
        archived = founder.post(update, {"action": "archive", "reason": "Contract ended", "confirm": "on"}, follow=True)
        self.assertContains(archived, "Company archived.")
        self.company.refresh_from_db()
        self.assertIsNotNone(self.company.archived_at)
        self.assertTrue(Document.objects.filter(pk=document.pk, company=self.company).exists())

        urls = [
            reverse("register"), reverse("history"), reverse("profile"), reverse("people"),
            reverse("batch", args=[batch.pk]), reverse("original", args=[document.pk]),
            reverse("download-export", args=[export.pk]),
        ]
        for url in urls:
            self.assertRedirects(self.client.get(url), reverse("login") + "?next=" + url)
        login_data = {"username": self.user.username, "password": "example-test-password"}
        login = Client().post(reverse("login"), login_data)
        self.assertContains(login, "This company workspace is archived.")
        locked_users = founder.get(reverse("platform-users"), {"status": "locked", "company": self.company.pk})
        self.assertCountEqual(locked_users.context["page"].object_list, [self.user, self.reviewer])
        self.assertContains(locked_users, "Locked by company archive")
        self.assertContains(founder.get(detail), "Restore company")
        self.assertRedirects(self.client.post(reverse("import-batch")), reverse("login") + "?next=" + reverse("import-batch"))
        self.assertEqual(self.open_as(self.outsider).get(reverse("register")).status_code, 200)
        self.assertContains(admin_client.get(reverse("register")), "This company workspace is archived.", status_code=403)
        self.assertEqual(admin_client.get(reverse("platform-users")).status_code, 200)
        signup = Client().post(reverse("sign-up"), {
            "username": "blocked-invite-user", "password1": "example-ignored-password-2026",
            "password2": "example-ignored-password-2026", "invite": invitation_code,
        })
        self.assertContains(signup, "This invitation is unavailable or has expired.")
        invitation.refresh_from_db()
        self.assertIsNone(invitation.used_at)

        restored = founder.post(update, {"action": "restore", "reason": "Contract renewed"}, follow=True)
        self.assertContains(restored, "Company restored.")
        self.assertRedirects(review_client.get(reverse("register")), reverse("login") + "?next=/")
        self.assertRedirects(self.client.post(reverse("login"), login_data), reverse("register"))
        original = self.client.get(reverse("original", args=[document.pk]))
        self.assertEqual(b"".join(original.streaming_content), SAMPLE)
        downloaded = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(downloaded.streaming_content), expected_workbook)
        self.assertEqual(list(PlatformAuditEvent.objects.filter(company=self.company).values_list(
            "action", "actor_id", "target_name", "reason",
        )), [
            (Action.RESTORE_COMPANY, self.owner.pk, self.company.name, "Contract renewed"),
            (Action.ARCHIVE_COMPANY, self.owner.pk, self.company.name, "Contract ended"),
        ])

    def test_archive_requires_owner_confirmation_and_restore_requires_active_company_owner(self):
        founder = self.open_as(self.owner)
        self.update(founder, self.outsider, "grant")
        admin = self.open_as(self.outsider)
        detail = reverse("platform-company", args=[self.company.pk])
        update = reverse("platform-company-update", args=[self.company.pk])
        self.assertNotContains(admin.get(detail), "Archive company")
        payload = {"action": "archive", "reason": "Contract ended", "confirm": "on"}
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(update, payload).status_code, 403)
        self.assertContains(admin.post(update, payload), "Only the system owner can perform this action.", status_code=403)
        self.assertEqual(self.client.post(update, payload).status_code, 403)
        unconfirmed = founder.post(update, {**payload, "confirm": ""}, follow=True)
        self.assertContains(unconfirmed, "Confirm that all members will lose access to this workspace.")
        missing_reason = founder.post(update, {**payload, "reason": "   "}, follow=True)
        self.assertContains(missing_reason, "This field is required.")
        self.company.refresh_from_db()
        self.assertIsNone(self.company.archived_at)
        self.assertFalse(PlatformAuditEvent.objects.filter(company=self.company).exists())

        founder.post(update, payload)
        founder.post(update, payload)
        self.assertEqual(PlatformAuditEvent.objects.filter(company=self.company, action=Action.ARCHIVE_COMPANY).count(), 1)
        self.assertContains(founder.get(reverse("platform-user", args=[self.user.pk])), "Lock account")
        self.update(founder, self.user, "lock", reason="Company closed")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        denied = founder.post(update, {"action": "restore", "reason": "Contract returned"}, follow=True)
        self.assertContains(denied, "Unlock or appoint a company owner before restoring this workspace.")
        self.company.refresh_from_db()
        self.assertIsNotNone(self.company.archived_at)
        self.assertFalse(PlatformAuditEvent.objects.filter(company=self.company, action=Action.RESTORE_COMPANY).exists())

    def test_founder_cannot_archive_own_workspace_and_can_restore_it_if_already_archived(self):
        Membership.objects.create(user=self.owner, company=self.company, role=Membership.Role.VIEWER)
        founder = self.open_as(self.owner)
        detail = reverse("platform-company", args=[self.company.pk])
        update = reverse("platform-company-update", args=[self.company.pk])
        notice = "You cannot archive a company you belong to."
        page = founder.get(detail)
        self.assertContains(page, notice)
        self.assertNotContains(page, 'value="archive"')
        response = founder.post(update, {"action": "archive", "reason": "Self-archive", "confirm": "on"})
        self.assertContains(response, notice, status_code=403)
        self.company.refresh_from_db()
        self.assertIsNone(self.company.archived_at)
        self.assertFalse(PlatformAuditEvent.objects.filter(company=self.company).exists())
        self.assertEqual(founder.get(reverse("register")).status_code, 200)

        self.company.archived_at = timezone.now()
        self.company.save(update_fields=["archived_at"])
        self.assertContains(founder.get(detail), "Restore company")
        restored = founder.post(update, {"action": "restore", "reason": "Recover access"}, follow=True)
        self.assertContains(restored, "Company restored.")
        self.assertEqual(founder.get(reverse("register")).status_code, 200)
