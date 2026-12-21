from django.conf import settings
from django.urls import reverse

from register.documents.relationships import effective_relationships
from register.models import Document, Membership
from register.models.documents import InvoiceRelationship

from ..support.base import RegisterTestCase


SAMPLES = settings.BASE_DIR / "samples" / "phase-2"
ORIGINAL = (SAMPLES / "01-mua-vao.xml").read_bytes()
REPLACEMENT = (SAMPLES / "05-hoa-don-thay-the.xml").read_bytes()


class InvoiceRelationshipTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.company.tax_identifier = "0000000002"
        cls.company.save(update_fields=["tax_identifier"])
        Membership.objects.filter(user=cls.user).update(role=Membership.Role.OWNER)

    def confirm(self, document, action="confirm"):
        self.client.post(reverse("review", args=[document.pk]), {
            "action": action, "approval-revision": document.revision,
            "approval-note": "Checked against source",
        })
        document.refresh_from_db()

    def approved_pair(self, raw=REPLACEMENT):
        self.upload_batch(("original.xml", ORIGINAL), ("related.xml", raw))
        original = Document.objects.get(filename="original.xml")
        related = Document.objects.get(filename="related.xml")
        for document in (original, related):
            self.confirm(document)
            self.assertEqual(document.approval_state, Document.ApprovalState.CONFIRMED)
        return original, related

    def apply(self, original, related, *, note="Supplier corrected the invoice", original_review=None):
        return self.client.post(reverse("review", args=[related.pk]), {
            "action": "apply_relationship", "relationship-note": note,
            "relationship-original_review": original_review or original.reviews.filter(approved=True).first().pk,
            "relationship-related_review": related.reviews.get(approved=True).pk,
        }, follow=True)

    def test_owner_applies_approved_replacement_and_records_versions(self):
        original, related = self.approved_pair()
        self.assertEqual(effective_relationships(self.company), (set(), set()))
        page = self.client.get(reverse("review", args=[related.pk]))
        self.assertContains(page, "Change to the total for this month")
        self.assertContains(page, "22,000 VND")
        self.assertContains(self.apply(original, related, note=""), "This field is required")
        self.assertContains(self.apply(original, related), "Relationship applied")

        self.assertEqual(effective_relationships(self.company), ({related.pk}, {original.pk}))
        decision = InvoiceRelationship.objects.get()
        self.assertEqual(decision.actor, self.user)
        self.assertEqual(decision.original_review.document, original)
        self.assertEqual(decision.related_review.snapshot["header"]["total"], "132000")
        self.assertEqual(decision.note, "Supplier corrected the invoice")
        self.assertContains(self.apply(original, related), "This relationship is already applied.")
        self.assertEqual(InvoiceRelationship.objects.count(), 1)

    def test_revision_change_requires_new_relationship_decision(self):
        original, related = self.approved_pair()
        old_review_id = original.reviews.get(approved=True).pk
        self.apply(original, related)
        self.confirm(original, action="reopen")
        self.assertEqual(effective_relationships(self.company), (set(), set()))
        self.assertContains(self.client.get(reverse("review", args=[related.pk])),
                            "Approve both invoice versions before applying this relationship.")
        self.confirm(original)

        stale = self.apply(original, related, original_review=old_review_id)
        self.assertContains(stale, "This invoice changed while you were reviewing it.")
        self.assertEqual(effective_relationships(self.company), (set(), set()))
        self.assertContains(self.apply(original, related), "Relationship applied")
        self.assertEqual(InvoiceRelationship.objects.count(), 2)

    def test_same_company_processor_and_outsider_cannot_apply(self):
        original, related = self.approved_pair()
        self.client.force_login(self.reviewer)
        self.assertNotContains(self.client.get(reverse("review", args=[related.pk])), "Apply invoice relationship")
        self.assertEqual(self.apply(original, related).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.apply(original, related).status_code, 404)
        self.assertFalse(InvoiceRelationship.objects.exists())

    def test_cross_month_replacement_stays_in_review(self):
        original, related = self.approved_pair(REPLACEMENT.replace(b"2026-11-29", b"2026-12-01"))
        self.assertContains(self.apply(original, related),
                            "This relationship requires dates in the same month, in invoice order.")
        self.assertFalse(InvoiceRelationship.objects.exists())

    def test_second_replacement_cannot_supersede_same_original(self):
        original, related = self.approved_pair()
        self.apply(original, related)
        self.upload_batch(("other-replacement.xml", REPLACEMENT.replace(b"0000124", b"0000125")))
        other = Document.objects.get(filename="other-replacement.xml")
        self.confirm(other)
        self.assertContains(self.apply(original, other), "Review connected invoice chains before applying this change.")
        self.assertEqual(effective_relationships(self.company), ({related.pk}, {original.pk}))

    def test_negative_adjustment_preserves_original_and_signed_total(self):
        raw = REPLACEMENT
        for before, after in (
            (b"<TCHDon>1", b"<TCHDon>2"), (b"<SLuong>2", b"<SLuong>-2"),
            (b">60000<", b">10000<"), (b">120000<", b">-20000<"),
            (b">12000<", b">-2000<"), (b">132000<", b">-22000<"),
        ):
            raw = raw.replace(before, after)
        original, related = self.approved_pair(raw)
        self.assertContains(self.apply(original, related), "Relationship applied")
        self.assertEqual(effective_relationships(self.company), ({related.pk}, set()))
        decision = InvoiceRelationship.objects.get()
        self.assertEqual(decision.kind, InvoiceRelationship.Kind.ADJUSTMENT)
        self.assertEqual(decision.related_review.snapshot["header"]["total"], "-22000")
