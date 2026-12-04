from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from register.models import Company, Document, Export, Invitation, Membership, PlatformAuditEvent
from register.workspace.registration import hash_code

from ..support.base import PlatformTestCase
from ..support.fixtures import SAMPLE


User = get_user_model()
Action = PlatformAuditEvent.Action


class CompanyArchiveTests(PlatformTestCase):
    def test_archive_blocks_access_and_preserves_files(self):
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
        self.company.max_members = 3
        self.company.save(update_fields=["max_members"])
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
            (Action.GRANT_ADMIN, self.owner.pk, system_admin.username, ""),
        ])

    def test_archive_and_restore_validate_preconditions(self):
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
        Membership.objects.filter(user=self.user).update(role=Membership.Role.PROCESSOR)
        denied = founder.post(update, {"action": "restore", "reason": "Contract returned"}, follow=True)
        self.assertContains(denied, "Assign a company owner before restoring this workspace.")
        self.company.refresh_from_db()
        self.assertIsNotNone(self.company.archived_at)
        self.assertFalse(PlatformAuditEvent.objects.filter(company=self.company, action=Action.RESTORE_COMPANY).exists())

    def test_archive_disables_member_status_changes(self):
        founder = self.open_as(self.owner)
        self.update(founder, self.outsider, "grant")
        admin = self.open_as(self.outsider)
        self.update(founder, self.reviewer, "lock", reason="Individual access review")
        update_company = reverse("platform-company-update", args=[self.company.pk])
        founder.post(update_company, {"action": "archive", "reason": "Contract ended", "confirm": "on"})

        notice = "Restore this company before changing the account status."
        for client in [founder, admin]:
            for account, active, status, action in [
                (self.user, True, "Locked by company archive", "lock"),
                (self.reviewer, False, "Locked", "unlock"),
            ]:
                with self.subTest(client=client, account=account.username, action=action):
                    detail = reverse("platform-user", args=[account.pk])
                    page = client.get(detail)
                    self.assertContains(page, status)
                    self.assertContains(page, notice)
                    self.assertNotContains(page, 'id="id_status_reason"')
                    self.assertNotContains(page, 'value="lock"')
                    self.assertNotContains(page, 'value="unlock"')
                    update = reverse("platform-user-update", args=[account.pk])
                    response = client.post(update, {"action": action, "reason": "Status review"}, follow=True)
                    self.assertRedirects(response, detail)
                    self.assertContains(response, notice)
                    account.refresh_from_db()
                    self.assertEqual(account.is_active, active)
        self.assertEqual(PlatformAuditEvent.objects.filter(action__in=[Action.LOCK, Action.UNLOCK]).count(), 1)

    def test_restore_preserves_individual_owner_lock(self):
        # Older versions allowed the last company owner to be locked after the company was archived.
        Company.objects.filter(pk=self.company.pk).update(archived_at=timezone.now())
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        founder = self.open_as(self.owner)
        detail = reverse("platform-user", args=[self.user.pk])
        self.assertNotContains(founder.get(detail), 'value="unlock"')

        update_company = reverse("platform-company-update", args=[self.company.pk])
        response = founder.post(update_company, {"action": "restore", "reason": "Contract renewed"}, follow=True)
        self.assertContains(response, "Company restored.")
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertContains(founder.get(detail), 'value="unlock"')
        self.assertRedirects(self.update(founder, self.user, "unlock", reason="Access approved"), detail)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertTrue(PlatformAuditEvent.objects.filter(action=Action.UNLOCK, target=self.user).exists())

    def test_restore_requires_enough_member_slots(self):
        founder = self.open_as(self.owner)
        for username in ["archive-processor", "archive-viewer"]:
            Membership.objects.create(company=self.company, user=User.objects.create_user(username=username))
        self.update(founder, self.reviewer, "lock", reason="Individual access review")
        detail = reverse("platform-company", args=[self.company.pk])
        update = reverse("platform-company-update", args=[self.company.pk])
        limit = reverse("platform-company-member-limit", args=[self.company.pk])
        self.assertContains(founder.get(detail), "Set the limit to at least 4")
        founder.post(update, {"action": "archive", "reason": "Contract ended", "confirm": "on"})

        for maximum in [2, 3]:
            with self.subTest(limit=maximum):
                founder.post(limit, {"max_members": maximum})
                required = f"Increase the member limit from {maximum} to at least 4 before restoring this company."
                page = founder.get(detail)
                self.assertContains(page, required)
                self.assertContains(page, "After restoration, 3 accounts will have workspace access.")
                self.assertContains(page, 'disabled aria-describedby="restore-limit-notice"')
                blocked = founder.post(update, {"action": "restore", "reason": "Contract renewed"}, follow=True)
                self.assertContains(blocked, required)
                self.assertNotContains(blocked, "Company restored.")
                self.company.refresh_from_db()
                self.assertIsNotNone(self.company.archived_at)
                self.assertFalse(PlatformAuditEvent.objects.filter(company=self.company, action=Action.RESTORE_COMPANY).exists())

        founder.post(limit, {"max_members": 4})
        self.assertNotContains(founder.get(detail), 'id="restore-limit-notice"')
        restored = founder.post(update, {"action": "restore", "reason": "Contract renewed"}, follow=True)
        self.assertContains(restored, "Company restored.")
        self.assertContains(restored, "Member slots used: 4 of 4.")
        self.company.refresh_from_db()
        self.assertIsNone(self.company.archived_at)
        self.reviewer.refresh_from_db()
        self.assertFalse(self.reviewer.is_active)
        self.assertRedirects(Client().post(reverse("login"), {
            "username": self.user.username, "password": "example-test-password",
        }), reverse("register"))

    def test_system_owner_can_only_restore_own_company(self):
        Membership.objects.create(user=self.owner, company=self.company, role=Membership.Role.VIEWER)
        self.company.max_members = 3
        self.company.save(update_fields=["max_members"])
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
