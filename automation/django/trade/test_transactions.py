from datetime import date
from decimal import Decimal
from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Membership, Review
from register.models.trade import BusinessTransaction, CatalogItem, ExpenseCategory, Partner

from ..support.base import RegisterTestCase


class TradeTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.supplier = Partner.objects.create(company=cls.company, code="SUP-1", name="Supplier One",
                                              is_supplier=True, tax_identifier="0000000001")
        cls.customer = Partner.objects.create(company=cls.company, code="CUS-1", name="=Customer One",
                                              is_customer=True)
        cls.service = CatalogItem.objects.create(company=cls.company, code="SVC-1", name="Consulting", unit="hour")
        cls.category = ExpenseCategory.objects.create(company=cls.company, code="EXP-1", name="External services")
        cls.foreign_partner = Partner.objects.create(company=cls.outsider.memberships.get().company,
                                                      code="F-1", name="Outside", is_supplier=True, is_customer=True)

    def source(self, number="0000123", **changes):
        header = {"date": "2026-11-25", "seller_tax_code": "0000000001", "currency": "VND",
                  "symbol": "C26DEMO", "number": number, "subtotal": "100000", "tax": "10000", "total": "110000"}
        document = Document.objects.create(
            company=self.company, filename="invoice.xml", digest=f"source-{number}", invoice_number=number,
            invoice_symbol="C26DEMO", invoice_date=date(2026, 11, 25), seller_tax_code="0000000001",
            seller_name="Supplier One", direction=Document.Direction.PURCHASE,
            status=Document.Status.APPROVED, approval_state=Document.ApprovalState.CONFIRMED,
        )
        return Review.objects.create(document=document, actor=self.user, approved=True, revision=0,
                                     action=Review.Action.CONFIRMED,
                                     snapshot={"direction": "purchase", "header": {**header, **changes}})

    def purchase(self, source, reference="BUY-1", **changes):
        values = {"source_review": source.pk, "partner": self.supplier.pk,
                  "expense_category": self.category.pk, "reference": reference}
        return self.client.post(reverse("trade-create", args=["purchase"]), {**values, **changes})

    def sale(self, reference="SALE-1", **changes):
        values = {
            "reference": reference, "partner": self.customer.pk, "product": self.service.pk, "issued_on": "2026-11-26",
            "quantity": "2.5", "unit_price": "1001", "tax_rate": "10",
        }
        return self.client.post(reverse("trade-create", args=["sale"]), {**values, **changes})

    def transition(self, document, action, **changes):
        return self.client.post(reverse("trade-transition", args=[document.pk]), {"action": action, **changes})

    def test_purchase_uses_approved_snapshot_and_rejects_duplicate_source(self):
        source = self.source()
        Document.objects.filter(pk=source.document_id).update(reviewed={"header": {"total": "999999"}})
        self.assertEqual(self.purchase(source).status_code, 302)
        record = BusinessTransaction.objects.get()
        self.assertEqual((record.total, record.source_review_id), (Decimal("110000"), source.pk))
        self.assertContains(self.purchase(source, reference="BUY-2"), "already uses this invoice")
        self.assertEqual(self.transition(record, "confirm").status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.status, BusinessTransaction.Status.APPROVED)
        self.assertEqual(list(record.events.order_by("pk").values_list("status", flat=True)), ["draft", "approved"])
        url = reverse("trade-detail", args=[record.pk])
        self.assertContains(self.client.get(url), f"{reverse('ledger-draft')}?source={record.pk}")
        Document.objects.filter(pk=source.document_id).update(revision=1)
        detail = self.client.get(url)
        self.assertContains(detail, "Source invoice changed. Review before posting.")
        self.assertNotContains(detail, "Prepare ledger entry")

    def test_reimported_invoice_cannot_create_another_approved_purchase(self):
        source = self.source()
        self.assertEqual(self.purchase(source).status_code, 302)
        approved = BusinessTransaction.objects.get()
        self.assertEqual(self.transition(approved, "confirm").status_code, 302)
        Membership.objects.filter(user=self.user, company=self.company).update(role=Membership.Role.OWNER)
        removal = self.client.post(reverse("delete-document", args=[source.document_id]), {"confirm": True})
        self.assertEqual(removal.status_code, 302)
        reimported = self.source(symbol="c26demo")
        self.assertNotEqual(source.document_id, reimported.document_id)
        self.assertContains(self.purchase(reimported, reference="DUP-1"), "already uses this invoice")
        self.assertEqual(BusinessTransaction.objects.count(), 1)
        other = self.source(number="0000124")
        self.assertEqual(self.purchase(other, reference="BUY-2").status_code, 302)
        approved.refresh_from_db()
        self.assertEqual((approved.total, approved.source_review_id), (Decimal("110000"), source.pk))

    def test_purchase_blocks_incomplete_amounts_or_wrong_supplier(self):
        source = self.source(tax="")
        self.assertContains(self.purchase(source), "The source must include subtotal, tax and total.")
        self.supplier.tax_identifier = "9999999999"
        self.supplier.save(update_fields=["tax_identifier"])
        self.assertContains(self.purchase(source), "tax identifier matches")
        self.assertFalse(BusinessTransaction.objects.exists())

    def test_source_change_prevents_confirming_purchase(self):
        source = self.source()
        self.assertEqual(self.purchase(source).status_code, 302)
        record = BusinessTransaction.objects.get()
        Document.objects.filter(pk=source.document_id).update(revision=1)
        self.assertContains(self.transition(record, "confirm"), "Choose a current approved purchase invoice")
        record.refresh_from_db()
        self.assertEqual(record.status, BusinessTransaction.Status.DRAFT)

    def test_sale_validates_amounts_and_rounds_in_vnd(self):
        self.assertContains(self.sale(tax_rate="101"), "less than or equal to")
        self.assertContains(self.sale(partner=self.foreign_partner.pk), "Select a valid choice")
        oversized = self.sale(quantity="100", unit_price="100000000000000")
        self.assertContains(oversized, "The amount exceeds the supported precision.")
        self.assertFalse(BusinessTransaction.objects.exists())
        self.assertEqual(self.sale().status_code, 302)
        item = BusinessTransaction.objects.get()
        self.assertEqual((item.subtotal, item.tax, item.total), (Decimal("2503"), Decimal("250"), Decimal("2753")))
        self.assertContains(self.sale("sale-1"), "This internal reference is already in use.")

    def test_two_step_approval_requires_a_different_owner(self):
        self.company.approval_mode = self.company.ApprovalMode.TWO_STEP
        self.company.save(update_fields=["approval_mode"])
        Membership.objects.filter(company=self.company).update(role=Membership.Role.OWNER)
        self.assertEqual(self.sale().status_code, 302)
        record = BusinessTransaction.objects.get()
        self.assertContains(self.transition(record, "confirm"), "This action is unavailable")
        self.assertEqual(self.transition(record, "submit").status_code, 302)
        self.assertContains(self.transition(record, "approve"), "This action is unavailable")
        self.client.force_login(self.reviewer)
        self.assertEqual(self.transition(record, "approve").status_code, 302)
        record.refresh_from_db()
        self.assertEqual((record.status, record.approved_by_id), ("approved", self.reviewer.pk))

    def test_export_uses_filtered_approved_snapshots_and_keeps_text_safe(self):
        self.assertEqual(self.sale().status_code, 302)
        record = BusinessTransaction.objects.get(reference="SALE-1")
        self.assertEqual(self.transition(record, "confirm").status_code, 302)
        self.assertEqual(self.sale(reference="SALE-DRAFT").status_code, 302)
        self.customer.name = "Changed catalog name"
        self.customer.save(update_fields=["name"])
        response = self.client.get(reverse("trade-export"), {"start": "2026-11-25", "end": "2026-11-27"})
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        sheet = workbook["Chứng từ nội bộ"]
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet["E2"].value, "=Customer One")
        self.assertEqual(sheet["E2"].data_type, "s")
        self.assertEqual(Decimal(str(sheet["I2"].value)), Decimal("2753"))
        outside = self.client.get(reverse("trade-export"), {"end": "2026-11-25"})
        self.assertRedirects(outside, reverse("trade-home"))

    def test_catalog_validates_role_code_and_company(self):
        url = reverse("trade-catalog", args=["partners"])
        self.assertContains(self.client.post(url, {"code": "NO-ROLE", "name": "Invalid"}),
                            "Select at least one partner role.")
        self.assertContains(self.client.post(url, {"code": "sup-1", "name": "Duplicate", "is_supplier": 1}),
                            "This catalog code is already in use.")
        self.assertContains(self.client.post(url, {
            "code": "SUP-2", "name": "Duplicate tax", "tax_identifier": "000-000-0001", "is_supplier": 1,
        }), "This tax identifier is already linked to a partner.")
        foreign = reverse("trade-catalog-edit", args=["partners", self.foreign_partner.pk])
        self.assertEqual(self.client.get(foreign).status_code, 404)

    def test_foreign_workspace_and_viewer_cannot_modify_transactions(self):
        self.assertEqual(self.sale().status_code, 302)
        record = BusinessTransaction.objects.get()
        detail = reverse("trade-detail", args=[record.pk])
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.transition(record, "confirm").status_code, 404)
        Membership.objects.filter(user=self.reviewer, company=self.company).update(role=Membership.Role.VIEWER)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.transition(record, "confirm").status_code, 403)
        self.assertEqual(self.client.get(reverse("trade-export")).status_code, 403)
