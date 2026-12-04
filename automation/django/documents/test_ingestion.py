from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Export, UploadBatch

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE, SAMPLE_PDF_PATH, sample_pdf, sample_xlsx


class IngestionTests(RegisterTestCase):
    def test_imports_xml_pdf_and_xlsx(self):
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

    def test_invoice_template_formats_identifiers_as_text(self):
        response = self.client.get(reverse("invoice-template"))
        sheet = load_workbook(BytesIO(b"".join(response.streaming_content)))["Invoices"]
        self.assertEqual(sheet.column_dimensions["B"].number_format, "@")

    def test_oversized_batch_request_is_rejected(self):
        response = self.client.generic("POST", reverse("import-batch"), b"", CONTENT_LENGTH=str(43 * 1024 * 1024))
        self.assertEqual(response.status_code, 413)

    def test_vietnamese_template_imports_line_items(self):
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

    def test_unsupported_formats_report_import_errors(self):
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

    def test_batch_reports_failures_and_duplicates(self):
        response = self.upload(
            ("first.xml", SAMPLE), ("same.xml", SAMPLE), ("unreadable.xml", b"<HDon>"),
            ("different.xml", b"<Unknown/>"), ("doctype.xml", b"<!DOCTYPE HDon><HDon/>"),
        )
        self.assertContains(response, "Skipped 1 file(s)")
        self.assertEqual(sorted(Document.objects.values_list("status", flat=True)),
                         ["invalid", "invalid", "review", "unsupported"])
