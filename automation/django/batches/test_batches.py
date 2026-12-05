from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Export, Review, UploadBatch

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class BatchTests(RegisterTestCase):
    def test_batch_export_contains_invoice_totals(self):
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("register")), "/login/?next=/")
        response = self.client.post(reverse("login"), {"username": "uploader", "password": "example-test-password"},
                                    follow=True)
        self.assertContains(response, reverse("import-batch"))
        self.upload_batch(("earlier.xml", SAMPLE))
        second = SAMPLE.replace(b"0000123", b"0000124").replace(b"<DVTTe>VND", b"<DVTTe>vnd")
        line = second[second.index(b"<HHDVu>"):second.index(b"</HHDVu>") + len(b"</HHDVu>")]
        second = second.replace(b"</DSHHDVu>", line + b"</DSHHDVu>")
        third = SAMPLE.replace(b"0000123", b"0000125").replace(b"<DVTTe>VND", b"<DVTTe>USD")
        page, batch = self.upload_batch(("second.xml", second), ("third.xml", third))
        self.assertContains(page, "Download Excel")
        self.assertNotContains(page, "earlier.xml")
        self.assertEqual(Review.objects.count(), 0)
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook.sheetnames, [
            "Summary", "Invoices", "Line items", "File results", "Suppliers", "Invoice checks", "Line tax rates", "XML VAT",
            "Purchase costs", "Cost allocations", "Thông tin xuất",
        ])
        self.assertEqual(list(workbook["Summary"].values)[1:], [("USD", 1, 110000), ("VND", 1, 110000)])
        self.assertEqual(tuple(cell.value for cell in workbook["Summary"][1]),
                         ("Tiền tệ", "Số lượng hóa đơn", "Tổng thanh toán"))
        self.assertEqual(workbook["Invoices"]["E1"].value, "Mã số thuế bên bán")
        self.assertEqual(workbook["Line items"]["D1"].value, "Tên hàng hóa, dịch vụ")
        self.assertEqual([row[1] for row in list(workbook["Invoices"].values)[1:]], ["0000124", "0000125"])
        self.assertEqual(workbook["Line items"].max_row, 4)
        self.assertEqual(Export.objects.get().batch, batch)
        self.assertTrue(Export.objects.get().rules_version)
        normalized = Document.objects.get(invoice_number="0000124")
        self.assertEqual(normalized.extracted["header"]["currency"], "vnd")
        self.assertEqual(normalized.current["header"]["currency"], "VND")
        self.assertContains(self.compare(
            (110000, "2026-11-25", "0000000001", "USD", "C26DEMO", "0000125")
        ), "Reconciliation results")

    def test_partial_export_requires_confirmation(self):
        page, batch = self.upload_batch(
            ("ok.xml", SAMPLE), ("copy.xml", SAMPLE), ("broken.xml", b"<HDon>"), ("unsupported.csv", b"other"),
        )
        self.assertEqual((page.context["included_count"], page.context["excluded_count"]), (1, 3))
        self.assertContains(page, "1 repeated file was automatically excluded from Excel.")
        self.assertEqual(page.context["conflict_count"], 0)
        self.assertContains(page, "The same file appears earlier in this batch.")
        url = reverse("batch-export", args=[batch.pk])
        self.assertContains(self.client.post(url, follow=True), "confirm a partial download")
        self.assertFalse(Export.objects.exists())
        response = self.client.post(url, {"allow_partial": "yes"})
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual([row[:2] for row in list(workbook["File results"].values)[1:]], [
            ("ok.xml", "Có"), ("copy.xml", "Không"), ("broken.xml", "Không"), ("unsupported.csv", "Không"),
        ])
        self.assertEqual(workbook["Invoices"].max_row, 2)
        self.assertEqual(Document.objects.count(), 2)

    def test_batch_correction_is_rechecked_without_approval(self):
        invalid_amount = SAMPLE.replace(b"110000", b"110001")
        page, batch = self.upload_batch(("mismatch.xml", invalid_amount))
        self.assertContains(page, "Subtotal plus tax differs from the stated total")
        document = Document.objects.get()
        self.assertEqual(page.context["included_count"], 0)
        self.assertContains(self.review(document, batch=batch, action="save", note="Corrected source amount",
                                        total="110000"), "Download Excel")
        document.refresh_from_db()
        self.assertEqual(document.status, Document.Status.READY)
        self.assertFalse(Review.objects.get().approved)
        self.assertEqual(document.extracted["header"]["total"], "110001")

    def test_retry_uses_selected_original(self):
        page, batch = self.upload_batch(("a.xml", SAMPLE), ("b.xml", SAMPLE + b"\n"))
        self.assertEqual(page.context["included_count"], 0)
        self.assertContains(page, "Another file has the same seller tax code")
        self.assertContains(page, "2 files need review because they share invoice details")
        first = Document.objects.get(filename="a.xml")
        self.assertContains(self.review(first, batch=batch), "Explain why this invoice should be used")
        self.assertContains(self.review(first, batch=batch, note="Matched the supplier copy"), "Download partial Excel")
        second = Document.objects.get(filename="b.xml")
        self.assertContains(self.review(second, batch=batch, note="Attempt to select second"),
                            "already approved or ready to export")
        retry, _ = self.upload_batch(("new-name.xml", SAMPLE))
        self.assertEqual(retry.context["included_count"], 1)
        self.assertEqual(Document.objects.count(), 2)

    def test_batch_files_are_company_scoped(self):
        _, batch = self.upload_batch(("personal.xml", SAMPLE))
        document = Document.objects.get()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("batch", args=[batch.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("batch-export", args=[batch.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("batch-review", args=[batch.pk, document.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("register")), "personal.xml")
        self.assertEqual(UploadBatch.objects.count(), 1)
