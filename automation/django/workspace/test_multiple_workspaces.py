from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from register.models import Company, CompanyJoinRequest, Document, Invitation, Membership, UploadBatch
from register.workspace.access import workspace_reverse
from register.workspace.registration import hash_code

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class MultipleWorkspacesTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Membership.objects.filter(user=cls.user).update(role=Membership.Role.OWNER)
        cls.other = cls.outsider.memberships.get().company
        cls.other.approval_mode = Company.ApprovalMode.TWO_STEP
        cls.other.max_members = 4
        cls.other.save(update_fields=["approval_mode", "max_members"])
        Membership.objects.filter(user=cls.outsider).update(role=Membership.Role.OWNER)

    def scoped(self, company, route, *args):
        return workspace_reverse(company.pk, route, args=args)

    def upload_in_company(self, company, filename):
        response = self.client.post(self.scoped(company, "import-batch"), {
            "files": [SimpleUploadedFile(filename, SAMPLE)],
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(f"/workspaces/{company.pk}/batches/"))
        return Document.objects.get(filename=filename)

    def test_two_tabs_keep_targets_and_reject_unscoped_writes(self):
        Membership.objects.create(user=self.user, company=self.other)
        self.assertRedirects(self.client.get(reverse("register")), reverse("workspace-chooser"))
        first = self.upload_in_company(self.company, "first.xml")
        second = self.upload_in_company(self.other, "second.xml")
        self.assertEqual((first.company_id, second.company_id), (self.company.pk, self.other.pk))
        self.assertEqual(self.client.post(reverse("import-batch"), {}).status_code, 403)
        self.assertEqual(UploadBatch.objects.count(), 2)
        a = self.client.get(self.scoped(self.company, "documents"))
        self.assertContains(a, "first.xml")
        self.assertNotContains(a, "second.xml")
        self.assertContains(a, self.scoped(self.company, "history"))
        self.assertNotContains(a, self.scoped(self.other, "history"))
        b = self.client.get(self.scoped(self.other, "documents"))
        self.assertContains(b, "second.xml")
        self.assertNotContains(b, "first.xml")
        self.assertEqual(self.client.get(self.scoped(self.other, "original", first.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.scoped(self.company, "review", second.pk)).status_code, 404)

    def test_approval_settings_and_roles_follow_each_company(self):
        membership = Membership.objects.create(user=self.user, company=self.other, role=Membership.Role.VIEWER)
        first = self.upload_in_company(self.company, "may-upload.xml")
        self.assertEqual(self.client.post(self.scoped(self.other, "import-batch"), {}).status_code, 403)
        self.assertEqual(self.client.post(self.scoped(self.other, "invoice-approval-settings"), {
            "approval_mode": Company.ApprovalMode.SOLO,
        }).status_code, 403)
        self.assertEqual(self.client.get(self.scoped(self.other, "documents")).status_code, 200)
        self.other.refresh_from_db()
        self.assertEqual(self.other.approval_mode, Company.ApprovalMode.TWO_STEP)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.create(user=self.user, company=self.other)
        Membership.objects.filter(pk=membership.pk).update(role=Membership.Role.PROCESSOR)
        second = self.upload_in_company(self.other, "other-approval.xml")
        approval = {"approval-revision": 0, "approval-note": "Checked against the synthetic source"}
        self.assertEqual(self.client.post(self.scoped(self.company, "review", first.pk), {
            **approval, "action": "confirm",
        }).status_code, 302)
        self.assertEqual(self.client.post(self.scoped(self.other, "review", second.pk), {
            **approval, "action": "submit",
        }).status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.approval_state, Document.ApprovalState.CONFIRMED)
        self.assertEqual(second.approval_state, Document.ApprovalState.PENDING)

    def test_company_lock_and_archive_leave_the_other_workspace_accessible(self):
        member = Membership.objects.create(user=self.user, company=self.other)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.post(reverse("company-member-status", args=[member.pk]), {
            "action": "lock", "reason": "Pause this workspace membership",
        }).status_code, 302)
        member.refresh_from_db()
        self.assertIsNotNone(member.disabled_at)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.scoped(self.other, "register")),
                            "Your access to this company is disabled.", status_code=403)
        self.assertEqual(self.client.get(self.scoped(self.company, "register")).status_code, 200)
        Membership.objects.filter(pk=member.pk).update(disabled_at=None)
        Company.objects.filter(pk=self.other.pk).update(archived_at=timezone.now())
        self.assertEqual(self.client.get(self.scoped(self.other, "register")).status_code, 403)
        self.assertEqual(self.client.get(self.scoped(self.company, "register")).status_code, 200)

    def test_existing_account_invitation_requires_target_owner_approval(self):
        code = "synthetic-second-workspace"
        invite = Invitation.objects.create(
            company=self.other, role=Membership.Role.VIEWER, code_hash=hash_code(code),
            expires_at=timezone.now() + timedelta(days=1),
        )
        selection = reverse("workspace-chooser")
        self.assertRedirects(self.client.post(selection, {"invite": code}), selection)
        application = CompanyJoinRequest.objects.get(user=self.user, company=self.other)
        self.assertEqual(application.status, CompanyJoinRequest.Status.PENDING)
        self.assertFalse(Membership.objects.filter(user=self.user, company=self.other).exists())
        invite.refresh_from_db()
        self.assertIsNotNone(invite.used_at)
        self.assertContains(self.client.post(selection, {"invite": code}), "This invitation is no longer available.")
        self.client.force_login(self.outsider)
        review = reverse("review-join-request", args=[application.pk])
        self.assertEqual(self.client.post(review, {"action": "approve"}).status_code, 302)
        self.assertEqual(Membership.objects.get(user=self.user, company=self.other).role, Membership.Role.VIEWER)
        self.assertEqual(Membership.objects.get(user=self.user, company=self.company).role, Membership.Role.OWNER)

    def test_inviting_current_member_preserves_the_unused_invitation(self):
        code = "synthetic-invite-current-member"
        invite = Invitation.objects.create(
            company=self.company, role=Membership.Role.VIEWER, code_hash=hash_code(code),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.assertContains(self.client.post(reverse("workspace-chooser"), {"invite": code}),
                            "This account already belongs to the company.")
        invite.refresh_from_db()
        self.assertIsNone(invite.used_at)
        self.assertFalse(CompanyJoinRequest.objects.exists())

    def test_branded_organization_links_keep_explicit_scope(self):
        Membership.objects.create(user=self.user, company=self.other)
        path = self.scoped(self.other, "profile")
        self.client.logout()
        self.assertRedirects(self.client.get(path), reverse("login", query={"next": path}))
        response = self.client.post(reverse("login", query={"next": path}), {
            "username": self.user.username, "password": "example-test-password", "next": path,
        })
        self.assertRedirects(response, path)
        page = self.client.get(path)
        self.assertContains(page, self.scoped(self.other, "documents"))
        self.assertContains(page, 'action="/logout/"')
        self.assertContains(page, 'href="/workspaces/"')
