from django.urls import reverse

from register.models import Document, Membership, ReconciliationRun
from register.models.reconciliation import ReconciliationFollowUp

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class ReconciliationFollowUpTests(RegisterTestCase):
    def setUp(self):
        super().setUp()
        self.upload(("source.xml", SAMPLE))
        self.document = Document.objects.get(filename="source.xml")
        self.review(self.document)
        self.compare((115000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        self.run = ReconciliationRun.objects.get()
        self.url = reverse("reconcile-follow-up", args=[self.run.pk, 1])

    def post_note(self, **overrides):
        data = {
            "status": "in_progress", "assignee": self.reviewer.pk,
            "note": "Check the amounts against the source XML.", "revision": 0,
        }
        return self.client.post(self.url, {**data, **overrides})

    def test_follow_up_tracks_status_and_keeps_the_saved_comparison(self):
        result = self.client.get(reverse("reconcile-result", args=[self.run.pk]))
        self.assertContains(result, self.url)
        self.assertContains(self.client.get(self.url), "No follow-up updates yet.")
        self.assertRedirects(self.post_note(), self.url)
        self.assertContains(self.client.get(self.url, headers={"Accept-Language": "vi"}), "Chưa xử lý → Đang xử lý")
        self.assertRedirects(self.post_note(
            status="resolved", assignee="", note="Purchase register corrected.", revision=1,
        ), self.url)

        item = ReconciliationFollowUp.objects.get(run=self.run)
        self.assertEqual((item.status, item.assignee_id, item.revision), ("resolved", None, 2))
        self.assertEqual(list(item.events.order_by("pk").values_list(
            "before_status", "after_status", "before_assignee", "after_assignee", "actor_id",
        )), [
            ("open", "in_progress", "", self.reviewer.get_username(), self.user.pk),
            ("in_progress", "resolved", self.reviewer.get_username(), "", self.user.pk),
        ])
        page = self.client.get(self.url)
        self.assertContains(page, "Purchase register corrected.")
        self.assertContains(page, "115,000")
        self.assertEqual(ReconciliationRun.objects.get(pk=self.run.pk).snapshot, self.run.snapshot)
        self.document.refresh_from_db()
        self.assertEqual(self.document.current["header"]["total"], "110000")

    def test_rejects_invalid_assignee_stale_update_and_missing_note(self):
        self.assertContains(self.post_note(assignee=self.outsider.pk), "Select a valid choice.")
        self.assertContains(self.post_note(note=""), "This field is required.")
        self.assertContains(self.post_note(revision=2), "This follow-up changed")
        self.assertFalse(ReconciliationFollowUp.objects.exists())
        self.assertRedirects(self.post_note(), self.url)
        self.assertContains(self.post_note(status="resolved"), "This follow-up changed")
        item = ReconciliationFollowUp.objects.get(run=self.run)
        self.assertEqual(item.status, "in_progress")
        self.assertEqual(item.events.count(), 1)

    def test_follow_up_is_scoped_to_a_real_exception_and_eligible_company_member(self):
        missing = reverse("reconcile-follow-up", args=[self.run.pk, 2])
        self.assertEqual(self.client.get(missing).status_code, 404)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.post_note().status_code, 404)
        Membership.objects.filter(user=self.reviewer).update(role=Membership.Role.VIEWER)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.post_note().status_code, 403)
        self.assertFalse(ReconciliationFollowUp.objects.exists())
