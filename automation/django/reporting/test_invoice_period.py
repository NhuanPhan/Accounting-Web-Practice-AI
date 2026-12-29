from datetime import date
from hashlib import sha256
from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Export, Membership, Review
from register.models.documents import InvoiceRelationship

from ..support.base import RegisterTestCase


class InvoicePeriodTests(RegisterTestCase):
    period = {"start": "2026-11-01", "end": "2026-11-30"}

    def add_invoice(self, number, *, company=None, issued=date(2026, 11, 25), currency="VND", total="110000",
                    direction="purchase", state=Document.ApprovalState.CONFIRMED, seller="Đồng Tâm",
                    relationship=None):
        company = company or self.company
        header = {
            "date": issued.isoformat() if issued else "", "number": number, "symbol": "C26DEMO",
            "seller_tax_code": "0000000001", "seller_name": seller, "buyer_tax_code": "0000000002",
            "buyer_name": "Cửa hàng mẫu", "currency": currency, "total": total, "subtotal": "", "tax": "0",
        }
        source = {"header": header, "lines": []}
        if relationship:
            source["relationship"] = relationship
        document = Document.objects.create(
            company=company, filename=f"{number}.xml", digest=sha256(number.encode()).hexdigest(),
            invoice_number=number, invoice_symbol=header["symbol"], seller_name=seller,
            seller_tax_code=header["seller_tax_code"], invoice_date=issued, direction=direction,
            approval_state=state, status=Document.Status.APPROVED if state in Document.CONFIRMED_STATES
            else Document.Status.REVIEW, extracted=source,
        )
        if state in Document.CONFIRMED_STATES:
            Review.objects.create(document=document, actor=self.user, action=state, revision=document.revision,
                                  snapshot={**source, "direction": direction}, approved=True)
        return document

    def report(self, **params):
        return self.client.get(reverse("invoice-period"), {**self.period, **params})

    def workbook(self, response):
        self.assertEqual(response.status_code, 200)
        return load_workbook(BytesIO(b"".join(response.streaming_content)))

    def test_period_separates_directions_and_currencies(self):
        self.add_invoice("00001", issued=date(2026, 11, 1))
        self.add_invoice("00002", direction="sale", total="230000", issued=date(2026, 11, 30))
        self.add_invoice("00003", currency="USD", total="23.25")
        self.add_invoice("00004", issued=date(2026, 12, 1))
        self.add_invoice("00005", currency="usd", total="0.75")
        page = self.report()
        self.assertEqual([(row["direction"], row["currency"], row["total"])
                          for row in page.context["report"]["totals"]], [
            ("purchase", "USD", 24), ("purchase", "VND", 110000), ("sale", "VND", 230000),
        ])
        self.assertContains(page, "00001.xml")
        self.assertNotContains(page, "00004.xml")
        page = self.report(direction="purchase", currency="vnd", supplier="dong tam")
        self.assertEqual([row["document"].invoice_number for row in page.context["rows"]], ["00001"])
        page = self.report(currency="USD")
        self.assertEqual([row["document"].invoice_number for row in page.context["rows"]], ["00003", "00005"])

    def test_period_queue_excludes_draft_unclassified_and_related_records(self):
        self.add_invoice("draft", state=Document.ApprovalState.DRAFT)
        self.add_invoice("pending", state=Document.ApprovalState.PENDING)
        self.add_invoice("unclassified", direction="")
        self.add_invoice("replacement", relationship={"kind": "replacement", "related_number": "original"})
        self.add_invoice("undated", issued=None, state=Document.ApprovalState.DRAFT)
        self.add_invoice("original")
        page = self.report(view="review")
        self.assertContains(page, "These totals are preliminary.")
        data = page.context["report"]
        self.assertEqual([row["document"].invoice_number for row in data["included"]], ["original"])
        self.assertEqual(data["undated_count"], 1)
        self.assertEqual({row["document"].invoice_number: row["reason"] for row in data["exceptions"]}, {
            "draft": "Needs confirmation", "pending": "Awaiting approval",
            "unclassified": "Set the invoice direction before summarizing.",
            "replacement": "Review the relationship to the original invoice.", "undated": "Missing invoice date",
        })

    def test_report_reads_exact_current_approved_revision(self):
        invoice = self.add_invoice("00001")
        changed = {**invoice.current, "header": {**invoice.current["header"], "total": "999999"}}
        Document.objects.filter(pk=invoice.pk).update(reviewed=changed)
        self.assertEqual(self.report().context["report"]["totals"][0]["total"], 110000)
        Document.objects.filter(pk=invoice.pk).update(revision=1)
        self.assertEqual(self.report().context["report"]["totals"], [])

    def test_period_workbook_preserves_source_and_neutralizes_text_formulas(self):
        invoice = self.add_invoice("00001", seller="=1+1")
        self.add_invoice("00002", state=Document.ApprovalState.DRAFT)
        workbook = self.workbook(self.report(download="xlsx"))
        self.assertEqual(workbook.sheetnames, ["Tổng hợp kỳ", "Danh sách hóa đơn", "Cần rà soát"])
        self.assertEqual(workbook["Tổng hợp kỳ"]["I2"].value, 110000)
        self.assertIsNone(workbook["Tổng hợp kỳ"]["G2"].value)
        self.assertEqual(workbook["Tổng hợp kỳ"]["H2"].value, 0)
        sheet = workbook["Danh sách hóa đơn"]
        self.assertEqual(sheet["A2"].value, str(invoice.pk))
        self.assertEqual(sheet["F2"].value, "00001")
        self.assertEqual(sheet["G2"].value, "0000000001")
        self.assertEqual(sheet["H2"].value, "=1+1")
        self.assertEqual(sheet["H2"].data_type, "s")
        self.assertEqual(sheet["N2"].value, str(invoice.reviews.get().pk))
        self.assertEqual(workbook["Cần rà soát"]["C2"].value, "00002.xml")

    def test_period_and_download_are_company_scoped(self):
        self.add_invoice("local")
        self.add_invoice("foreign", company=self.outsider.memberships.get().company)
        self.assertNotContains(self.report(), "foreign.xml")
        sheet = self.workbook(self.report(download="xlsx"))["Danh sách hóa đơn"]
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet["C2"].value, "local.xml")
        Membership.objects.filter(user=self.user).update(role=Membership.Role.VIEWER)
        self.assertContains(self.report(), "local.xml")
        self.assertEqual(self.report(download="xlsx").status_code, 403)

    def test_bad_period_cannot_export(self):
        page = self.report(start="2026-12-01", download="xlsx")
        self.assertContains(page, "The end date must be on or after the start date.", status_code=400)

    def test_approved_purchase_export_uses_exact_period_and_approved_values(self):
        purchase = self.add_invoice("0000123")
        self.add_invoice("0000124", direction="sale")
        self.add_invoice("0000125", issued=date(2026, 12, 1))
        self.add_invoice("0000126", company=self.outsider.memberships.get().company)
        self.add_invoice("0000127", state=Document.ApprovalState.DRAFT)
        Document.objects.filter(pk=purchase.pk).update(
            reviewed={**purchase.current, "header": {**purchase.current["header"], "total": "999999"}},
        )

        workbook = self.workbook(self.client.post(reverse("export"), self.period))
        saved = Export.objects.get()
        self.assertEqual(saved.calculation_options["invoice_date_from"], self.period["start"])
        self.assertEqual(saved.calculation_options["invoice_date_to"], self.period["end"])
        self.assertEqual([(row["number"], row["total"]) for row in saved.documents], [("0000123", "110000")])
        self.assertEqual(workbook["Invoices"]["L2"].value, 110000)
        self.assertEqual(workbook["Invoices"].max_row, 2)
        comparison = self.client.get(reverse("reconcile"), {"export": saved.pk})
        self.assertEqual(comparison.context["period"]["start"], date(2026, 11, 1))
        self.assertEqual(comparison.context["period"]["end"], date(2026, 11, 30))

    def test_invalid_purchase_export_range_never_falls_back_to_all_invoices(self):
        self.add_invoice("0000123")
        for period in ({"start": "2026-11-01"}, {"start": "2026-12-01", "end": "2026-11-30"}):
            with self.subTest(period=period):
                response = self.client.post(reverse("export"), period, follow=True)
                self.assertContains(response, "Choose a valid invoice date range before exporting.")
                self.assertFalse(Export.objects.exists())

    def test_replacement_updates_live_totals_and_new_export_but_preserves_history(self):
        first = self.add_invoice("0000123", total="110000")
        self.add_invoice("0000842", total="275000")
        self.add_invoice("0000411", total="110000")
        self.add_invoice("0000412", total="220000", direction="sale")
        self.assertEqual(self.report().context["report"]["totals"][0]["total"], 495000)
        self.workbook(self.client.post(reverse("export"), self.period))
        before = Export.objects.get()
        replacement = self.add_invoice("0000124", total="132000", issued=date(2026, 11, 26), relationship={
            "kind": "replacement", "related_number": "0000123", "related_symbol": "C26DEMO",
            "related_date": "2026-11-25",
        })
        decision = InvoiceRelationship.objects.create(
            original_review=first.reviews.get(), related_review=replacement.reviews.get(),
            kind=InvoiceRelationship.Kind.REPLACEMENT, actor=self.user, note="Verified with source XML",
        )
        report = self.report().context["report"]
        self.assertEqual([row["total"] for row in report["totals"]], [517000, 220000])
        self.assertFalse(report["has_related_exceptions"])
        original_date = self.report(end="2026-11-25").context["report"]
        self.assertEqual([row["total"] for row in original_date["totals"]], [385000, 220000])
        workbook = self.workbook(self.client.post(reverse("export"), self.period))
        after = Export.objects.exclude(pk=before.pk).get()
        self.assertEqual({row["number"] for row in before.documents}, {"0000123", "0000842", "0000411"})
        self.assertEqual({row["number"] for row in after.documents}, {"0000124", "0000842", "0000411"})
        related = next(row for row in after.documents if row["number"] == "0000124")
        self.assertEqual(related["relationship"]["id"], decision.pk)
        self.assertIn(str(first.pk), [cell.value for cell in workbook["Thông tin xuất"]["F"]])
        live = self.client.get(reverse("reconcile"), self.period)
        self.assertEqual({row.invoice_number for row in live.context["period"]["invoices"]},
                         {"0000124", "0000842", "0000411"})

        Document.objects.filter(pk=replacement.pk).update(revision=replacement.revision + 1)
        report = self.report().context["report"]
        self.assertEqual([row["total"] for row in report["totals"]], [495000, 220000])
        self.assertTrue(report["has_related_exceptions"])

    def test_signed_adjustment_is_included_once_and_keeps_original(self):
        original = self.add_invoice("original", total="110000")
        decreased = self.add_invoice("decreased", total="-22000", relationship={
            "kind": "adjustment", "related_number": original.invoice_number,
        })
        InvoiceRelationship.objects.create(
            original_review=original.reviews.get(), related_review=decreased.reviews.get(),
            kind=InvoiceRelationship.Kind.ADJUSTMENT, actor=self.user, note="Approved decrease",
        )
        totals = self.report().context["report"]["totals"][0]
        self.assertEqual((totals["total"], totals["count"]), (88000, 2))
