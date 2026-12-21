from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Export, Review

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class DocumentsTests(RegisterTestCase):
    def test_document_filters_include_date_endpoints(self):
        later = SAMPLE.replace(b"0000123", b"0000124").replace(b"2026-11-25", b"2026-11-26")
        self.upload_batch(("vendor-first.xml", SAMPLE), ("vendor-later.xml", later), ("bad.xml", b"<HDon>"))
        result = self.client.get(reverse("documents"), {
            "q": "vendor", "status": "ready", "from": "2026-11-25", "to": "2026-11-25",
        })
        self.assertEqual([doc.filename for doc in result.context["page"]], ["vendor-first.xml"])
        self.assertContains(self.client.get(reverse("documents"), {"from": "wrong-date"}), "Enter filter dates")

    def test_import_review_and_export(self):
        self.upload(("original.xml", SAMPLE))
        document = Document.objects.get()
        self.assertEqual(document.invoice_number, "0000123")
        original = self.client.get(reverse("original", args=[document.pk]))
        self.assertEqual(b"".join(original.streaming_content), SAMPLE)
        self.assertContains(self.client.get(reverse("review", args=[document.pk])), "Nhà cung cấp mẫu")

        self.client.force_login(self.reviewer)
        self.assertContains(self.review(document, note="Corrected seller label", seller_name="=1+1"), "Invoice approved.")
        document.refresh_from_db()
        self.assertEqual(document.extracted["header"]["seller_name"], "Nhà cung cấp mẫu")
        self.assertEqual(Review.objects.get().actor, self.reviewer)
        response = self.client.post(reverse("export"))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook.sheetnames, ["Invoices", "Line items", "Thông tin xuất"])
        self.assertEqual(workbook["Invoices"]["B2"].value, "0000123")
        self.assertEqual(workbook["Invoices"]["F2"].value, "=1+1")
        self.assertEqual(workbook["Invoices"]["F2"].data_type, "s")
        self.assertEqual(workbook["Invoices"]["L2"].value, 110000)
        self.assertEqual(workbook["Line items"]["H2"].value, 100000)
        self.assertEqual(Export.objects.get().documents[0]["id"], str(document.id))
        self.assertEqual(Export.objects.get().documents[0]["revision"], 1)

    def test_multi_invoice_xml_is_unsupported(self):
        invoice = SAMPLE.split(b"\n", 1)[1]
        self.upload(("bundle.xml", b"<Envelope><DLieu>" + invoice * 2 + b"</DLieu></Envelope>"))
        self.assertEqual(Document.objects.get().status, Document.Status.UNSUPPORTED)

    def test_review_requires_amount_acknowledgement(self):
        self.upload(("mismatch.xml", SAMPLE.replace(b"110000", b"110001")))
        document = Document.objects.get()
        response = self.review(document)
        self.assertContains(response, "Subtotal plus tax differs")
        self.assertContains(response, "Describe your correction")
        self.assertContains(self.review(document, note="Confirmed source total"), "Invoice approved.")

    def test_only_one_duplicate_can_be_approved(self):
        self.upload(("a.xml", SAMPLE), ("b.xml", SAMPLE + b"\n"))
        first = Document.objects.get(filename="a.xml")
        second = Document.objects.get(filename="b.xml")
        self.assertContains(self.client.get(reverse("review", args=[first.pk])), "Possible duplicate")
        self.assertContains(self.review(first), "Explain why this invoice should be used")
        self.assertContains(self.review(first, note="Matched the supplier copy"), "Invoice approved.")
        self.assertContains(self.review(second), "is already approved")
        self.assertEqual(Document.objects.filter(status=Document.Status.APPROVED).count(), 1)

    def test_stale_review_preserves_newer_edits(self):
        self.upload(("invoice.xml", SAMPLE))
        invoice = Document.objects.get()
        self.assertContains(self.review(invoice, action="save", note="Changed seller name",
                                        seller_name="Updated name"), "Corrections saved.")
        self.assertContains(self.review(invoice, note="An outdated page"), "changed while you were reviewing")
        self.assertEqual(Review.objects.count(), 1)

    def test_documents_and_exports_are_company_scoped(self):
        self.upload(("private.xml", SAMPLE))
        document = Document.objects.get()
        self.review(document)
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(reverse("register")), "private.xml")
        self.assertEqual(self.client.get(reverse("review", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("original", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("export")).status_code, 302)
        self.assertFalse(Export.objects.exists())
