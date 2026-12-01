from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from ..models import Document
from .base import RegisterTestCase
from .fixtures import SAMPLE


class ReconciliationTests(RegisterTestCase):
    def test_reconciliation_matches_and_reports_exceptions_for_the_selected_period(self):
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
        self.assertContains(response, "Invoice date differs, Currency differs, Total differs")
        self.assertContains(response, "Missing from workbook")
        self.assertContains(response, "Missing from workspace invoices")
        self.assertContains(response, "Duplicate workbook entries")
        self.assertNotContains(response, "0000127")
        self.assertContains(response, "external.xlsx")
        self.assertContains(response, "Worksheet Sheet")
        self.assertContains(response, "2026-11-01 – 2026-11-30")

    def test_reconciliation_flags_invalid_cells_instead_of_comparing_their_values(self):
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

    def test_reconciliation_template_and_input_validation(self):
        response = self.client.get(reverse("reconcile-template"))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        sheet = workbook["Invoices"]
        self.assertEqual(tuple(cell.value for cell in sheet[1]), (
            "Seller tax code", "Invoice symbol", "Invoice number", "Invoice date", "Currency", "Total"
        ))
        self.assertEqual(sheet.column_dimensions["A"].number_format, "@")
        response = self.compare(start="2026-12-01")
        self.assertContains(response, "Choose an end date on or after the start date.")
        response = self.client.post(reverse("reconcile"), {
            "start": "2026-11-01", "end": "2026-11-30",
            "workbook": SimpleUploadedFile("corrupt.xlsx", b"not a workbook"),
        })
        self.assertContains(response, "Excel could not read this workbook.")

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
