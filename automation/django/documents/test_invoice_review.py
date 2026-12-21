from django.urls import reverse

from register.models import Document, Membership, PlatformAuditEvent, Review

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE, sample_pdf


class InvoiceReviewTests(RegisterTestCase):
    def test_tax_identifier_requires_owner_and_is_masked_in_audit(self):
        endpoint = reverse("company-tax-settings")
        attrs = {"tax_identifier": "0000000002"}
        self.assertEqual(self.client.post(endpoint, attrs).status_code, 403)
        Membership.objects.filter(user=self.user).update(role=Membership.Role.OWNER)
        self.assertContains(self.client.post(endpoint, {"tax_identifier": "bad"}, follow=True), "10-digit tax code")
        self.client.post(endpoint, attrs)
        self.company.refresh_from_db()
        self.assertEqual(self.company.tax_identifier, "0000000002")
        event = PlatformAuditEvent.objects.get(company=self.company, action=PlatformAuditEvent.Action.TAX_IDENTIFIER)
        self.assertEqual(event.after, "••••0002")

    def test_direction_uses_workspace_tax_identifier_and_locks_with_revision(self):
        self.company.tax_identifier = "0000000002"
        self.company.save(update_fields=["tax_identifier"])
        self.upload(("source.xml", SAMPLE))
        document = Document.objects.get()
        self.assertEqual(document.direction, Document.Direction.PURCHASE)
        self.assertContains(self.review(document, action="save", direction=Document.Direction.SALE), "Describe your correction")
        self.review(document, note="Issued on behalf of this store.", direction=Document.Direction.SALE)
        document.refresh_from_db()
        self.assertEqual((document.direction, document.approval_state), (Document.Direction.SALE, Document.ApprovalState.CONFIRMED))
        self.assertEqual(document.reviews.get(action=Review.Action.CONFIRMED).snapshot["direction"], Document.Direction.SALE)
        self.review(document, action="save", direction=Document.Direction.PURCHASE, note="Late change")
        document.refresh_from_db()
        self.assertEqual(document.direction, Document.Direction.SALE)

    def test_xml_financial_error_blocks_confirmation_until_corrected(self):
        raw = SAMPLE.replace(b"<PBan>demo</PBan>", b"<PBan>demo</PBan><KHMSHDon>1</KHMSHDon>")
        self.upload(("mismatch.xml", raw.replace(b">110000<", b">110001<")))
        document = Document.objects.get()
        self.assertContains(self.review(document, note="Checked source"), "Correct missing or invalid invoice fields")
        self.review(document, total="110000", note="Confirmed total from source register.")
        document.refresh_from_db()
        self.assertEqual(document.approval_state, Document.ApprovalState.CONFIRMED)
        self.assertEqual(document.current["header"]["total"], "110000")
        self.assertEqual(document.extracted["source_fields"]["header"]["total"]["value"], "110001")

    def test_original_candidate_stays_inside_workspace(self):
        self.upload(("original.xml", SAMPLE))
        self.client.force_login(self.outsider)
        self.upload(("other-company.xml", SAMPLE))
        related = SAMPLE.replace(b"0000123", b"0000188").replace(
            b"</TTChung>", b"<TTHDLQuan><TCHDon>1</TCHDon><KHHDCLQuan>C26DEMO</KHHDCLQuan>"
            b"<SHDCLQuan>0000123</SHDCLQuan><NLHDCLQuan>2026-11-25</NLHDCLQuan></TTHDLQuan></TTChung>",
        )
        self.client.force_login(self.user)
        self.upload(("replacement.xml", related))
        document = Document.objects.get(filename="replacement.xml")
        page = self.client.get(reverse("review", args=[document.pk]))
        self.assertContains(page, "Replacement invoice")
        self.assertContains(page, "original.xml")
        self.assertNotContains(page, "other-company.xml")

    def test_pdf_maps_party_blocks_and_amount_source_locations(self):
        raw = sample_pdf([
            "Invoice no.: 0000456", "Ky hieu: C26DEMO", "Ngay lap: 25/11/2026",
            "Nguoi ban:", "Ten don vi: Demo Supplier", "MST: 0000000001",
            "Nguoi mua:", "Ten don vi: Demo Store", "MST: 0000000002",
            "Don vi tien te: VND", "Cong tien hang: 1.000.000", "Tong tien thue GTGT: 100000",
            "Tong cong tien thanh toan: 1.100.000",
        ])
        _, batch = self.upload_batch(("ledger.pdf", raw))
        document = batch.items.get().document
        self.assertEqual(document.current["header"]["buyer_tax_code"], "0000000002")
        self.assertEqual(document.current["header"]["date"], "2026-11-25")
        self.assertEqual(document.current["header"]["total"], "1100000")
        self.assertEqual(document.status, Document.Status.REVIEW)
        page = self.client.get(reverse("review", args=[document.pk]))
        self.assertContains(page, "1.100.000")
        self.assertContains(page, "Page 1 · text line 13")

    def test_pdf_ambiguous_total_requires_manual_value(self):
        raw = sample_pdf(["Invoice number: 009", "Invoice symbol: C26DEMO", "Invoice date: 2026-11-25",
                          "Seller tax code: 0000000001", "Seller name: Demo", "Currency: VND", "Total: 110.000"])
        page, batch = self.upload_batch(("ambiguous.pdf", raw))
        document = batch.items.get().document
        self.assertEqual(document.current["header"]["total"], "")
        self.assertContains(page, "ambiguous separator")
        self.review(document, action="approve", batch=batch, note="Original shows 110000 VND", total="110000")
        self.assertEqual(Document.objects.get(pk=document.pk).approval_state, Document.ApprovalState.CONFIRMED)

    def test_sales_do_not_enter_the_purchase_register(self):
        self.company.tax_identifier = "0000000001"
        self.company.save(update_fields=["tax_identifier"])
        self.upload(("sale.xml", SAMPLE))
        document = Document.objects.get()
        self.assertEqual(document.direction, Document.Direction.SALE)
        self.review(document)
        self.assertContains(self.client.post(reverse("export"), follow=True), "Approve an invoice before exporting.")
        page = self.client.get(reverse("reconcile"), {"start": "2026-11-01", "end": "2026-11-30"})
        self.assertEqual(page.context["period"]["invoices"], [])
