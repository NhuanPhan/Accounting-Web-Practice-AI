from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from register.models import Document, Export, Membership

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class ReportingTests(RegisterTestCase):
    def test_calculation_settings_apply_to_snapshot(self):
        membership = self.user.memberships.get()
        membership.role = Membership.Role.OWNER
        membership.save(update_fields=["role"])
        self.assertEqual(self.client.post(reverse("calculation-settings"), {
            "include_source_tax": "on", "group_by_supplier": "on",
        }).status_code, 302)
        page, batch = self.upload_batch(("invoice.xml", SAMPLE))
        self.assertContains(page, "<dt>Subtotal</dt>", html=True)
        self.assertContains(page, "<dd>100,000</dd>", html=True)
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        sheet = load_workbook(BytesIO(b"".join(response.streaming_content)))["Summary"]
        self.assertEqual(list(sheet.values)[1], ("VND", "0000000001", 1, 110000, 100000, 10000))
        options = Export.objects.get().calculation_options
        self.assertTrue(options["group_by_supplier"])
        self.assertTrue(options["include_source_tax"])
        self.assertEqual(options["purpose"], "reconciliation")

    def test_currency_display_preserves_precision(self):
        usd = (SAMPLE.replace(b"VND", b"USD").replace(b"<ThTien>100000", b"<ThTien>2199.10000000")
               .replace(b"<TgTCThue>100000", b"<TgTCThue>2199.10000000")
               .replace(b"<TgTThue>10000", b"<TgTThue>196.74000000").replace(b"110000", b"2395.84000000"))
        precise = (SAMPLE.replace(b"0000123", b"0000124").replace(b"<ThTien>100000", b"<ThTien>0.12345678")
                   .replace(b"<TgTCThue>100000", b"<TgTCThue>0.12345678")
                   .replace(b"<TgTThue>10000", b"<TgTThue>0").replace(b"110000", b"0.12345678"))
        _, batch = self.upload_batch(("usd.xml", usd), ("precise.xml", precise))
        url = reverse("batch-calculations", args=[batch.pk])
        for page in (self.client.get(url), self.client.get(url, {"view": "suppliers"})):
            self.assertContains(page, "2,395.84")
            self.assertContains(page, "2,199.10")
            self.assertContains(page, "0.12345678")
            self.assertNotContains(page, "2,199.10000000")
        localized = self.client.get(url, headers={"Accept-Language": "vi"})
        self.assertContains(localized, "2.395,84")
        self.assertContains(localized, "2.199,10")

    def test_supplier_totals_keep_source_tax_separate(self):
        def vat_row(rate, subtotal, tax):
            return (f"<LTSuat><TSuat>{rate}</TSuat><ThTien>{subtotal}</ThTien>"
                    f"<TThue>{tax}</TThue></LTSuat>").encode()

        line = SAMPLE[SAMPLE.index(b"<HHDVu>"):SAMPLE.index(b"</HHDVu>") + len(b"</HHDVu>")]
        second_line = line.replace(b"100000", b"50000").replace(b"10%", b"8%")
        mixed = SAMPLE.replace(b"</DSHHDVu>", second_line + b"</DSHHDVu>")
        mixed = mixed.replace(b"<TToan>", b"<TToan><THTTLTSuat>" +
                              vat_row("10%", 100000, 10000) + vat_row("8.0%", 50000, 4000) + b"</THTTLTSuat>")
        mixed = (mixed.replace(b"<TgTCThue>100000", b"<TgTCThue>150000")
                 .replace(b"<TgTThue>10000", b"<TgTThue>14000").replace(b"110000", b"164000"))
        unknown_tax = (SAMPLE.replace(b"0000123", b"0000124").replace(b"0000000001", b"0000000003")
                       .replace(b"VND", b"USD").replace(b"<TgTThue>10000</TgTThue>", b"")
                       .replace(b"<ThTien>100000", b"<ThTien>95000"))
        zero_tax = (SAMPLE.replace(b"0000123", b"0000125").replace(b"110000", b"100000")
                    .replace(b"<TgTThue>10000", b"<TgTThue>0").replace(b"10%", b"0%")
                    .replace(b"<TToan>", b"<TToan><THTTLTSuat>" + vat_row("0%", 100000, 0) + b"</THTTLTSuat>"))
        _, batch = self.upload_batch(("mixed-rates.xml", mixed), ("unknown-tax.xml", unknown_tax),
                                     ("zero-tax.xml", zero_tax))
        url = reverse("batch-calculations", args=[batch.pk])
        summary = self.client.get(url)
        self.assertContains(summary, "Batch totals")
        self.assertNotContains(summary, "VAT recorded by rate in XML")
        tax_report = self.client.get(url, {"view": "tax"})
        self.assertContains(tax_report, "VAT recorded by rate in XML")
        self.assertNotContains(tax_report, "Line amounts differ from the invoice subtotal")
        self.assertEqual(tax_report.context["included_count"], 3)
        flagged = self.client.get(url, {"view": "checks", "checks": "flagged"})
        self.assertContains(flagged, "Missing invoice subtotal or tax")
        self.assertContains(flagged, "Line amounts differ from the invoice subtotal")
        self.assertEqual([row["header"]["number"] for row in flagged.context["check_rows"]], ["0000124"])

        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(exported.streaming_content)))
        self.assertEqual([row[3:] for row in list(workbook["Suppliers"].values)[1:]], [
            (1, 100000, None, 110000), (2, 250000, 14000, 264000),
        ])
        self.assertEqual(list(workbook["Line tax rates"].values)[1:], [
            ("USD", "10%", 1, 95000), ("VND", "0%", 1, 100000), ("VND", "8%", 1, 50000), ("VND", "10%", 1, 100000),
        ])
        self.assertEqual(list(workbook["XML VAT"].values)[1:], [
            ("VND", "0%", 100000, 0), ("VND", "8%", 50000, 4000), ("VND", "10%", 100000, 10000),
        ])
        self.assertEqual(workbook["Invoice checks"]["K3"].value, -5000)
        self.assertIsNone(workbook["Invoice checks"]["L3"].value)

    def test_cost_allocation_preserves_source_and_export(self):
        line = SAMPLE[SAMPLE.index(b"<HHDVu>"):SAMPLE.index(b"</HHDVu>") + len(b"</HHDVu>")]
        second_line = line.replace(b"<ThTien>100000", b"<ThTien>200000").replace("chuyến".encode(), b"kg")
        raw = SAMPLE.replace(b"</DSHHDVu>", second_line + b"</DSHHDVu>")
        raw = (raw.replace(b"<TgTCThue>100000", b"<TgTCThue>300000")
               .replace(b"<TgTThue>10000", b"<TgTThue>30000").replace(b"110000", b"330000"))
        _, batch = self.upload_batch(("purchases.xml", raw))
        document = batch.items.get().document
        url = reverse("batch-review", args=[batch.pk, document.pk])
        data = {"action": "costing", "cost-target": "ct-01", "cost-category": "Vận chuyển",
                "cost-charge": "100001", "cost-method": "quantity", "cost-revision": document.revision}
        invalid = self.client.post(url, data)
        self.assertContains(invalid, "Quantity allocation requires the same unit")
        document.refresh_from_db()
        self.assertEqual(document.costing, {})
        self.assertFalse(document.reviews.exists())

        data["cost-method"] = "value"
        page = self.client.post(url, data, follow=True)
        self.assertContains(page, "Purchase cost saved.")
        document.refresh_from_db()
        self.assertEqual(document.status, Document.Status.READY)
        self.assertEqual(document.current["header"]["total"], "330000")
        self.assertEqual(document.costing["target"], "CT-01")
        self.assertEqual(document.reviews.get().snapshot, {"costing": document.costing})
        self.assertContains(self.client.post(url, {**data, "cost-charge": "1"}), "This invoice changed")

        report = self.client.get(reverse("batch-calculations", args=[batch.pk]), {"view": "costs"})
        self.assertContains(report, "CT-01")
        self.assertContains(report, "400,001")
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook["Invoices"]["L2"].value, 330000)
        self.assertEqual(workbook["Purchase costs"]["G1"].value, "Chi phí mua sau phân bổ")
        self.assertEqual(workbook["Cost allocations"]["F2"].value, "Theo thành tiền dòng hàng")
        self.assertEqual(list(workbook["Purchase costs"].values)[1], ("CT-01", "Vận chuyển", "VND", 1, 300000, 100001, 400001))
        self.assertEqual([row[8:11] for row in list(workbook["Cost allocations"].values)[1:]], [
            (100000, 33334, 133334), (200000, 66667, 266667),
        ])

        matching_units = second_line.replace(b"<DVTinh>kg", "<DVTinh>chuyến".encode()).replace(b"<SLuong>2", b"<SLuong>1")
        quantity_xml = raw.replace(second_line, matching_units).replace(b"0000123", b"0000128")
        _, quantity_batch = self.upload_batch(("quantity.xml", quantity_xml))
        quantity_doc = quantity_batch.items.get().document
        quantity_url = reverse("batch-review", args=[quantity_batch.pk, quantity_doc.pk])
        saved = self.client.post(quantity_url, {**data, "cost-method": "quantity", "cost-revision": quantity_doc.revision},
                                 follow=True)
        self.assertEqual([row["share"] for row in saved.context["purchase_cost"]["rows"]], [66667, 33334])

        membership = self.user.memberships.get()
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        self.assertContains(self.client.get(url), "CT-01")
        self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_export_preserves_blank_source_tax(self):
        self.company.include_source_tax = True
        self.company.save(update_fields=["include_source_tax"])
        without_tax = SAMPLE.replace(b"0000123", b"0000124").replace(b"<TgTThue>10000</TgTThue>", b"")
        _, batch = self.upload_batch(("normal.xml", SAMPLE), ("tax-blank.xml", without_tax))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        output = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(list(output["Summary"].values)[1], ("VND", 2, 220000, 200000, None))
