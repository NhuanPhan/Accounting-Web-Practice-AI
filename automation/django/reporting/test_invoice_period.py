from datetime import date
from hashlib import sha256
from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Membership, Review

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
        self.add_invoice("foreign", company=self.outsider.membership.company)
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
