from datetime import datetime, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from ..models import Document, Export, Review, UploadBatch
from .base import RegisterTestCase
from .fixtures import SAMPLE, SAMPLE_PDF_PATH, sample_pdf, sample_xlsx


class BatchesTests(RegisterTestCase):
    def test_overview_lists_only_the_four_latest_batches_and_links_to_history(self):
        batches = [UploadBatch.objects.create(company=self.company, uploaded_by=self.user) for _ in range(5)]
        start = timezone.now() - timedelta(minutes=5)
        for offset, batch in enumerate(batches):
            UploadBatch.objects.filter(pk=batch.pk).update(created_at=start + timedelta(minutes=offset))
        UploadBatch.objects.create(company=self.outsider.membership.company, uploaded_by=self.outsider)

        overview = self.client.get(reverse("register"))
        self.assertEqual(list(overview.context["recent_batches"]), list(reversed(batches[-4:])))
        self.assertContains(overview, '<details class="recent-uploads">')
        self.assertContains(overview, reverse("history"))
        self.assertNotContains(overview, reverse("batch", args=[batches[0].pk]))
        history = self.client.get(reverse("history"))
        self.assertEqual(history.context["batches"].paginator.count, 5)

    def test_history_filters_batches_and_exports_without_changing_file_counts(self):
        second_xml = SAMPLE.replace(b"0000123", b"0000124")
        _, batch = self.upload_batch(("service-transport.xml", SAMPLE), ("parts.xml", second_xml))
        self.client.post(reverse("batch-export", args=[batch.pk])).close()
        export = Export.objects.get(batch=batch)
        in_period = timezone.make_aware(datetime(2026, 12, 1, 0, 15))
        UploadBatch.objects.filter(pk=batch.pk).update(created_at=in_period)
        Export.objects.filter(pk=export.pk).update(created_at=in_period)
        awaiting = UploadBatch.objects.create(company=self.company, uploaded_by=self.user)
        UploadBatch.objects.filter(pk=awaiting.pk).update(created_at=in_period)
        UploadBatch.objects.create(company=self.outsider.membership.company, uploaded_by=self.outsider)
        history = reverse("history")

        for query in ("transport", str(batch.pk), str(batch.pk)[:8], str(batch.pk)[2:4]):
            result = self.client.get(history, {"q": query, "start": "2026-12-01", "end": "2026-12-01",
                                               "status": "processed"})
            self.assertEqual(list(result.context["batches"]), [batch])
            self.assertEqual(result.context["batches"][0].file_count, 2)
            self.assertEqual(list(result.context["exports"]), [export])
        by_user = self.client.get(history, {"section": "exports", "q": self.user.username[:2]})
        self.assertFalse(list(by_user.context["batches"]))
        self.assertEqual(list(by_user.context["exports"]), [export])

        waiting = self.client.get(history, {"status": "awaiting"})
        self.assertEqual(list(waiting.context["batches"]), [awaiting])
        self.assertEqual(list(waiting.context["exports"]), [export])
        outside = self.client.get(history, {"end": "2026-11-30"})
        self.assertFalse(list(outside.context["batches"]))
        self.assertFalse(list(outside.context["exports"]))
        invalid = self.client.get(history, {"start": "2026-12-02", "end": "2026-12-01"})
        self.assertContains(invalid, "Choose an end date on or after the start date.")

    def test_history_pagination_preserves_filters(self):
        UploadBatch.objects.bulk_create([UploadBatch(company=self.company, uploaded_by=self.user) for _ in range(21)])
        Export.objects.bulk_create([
            Export(company=self.company, actor=self.user, template_version="test", documents=[]) for _ in range(9)
        ])
        Export.objects.create(company=self.company, actor=self.reviewer, template_version="test", documents=[])
        history = reverse("history")
        params = {"status": "awaiting"}
        first = self.client.get(history, params)
        self.assertContains(first, "status=awaiting&amp;section=batches&amp;batches=2")
        self.assertContains(first, "Showing 1–6 of 21")
        self.assertNotContains(first, 'id="excel-exports"')
        second = self.client.get(history, {**params, "batches": 2})
        self.assertEqual(second.context["batches"].paginator.count, 21)
        self.assertEqual(len(second.context["batches"]), 6)
        self.assertContains(second, "Showing 7–12 of 21")
        exports = self.client.get(history, {**params, "q": self.user.username[:2], "section": "exports", "exports": 2})
        self.assertEqual(len(exports.context["exports"]), 3)
        self.assertContains(exports, "Showing 7–9 of 9")
        self.assertNotContains(exports, 'id="uploaded-batches"')

    def test_history_can_order_export_rows_by_invoice_count(self):
        smaller = Export.objects.create(company=self.company, actor=self.user, template_version="test",
                                        documents=[{"id": "one"}])
        larger = Export.objects.create(company=self.company, actor=self.user, template_version="test",
                                       documents=[{"id": "one"}, {"id": "two"}])
        for sort, expected, counts in (
            ("invoices", [smaller, larger], [1, 2]), ("-invoices", [larger, smaller], [2, 1]),
        ):
            response = self.client.get(reverse("history"), {"section": "exports", "sort": sort})
            entries = list(response.context["exports"])
            self.assertEqual(entries, expected)
            self.assertEqual([entry.invoice_count for entry in entries], counts)
            self.assertTrue(all("documents" in entry.get_deferred_fields() for entry in entries))

    def test_one_user_can_sign_in_process_and_download_batch_totals(self):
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
            "Purchase costs", "Cost allocations",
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

    def test_partial_export_reports_all_exclusions_and_requires_confirmation(self):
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

    def test_conflicting_originals_require_a_choice_and_retry_reuses_the_selected_original(self):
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

    def test_batch_files_and_download_are_isolated_by_company(self):
        _, batch = self.upload_batch(("personal.xml", SAMPLE))
        document = Document.objects.get()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("batch", args=[batch.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("batch-export", args=[batch.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("batch-review", args=[batch.pk, document.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("register")), "personal.xml")
        self.assertEqual(UploadBatch.objects.count(), 1)

    def test_xml_pdf_and_xlsx_share_the_same_workflow_and_saved_result(self):
        pdf, xlsx = sample_pdf(), sample_xlsx()
        page, batch = self.upload_batch(("input.xml", SAMPLE), ("input.pdf", pdf), ("input.xlsx", xlsx))
        self.assertEqual((page.context["included_count"], page.context["excluded_count"]), (3, 0))
        self.assertContains(page, "330,000")
        for name, raw in [("input.pdf", pdf), ("input.xlsx", xlsx)]:
            document = Document.objects.get(filename=name)
            response = self.client.get(reverse("original", args=[document.pk]))
            self.assertEqual(b"".join(response.streaming_content), raw)
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        output = b"".join(response.streaming_content)
        self.assertEqual(load_workbook(BytesIO(output))["Summary"]["C2"].value, 330000)
        export = Export.objects.get(batch=batch)
        history = self.client.get(reverse("history"), {"section": "exports"})
        self.assertContains(history, reverse("download-export", args=[export.pk]))
        reply = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(reply.streaming_content), output)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("download-export", args=[export.pk])).status_code, 404)

    def test_downloadable_pdf_example_imports_and_exports(self):
        sample = SAMPLE_PDF_PATH
        self.assertContains(self.client.get(reverse("register")), sample.name)
        page, batch = self.upload_batch((sample.name, sample.read_bytes()))
        self.assertEqual((page.context["included_count"], page.context["excluded_count"]), (1, 0))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook["Invoices"]["B2"].value, "0000842")
        self.assertEqual(list(workbook["Summary"].values)[1], ("VND", 1, 275000))

    def test_invoice_template_formats_identifiers_and_large_requests_are_rejected(self):
        response = self.client.get(reverse("invoice-template"))
        sheet = load_workbook(BytesIO(b"".join(response.streaming_content)))["Invoices"]
        self.assertEqual(sheet.column_dimensions["B"].number_format, "@")
        response = self.client.generic("POST", reverse("import-batch"), b"", CONTENT_LENGTH=str(43 * 1024 * 1024))
        self.assertEqual(response.status_code, 413)

    def test_vietnamese_invoice_template_accepts_an_invoice_and_its_line_items(self):
        response = self.client.get(reverse("invoice-template"))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        workbook["Invoices"].append([
            None, "0000123", "C26DEMO", "2026-11-25", "0000000001", "Nhà cung cấp mẫu", None, None,
            "VND", 100000, 10000, 110000,
        ])
        workbook["Line items"].append([None, "0000123", 1, "Vận chuyển", "chuyến", 2, 50000, 100000, "10%"])
        output = BytesIO()
        workbook.save(output)
        page, batch = self.upload_batch(("hoa-don.xlsx", output.getvalue()))
        self.assertEqual(page.context["included_count"], 1)
        invoice = batch.items.get().document.current
        self.assertEqual(invoice["header"]["number"], "0000123")
        self.assertEqual(invoice["lines"][0]["description"], "Vận chuyển")
        self.assertEqual(invoice["lines"][0]["amount"], "100000")

    def test_batch_upload_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        rejected = client.post(reverse("import-batch"), {"files": [SimpleUploadedFile("example.xml", SAMPLE)]})
        self.assertEqual(rejected.status_code, 403)
        self.assertFalse(UploadBatch.objects.exists())
        client.get(reverse("register"))
        accepted = client.post(
            reverse("import-batch"), {"files": [SimpleUploadedFile("example.xml", SAMPLE)]},
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(UploadBatch.objects.count(), 1)

    def test_quote_and_multi_invoice_workbook_report_clear_import_errors(self):
        quote = sample_pdf(["Service quotation", "Scope: Delivery", "Price: 125000"])
        workbook = load_workbook(BytesIO(sample_xlsx()))
        sheet = workbook["Invoices"]
        second = [cell.value for cell in sheet[2]]
        second[0] = "0000790"
        sheet.append(second)
        output = BytesIO()
        workbook.save(output)
        response, batch = self.upload_batch(("quote.pdf", quote), ("multiple.xlsx", output.getvalue()))
        self.assertEqual((response.context["included_count"], response.context["excluded_count"]), (0, 2))
        self.assertContains(response, "Use a text-based invoice matching the PDF example")
        self.assertContains(response, "Use one invoice per workbook")
        rejected = self.client.post(reverse("batch-export", args=[batch.pk]), {"allow_partial": "yes"}, follow=True)
        self.assertContains(rejected, "There are no exportable invoices in this batch.")
        self.assertFalse(Export.objects.exists())

    def test_batch_reports_individual_failures_and_repeat_uploads(self):
        response = self.upload(
            ("first.xml", SAMPLE), ("same.xml", SAMPLE), ("unreadable.xml", b"<HDon>"),
            ("different.xml", b"<Unknown/>"), ("doctype.xml", b"<!DOCTYPE HDon><HDon/>"),
        )
        self.assertContains(response, "Skipped 1 file(s)")
        self.assertEqual(sorted(Document.objects.values_list("status", flat=True)),
                         ["invalid", "invalid", "review", "unsupported"])
