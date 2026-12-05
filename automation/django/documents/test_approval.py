from django.urls import reverse

from register.models import Company, Document, Membership, PlatformAuditEvent, Review

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class InvoiceApprovalTests(RegisterTestCase):
    def transition(self, document, action, *, note="", revision=None, submission=None):
        return self.client.post(reverse("review", args=[document.pk]), {
            "action": action,
            "approval-revision": document.revision if revision is None else revision,
            "approval-submission": submission or "",
            "approval-note": note,
        }, follow=True)

    def enable_two_step(self):
        Membership.objects.filter(user=self.reviewer).update(role=Membership.Role.OWNER)
        Company.objects.filter(pk=self.company.pk).update(approval_mode=Company.ApprovalMode.TWO_STEP)

    def import_invoice(self, raw=SAMPLE):
        self.upload(("invoice.xml", raw))
        return Document.objects.get()

    def test_self_confirmation_records_the_saved_revision(self):
        document = self.import_invoice()
        page = self.client.get(reverse("review", args=[document.pk]))
        self.assertContains(page, "Confirm and lock")
        self.assertContains(self.transition(document, "confirm"), "Self-confirmed")
        document.refresh_from_db()
        decision = document.reviews.get(action=Review.Action.CONFIRMED)
        self.assertEqual(document.approval_state, Document.ApprovalState.CONFIRMED)
        self.assertEqual(decision.revision, document.revision)
        self.assertEqual(decision.approval_mode, Company.ApprovalMode.SOLO)
        self.assertEqual(decision.snapshot["header"]["total"], "110000")
        self.assertEqual(decision.actor, self.user)

    def test_two_step_requires_a_distinct_owner(self):
        self.enable_two_step()
        document = self.import_invoice()
        self.assertContains(self.transition(document, "confirm"), "This approval action is unavailable")
        self.assertContains(self.transition(document, "submit"), "Awaiting approval")
        submission = document.reviews.get(action=Review.Action.SUBMITTED)
        self.assertContains(self.transition(document, "approve_final", submission=submission.pk),
                            "This approval action is unavailable")
        self.client.force_login(self.reviewer)
        self.assertContains(self.transition(document, "approve_final", submission=submission.pk), "Approved")
        document.refresh_from_db()
        decision = document.reviews.get(action=Review.Action.APPROVED)
        self.assertEqual(document.approval_state, Document.ApprovalState.APPROVED)
        self.assertEqual(decision.revision, submission.revision)
        self.assertEqual(decision.actor, self.reviewer)
        self.assertEqual(decision.approval_mode, Company.ApprovalMode.TWO_STEP)

    def test_pending_policy_stays_two_step_after_switch(self):
        self.enable_two_step()
        document = self.import_invoice()
        self.transition(document, "submit")
        submission = document.reviews.get(action=Review.Action.SUBMITTED)
        settings_url = reverse("invoice-approval-settings")
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.post(settings_url, {"approval_mode": "solo"}).status_code, 302)
        self.assertContains(self.transition(document, "approve_final", submission=submission.pk, revision=99),
                            "changed while you were reviewing")
        self.transition(document, "approve_final", submission=submission.pk)
        self.assertEqual(document.reviews.get(action=Review.Action.APPROVED).approval_mode,
                         Company.ApprovalMode.TWO_STEP)
        policy = PlatformAuditEvent.objects.get(action=PlatformAuditEvent.Action.INVOICE_POLICY)
        self.assertEqual((policy.before, policy.after), ("two_step", "solo"))

    def test_stale_submission_cannot_approve_a_new_round(self):
        self.enable_two_step()
        document = self.import_invoice()
        self.transition(document, "submit")
        first = document.reviews.get(action=Review.Action.SUBMITTED)
        self.transition(document, "withdraw", submission=first.pk)
        self.transition(document, "submit")
        self.client.force_login(self.reviewer)
        response = self.transition(document, "approve_final", submission=first.pk)
        self.assertContains(response, "changed while you were reviewing")
        document.refresh_from_db()
        self.assertEqual(document.approval_state, Document.ApprovalState.PENDING)

    def test_reopen_preserves_approval_and_rejects_stale_confirmation(self):
        document = self.import_invoice()
        self.transition(document, "confirm")
        self.assertContains(self.transition(document, "reopen"), "Enter a reason for this decision.")
        self.assertContains(self.transition(document, "reopen", note="Supplier record changed"), "Needs confirmation")
        self.assertContains(self.transition(document, "confirm"), "changed while you were reviewing")
        document.refresh_from_db()
        self.assertEqual(document.revision, 1)
        self.assertEqual(document.approval_state, Document.ApprovalState.DRAFT)
        decision = document.reviews.get(action=Review.Action.CONFIRMED)
        self.assertEqual(decision.snapshot["header"]["total"], "110000")
        page = self.client.get(reverse("review", args=[document.pk]))
        self.assertContains(page, f'id="review-{decision.pk}"')
        self.assertContains(page, "View saved values")

    def test_finalization_rejects_missing_financial_fields(self):
        document = self.import_invoice(SAMPLE.replace(b"<TgTTTBSo>110000</TgTTTBSo>", b"<TgTTTBSo/>"))
        self.assertContains(self.transition(document, "confirm", note="A note cannot replace a missing total"),
                            "Correct missing or invalid invoice fields")
        self.assertFalse(document.reviews.exists())

    def test_approval_settings_are_company_owner_only(self):
        url = reverse("invoice-approval-settings")
        self.assertEqual(self.client.post(url, {"approval_mode": "two_step"}).status_code, 403)
        self.company.refresh_from_db()
        self.assertEqual(self.company.approval_mode, Company.ApprovalMode.SOLO)

    def test_excluded_invoice_stays_excluded_when_reuploaded(self):
        document = self.import_invoice()
        self.transition(document, "exclude", note="Invoice belongs to a different buyer")
        result, _ = self.upload_batch(("same-invoice.xml", SAMPLE))
        self.assertEqual(result.context["included_count"], 0)
        document.refresh_from_db()
        self.assertEqual(document.approval_state, Document.ApprovalState.EXCLUDED)
        self.assertEqual(Document.objects.count(), 1)

    def test_owner_who_prepared_the_revision_cannot_approve_it(self):
        self.enable_two_step()
        document = self.import_invoice()
        self.client.force_login(self.reviewer)
        self.review(document, action="save", note="Corrected the supplier label", seller_name="Vendor")
        document.refresh_from_db()
        self.client.force_login(self.user)
        self.transition(document, "submit")
        submission = document.reviews.get(action=Review.Action.SUBMITTED)
        self.client.force_login(self.reviewer)
        self.assertContains(self.transition(document, "approve_final", submission=submission.pk),
                            "This approval action is unavailable")
        self.assertFalse(document.reviews.filter(action=Review.Action.APPROVED).exists())
