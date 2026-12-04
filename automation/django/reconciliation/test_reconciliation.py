from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from register.models import Document, ReconciliationRun

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE, reconciliation_sample_xlsx


class ReconciliationTests(RegisterTestCase):
    def test_preview_lists_eligible_company_invoices(self):
        self.upload(
            ("selected.xml", SAMPLE),
            ("outside.xml", SAMPLE.replace(b"2026-11-25", b"2026-10-25").replace(b"0000123", b"0000124")),
            ("pending.xml", SAMPLE.replace(b"0000123", b"0000127")),
        )
        for document in Document.objects.exclude(filename="pending.xml"):
            self.review(document)
        self.client.force_login(self.outsider)
        self.upload(("other-company.xml", SAMPLE))
        self.review(Document.objects.get(filename="other-company.xml"))
        self.client.force_login(self.user)

        response = self.client.get(reverse("reconcile"), {"start": "2026-11-25", "end": "2026-11-25"})
        self.assertEqual([invoice.filename for invoice in response.context["period"]["invoices"]], ["selected.xml"])
        self.assertContains(response, "selected.xml")
        self.assertContains(response, "Company purchase register")
        self.assertNotContains(response, "other-company.xml")
        self.assertIn("no-store", response["Cache-Control"])

    def test_comparison_warns_on_missing_overlap(self):
        self.upload(("selected.xml", SAMPLE))
        self.review(Document.objects.get(filename="selected.xml"))
        response = self.compare((110000, "2026-10-25", "0000000001", "VND", "C26DEMO", "0000123"))
        self.assertContains(response, "All invoice dates in external.xlsx are outside the selected period.")
        self.assertIsNone(response.context["result"])

        response = self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000999"))
        self.assertContains(response, "No shared invoice identifiers in the two sources.")
        self.assertContains(response, "Missing from workbook")
        self.assertContains(response, "Missing from workspace invoices")
        self.assertEqual(ReconciliationRun.objects.count(), 1)
        self.assertNotContains(response, 'id="matched-invoices"')

    def test_comparison_reports_matches_and_exceptions(self):
        self.upload(
            ("match.xml", SAMPLE),
            ("difference.xml", SAMPLE.replace(b"0000123", b"0000124")),
            ("missing.xml", SAMPLE.replace(b"0000123", b"0000125")),
            ("duplicate.xml", SAMPLE.replace(b"0000123", b"0000126")),
            ("pending.xml", SAMPLE.replace(b"0000123", b"0000127")),
        )
        for document in Document.objects.exclude(filename="pending.xml"):
            self.assertContains(self.review(document), "Invoice approved.")
        response = self.compare(
            (110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"),
            (110001, "2026-11-24", "0000000001", "USD", "C26DEMO", "0000124"),
            (110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000126"),
            (110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000126"),
            (110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000999"),
            (110000, "2026-10-25", "0000000001", "VND", "C26DEMO", "0000998"),
        )
        self.assertEqual(response.status_code, 200)
        result = response.context["result"]
        self.assertEqual((result["matched"], result["workspace_count"], result["outside_period"]), (1, 4, 1))
        match, = result["matches"]
        self.assertEqual((match["invoice"]["number"], match["workbook"]["number"]), ("0000123", 2))
        self.assertEqual((match["invoice"]["total"], match["workbook"]["total"]), ("110000", "110000"))
        self.assertNotContains(response, "No shared invoice identifiers in the two sources.")
        self.assertContains(response, "Invoice date differs, Currency differs, Total differs")
        self.assertContains(response, "Missing from workbook")
        self.assertContains(response, "Missing from workspace invoices")
        self.assertContains(response, "Duplicate workbook entries")
        self.assertNotContains(response, "0000127")
        self.assertContains(response, "external.xlsx")
        self.assertContains(response, "Worksheet Sheet")
        self.assertContains(response, "2026-11-01 – 2026-11-30")

    def test_saved_comparison_is_company_scoped(self):
        self.upload(("source-invoice.xml", SAMPLE))
        document = Document.objects.get(filename="source-invoice.xml")
        self.review(document)
        response = self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        run = ReconciliationRun.objects.get()
        result_url = reverse("reconcile-result", args=[run.pk])
        self.assertRedirects(response, result_url)
        self.assertContains(response, reverse("review", args=[document.pk]))

        Document.objects.filter(pk=document.pk).update(deleted_at=timezone.now())
        history_url = reverse("reconcile-history")
        self.client.force_login(self.reviewer)
        self.assertContains(self.client.get(history_url), result_url)
        saved = self.client.get(result_url)
        self.assertContains(saved, "source-invoice.xml")
        self.assertNotContains(saved, reverse("review", args=[document.pk]))
        self.assertEqual(saved.context["result"]["matches"][0]["invoice"]["total"], "110000")
        self.assertEqual(ReconciliationRun.objects.count(), 1)
        self.assertIn("no-store", saved["Cache-Control"])

        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(history_url), "external.xlsx")
        self.assertEqual(self.client.get(result_url).status_code, 404)

    def test_reports_workbook_row_and_cell_differences(self):
        self.upload(("source.xml", SAMPLE))
        self.review(Document.objects.get(filename="source.xml"))
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Seller tax code", "Invoice symbol", "Invoice number", "Invoice date", "Currency", "Total", "Notes"])
        sheet.append(["0000000001", "C26DEMO", "0000123", "2026-11-24", "USD", 120000, "extra detail"])
        sheet.append(["0000000001", "C26DEMO", "0000999", "2026-11-25", "VND", 130000])
        sheet.append(["0000000001", "C26DEMO", "0000988", "bad date", "???", "=1"])
        sheet["G5"] = "orphan note"
        output = BytesIO()
        workbook.save(output)

        response = self.client.post(reverse("reconcile"), {
            "start": "2026-11-24", "end": "2026-11-25",
            "workbook": SimpleUploadedFile("review.xlsx", output.getvalue()),
        }, follow=True)
        result = response.context["result"]
        self.assertEqual(result["issue_row_count"], 2)
        self.assertEqual([item.get("cell") for item in result["issues"]], ["D4", "E4", "F4", None])
        self.assertEqual(result["extra_columns"], [{"column": "G", "header": "Notes", "rows": 2}])
        paired = next(item for item in result["exceptions"] if item["invoice"])
        self.assertEqual([(item["cell"], item["differs"]) for item in paired["fields"]],
                         [("D2", True), ("E2", True), ("F2", True)])
        self.assertContains(response, "Missing from workspace invoices")
        self.assertContains(response, "Excel columns without a comparison rule")

    def test_details_show_unmapped_workbook_columns(self):
        self.upload(("source.xml", SAMPLE))
        self.review(Document.objects.get(filename="source.xml"))
        response = self.client.post(reverse("reconcile"), {
            "start": "2026-11-25", "end": "2026-11-25",
            "workbook": SimpleUploadedFile("agency.xlsx", reconciliation_sample_xlsx()),
        }, follow=True)
        item, = response.context["result"]["exceptions"]
        self.assertEqual(item["excel_rows"], [{"number": 2, "fields": [
            {"header": "Export date", "cell": "D2", "value": "2026-01-01"},
            {"header": "Total Agency", "cell": "H2", "value": "250"},
        ]}])
        self.assertEqual(item["reasons"], ["Currency differs"])

        run = response.context["run"]
        run.snapshot.pop("extra_cells")
        run.save(update_fields=["snapshot"])
        saved = self.client.get(reverse("reconcile-result", args=[run.pk]))
        self.assertContains(saved, "Total Agency")
        self.assertNotContains(saved, "2026-01-01")
        self.assertContains(saved, "Run this comparison again to see the cell contents.")

        matched = self.client.post(reverse("reconcile"), {
            "start": "2026-11-25", "end": "2026-11-25",
            "workbook": SimpleUploadedFile("agency.xlsx", reconciliation_sample_xlsx("VND")),
        }, follow=True)
        self.assertEqual(matched.context["result"]["matched"], 1)
        self.assertContains(matched, "Total Agency")

    def test_history_filters_and_paginates(self):
        for _ in range(7):
            self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        history = reverse("reconcile-history")
        first = self.client.get(history, {"q": "xt", "status": "exceptions", "sort": "oldest"})
        self.assertEqual(len(first.context["runs"]), 6)
        self.assertContains(first, "Showing 1–6 of 7")
        second = self.client.get(history, {"q": "xt", "status": "exceptions", "page": 2})
        self.assertEqual(len(second.context["runs"]), 1)
        self.assertFalse(self.client.get(history, {"status": "matched"}).context["runs"].object_list)

    def test_invalid_cells_are_excluded(self):
        self.upload(("private.xml", SAMPLE), ("valid.xml", SAMPLE.replace(b"0000123", b"0000128")))
        for document in Document.objects.all():
            self.review(document)
        response = self.compare(
            ("=110000", "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"),
            (110000, "2026-11-25", 1, "VND", "C26DEMO", "0000124"),
            (110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000128"),
        )
        self.assertContains(response, "Workbook row needs correction")
        self.assertEqual([entry["reasons"] for entry in response.context["result"]["exceptions"]],
                         [["Workbook row needs correction"]])
        self.assertEqual(response.context["result"]["matched"], 1)
        self.assertContains(response, "Seller tax code must be filled in as text")
        self.assertContains(response, "Total must be a decimal value")
        self.assertIn("no-store", response["Cache-Control"])

        self.client.force_login(self.outsider)
        response = self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        self.assertContains(response, "Missing from workspace invoices")
        self.assertNotContains(response, "private.xml")

    def test_template_has_vietnamese_headers_and_text_ids(self):
        response = self.client.get(reverse("reconcile-template"))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        sheet = workbook["Invoices"]
        self.assertEqual(tuple(cell.value for cell in sheet[1]), (
            "Mã số thuế bên bán", "Ký hiệu hóa đơn", "Số hóa đơn", "Ngày hóa đơn", "Tiền tệ", "Tổng thanh toán",
        ))
        self.assertEqual(sheet.column_dimensions["A"].number_format, "@")

    def test_comparison_rejects_reversed_dates(self):
        response = self.compare(start="2026-12-01")
        self.assertContains(response, "Choose an end date on or after the start date.")

    def test_comparison_rejects_unreadable_workbook(self):
        response = self.client.post(reverse("reconcile"), {
            "start": "2026-11-01", "end": "2026-11-30",
            "workbook": SimpleUploadedFile("corrupt.xlsx", b"not a workbook"),
        })
        self.assertContains(response, "Excel could not read this workbook.")

    def test_comparison_reports_missing_headers(self):
        wrong_headers = Workbook()
        wrong_headers.active.append(["MST", "Invoice", "Amount"])
        output = BytesIO()
        wrong_headers.save(output)
        response = self.client.post(reverse("reconcile"), {
            "start": "2026-11-01", "end": "2026-11-30",
            "workbook": SimpleUploadedFile("different-headers.xlsx", output.getvalue()),
        })
        self.assertIsNone(response.context["result"])
        self.assertContains(response, "Row 1 is missing required columns")
        self.assertContains(response, "Use the reconciliation template or rename the matching headers.")

    def test_vietnamese_headers_match_and_validate(self):
        self.upload(("selected.xml", SAMPLE))
        self.review(Document.objects.get(filename="selected.xml"))
        response = self.client.get(reverse("reconcile-template"))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        sheet = workbook["Invoices"]
        sheet.append(["0000000001", "C26DEMO", "0000123", "2026-11-25", "VND", 110000])
        output = BytesIO()
        workbook.save(output)
        request = {"start": "2026-11-25", "end": "2026-11-25"}
        response = self.client.post(reverse("reconcile"), {
            **request, "workbook": SimpleUploadedFile("so-mua-hang.xlsx", output.getvalue()),
        }, follow=True)
        self.assertEqual(response.context["result"]["matched"], 1)

        sheet["G1"] = "Invoice number"
        output = BytesIO()
        workbook.save(output)
        response = self.client.post(reverse("reconcile"), {
            **request, "workbook": SimpleUploadedFile("trung-tieu-de.xlsx", output.getvalue()),
        })
        self.assertContains(response, "Row 1 repeats the Số hóa đơn column.")
        self.assertIsNone(response.context["result"])
