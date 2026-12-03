from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ..administration.access import platform_role
from ..models import (
    Company, Document, Export, Invitation, Membership, PlatformAccess, PlatformAuditEvent,
    ReconciliationRun, RemovedCompanyFile,
)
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
            "company_code": self.company_creation_code(),
        })
        self.assertRedirects(response, reverse("login"))
        registered = User.objects.get(username="another-company-owner")
        self.assertEqual(registered.membership.role, Membership.Role.OWNER)
        self.assertEqual(platform_role(registered), Role.USER)
        client.force_login(registered)
        self.assertEqual(client.get(url).status_code, 403)

    def test_only_founder_changes_admin_role_and_invoice_isolation_stays_in_force(self):
        _, batch = self.upload_batch(("restricted.xml", SAMPLE))
        document = batch.items.get().document
        founder = self.open_as(self.owner)
        url = reverse("platform-users")
        self.assertContains(founder.get(url), self.company.name)
        self.assertContains(founder.get(url), self.user.username)
        self.assertNotContains(founder.get(url), self.reviewer.username)
        filtered = founder.get(url, {"company": self.outsider.membership.company_id, "role": Role.USER})
        self.assertEqual(list(filtered.context["page"].object_list), [self.outsider])
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(self.update(csrf_client, self.outsider, "grant").status_code, 403)
        self.assertEqual(self.update(founder, self.outsider, "grant").status_code, 302)
        self.assertContains(self.update(founder, self.owner, "revoke"), "The system owner&#x27;s role is protected.",
                            status_code=403)

        admin = self.open_as(self.outsider)
        self.assertContains(admin.get(url), self.company.name)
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

    def test_company_directory_members_and_audit_filters(self):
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

    def test_company_owner_column_and_audit_sorting(self):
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

    def test_only_owner_can_remove_archived_empty_company(self):
        founder = self.open_as(self.owner)
        company = Company.objects.create(name="Empty workspace")
        url = reverse("platform-company-remove", args=[company.pk])
        self.assertEqual(founder.get(url).status_code, 403)
        Company.objects.filter(pk=company.pk).update(archived_at=timezone.now())
        self.assertEqual(self.client.get(url).status_code, 403)
        page = founder.get(url)
        self.assertFalse(page.context["contains_data"])
        confirmation = page.context["confirmation"]
        self.assertContains(founder.post(url, {
            "step": "remove", "confirmation": confirmation,
        }), "Confirm that you want to permanently remove this company.")
        self.assertTrue(Company.objects.filter(pk=company.pk).exists())
        self.assertRedirects(founder.post(url, {
            "step": "remove", "confirmation": confirmation, "confirm_remove": "yes",
        }), reverse("platform-users"))
        self.assertFalse(Company.objects.filter(pk=company.pk).exists())

    def test_removal_with_data_requires_backup_then_final_confirmation(self):
        _, batch = self.upload_batch(("company-original.xml", SAMPLE))
        self.client.post(reverse("batch-export", args=[batch.pk])).close()
        self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        original = Document.objects.get().original
        export_file = Export.objects.get().file
        founder = self.open_as(self.owner)
        self.assertEqual(founder.post(reverse("platform-company-update", args=[self.company.pk]), {
            "action": "archive", "confirm": "on", "reason": "Closed test workspace",
        }).status_code, 302)
        url = reverse("platform-company-remove", args=[self.company.pk])
        page = founder.get(url)
        self.assertEqual(page.context["inventory"], {"documents": 1, "batches": 1, "exports": 1, "comparisons": 1})
        self.assertNotContains(page, "Remove company permanently")
        self.assertContains(founder.post(url, {"step": "remove", "confirm_remove": "yes"}),
                            "The removal confirmation expired")
        confirmed = founder.post(url, {"step": "backup", "backup": "yes"})
        self.assertContains(confirmed, "Remove company permanently")
        self.assertTrue(Company.objects.filter(pk=self.company.pk).exists())
        response = founder.post(url, {"step": "remove", "confirm_remove": "yes",
                                      "confirmation": confirmed.context["confirmation"]})
        self.assertRedirects(response, reverse("platform-users"))
        self.assertFalse(Company.objects.filter(pk=self.company.pk).exists())
        self.assertTrue(Company.objects.filter(pk=self.outsider.membership.company_id).exists())
        self.assertFalse(ReconciliationRun.objects.exists())
        self.assertFalse(original.storage.exists(original.name))
        self.assertFalse(export_file.storage.exists(export_file.name))
        self.assertFalse(RemovedCompanyFile.objects.exists())
        self.reviewer.refresh_from_db()
        self.assertFalse(self.reviewer.is_active)
        self.assertFalse(Membership.objects.filter(user=self.reviewer).exists())
        self.assertTrue(PlatformAuditEvent.objects.filter(action=Action.REMOVE_COMPANY, target_name=self.company.name).exists())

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

    def test_archive_requires_owner_confirmation_and_restore_requires_assigned_company_owner(self):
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

    def test_archived_company_blocks_individual_status_changes_for_owner_and_admin(self):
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

    def test_restore_archived_company_with_individually_locked_owner_then_unlock(self):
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

    def test_restore_requires_room_for_all_existing_members_and_preserves_individual_locks(self):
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

    def test_founder_cannot_archive_own_workspace_and_can_restore_it_if_already_archived(self):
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
