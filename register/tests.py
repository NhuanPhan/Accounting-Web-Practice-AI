from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from .invoices import HEADER_LABELS, LINE_LABELS
from .models import Company, Document, Export, Invitation, Membership, Review, UploadBatch

SAMPLE = (Path(__file__).resolve().parent.parent / "samples" / "example-invoice.xml").read_bytes()


def sample_pdf(text=None):
    text = text if text is not None else [
        "Invoice number: 0000456", "Invoice symbol: C26DEMO", "Invoice date: 2026-11-25",
        "Seller tax code: 0000000001", "Seller name: Demo Supplier", "Currency: VND",
        "Subtotal: 100000", "Tax amount: 10000", "Total: 110000",
        "Item: Transport | trip | 2 | 50000 | 100000 | 10%",
    ]
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(("BT /F1 12 Tf 48 750 Td 18 TL " + " T* ".join(f"({line}) Tj" for line in text) + " ET").encode())
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def sample_xlsx():
    workbook = Workbook()
    header = workbook.active
    header.title = "Invoices"
    header.append(list(HEADER_LABELS.values()))
    header.append(["0000789", "C26DEMO", "2026-11-25", "0000000001", "Demo Supplier", "", "",
                   "VND", 100000, 10000, 110000])
    lines = workbook.create_sheet("Line items")
    lines.append(list(LINE_LABELS.values()))
    lines.append(["Transport", "trip", 2, 50000, 100000, "10%"])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class RegisterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = Company.objects.create(name="Example company")
        cls.user, cls.reviewer, cls.outsider = [
            get_user_model().objects.create_user(username=name, password="example-test-password")
            for name in ("uploader", "reviewer", "other")
        ]
        Membership.objects.create(user=cls.user, company=cls.company)
        Membership.objects.create(user=cls.reviewer, company=cls.company)
        Membership.objects.create(user=cls.outsider, company=Company.objects.create(name="Other company"))

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        media = override_settings(MEDIA_ROOT=directory.name)
        media.enable()
        self.addCleanup(media.disable)
        self.client.force_login(self.user)

    def upload(self, *pairs):
        response = self.client.post(reverse("import"), {"files": [
            SimpleUploadedFile(name, data) for name, data in pairs
        ]}, follow=True)
        self.assertEqual(response.status_code, 200)
        return response

    def review(self, document, revision=None, note="", action="approve", batch=None, **changes):
        current = document.current
        data = {**current["header"], **changes, "action": action, "note": note,
                "revision": document.revision if revision is None else revision,
                "lines-TOTAL_FORMS": str(len(current["lines"])),
                "lines-INITIAL_FORMS": str(len(current["lines"]))}
        for index, line in enumerate(current["lines"]):
            data.update({f"lines-{index}-{key}": value for key, value in line.items()})
        url = (reverse("batch-review", args=[batch.pk, document.pk]) if batch
               else reverse("review", args=[document.pk]))
        return self.client.post(url, data, follow=True)

    def upload_batch(self, *pairs):
        response = self.client.post(reverse("import-batch"), {"files": [
            SimpleUploadedFile(name, data) for name, data in pairs
        ]}, follow=True)
        self.assertEqual(response.status_code, 200)
        return response, response.context["batch"]

    def test_utilities_respects_access_and_updates_the_browser_language(self):
        url = reverse("utilities")
        self.assertRedirects(Client().get(url), reverse("login") + "?next=" + url)
        self.assertContains(self.client.get(url), "User guide")

        changed = self.client.post(reverse("set_language"), {"language": "vi", "next": url}, follow=True)
        self.assertEqual(changed.headers["Content-Language"], "vi")
        self.assertContains(changed, "Hướng dẫn sử dụng")
        self.assertContains(self.client.get(reverse("documents")), "Tệp hóa đơn")

        response, batch = self.upload_batch(("sample.xml", SAMPLE))
        self.assertContains(response, "Sẵn sàng")
        review = self.client.get(reverse("batch-review", args=[batch.pk, batch.items.get().document_id]))
        self.assertContains(review, "Số hóa đơn")
        self.assertContains(review, 'value="2026-11-25"')
        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(exported.streaming_content)))
        self.assertEqual(workbook["Invoices"]["B1"].value, "Invoice number")

        membership = self.user.membership
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        guide = self.client.get(url)
        self.assertContains(guide, "Vai trò người xem")
        self.assertNotContains(guide, reverse("invoice-template"))

        changed = self.client.post(reverse("set_language"), {"language": "en", "next": url}, follow=True)
        self.assertEqual(changed.headers["Content-Language"], "en")
        self.assertContains(changed, "User guide")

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
            ("ok.xml", "Yes"), ("copy.xml", "No"), ("broken.xml", "No"), ("unsupported.csv", "No"),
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
        history = self.client.get(reverse("history"))
        self.assertContains(history, reverse("download-export", args=[export.pk]))
        reply = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(reply.streaming_content), output)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("download-export", args=[export.pk])).status_code, 404)

    def test_downloadable_pdf_example_imports_and_exports(self):
        sample = Path(__file__).resolve().parent / "static" / "register" / "smartledger-invoice-example.pdf"
        self.assertContains(self.client.get(reverse("register")), sample.name)
        page, batch = self.upload_batch((sample.name, sample.read_bytes()))
        self.assertEqual((page.context["included_count"], page.context["excluded_count"]), (1, 0))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook["Invoices"]["B2"].value, "0000842")
        self.assertEqual(list(workbook["Summary"].values)[1], ("VND", 1, 275000))

    def test_owner_calculation_settings_apply_to_preview_and_snapshot(self):
        membership = self.user.membership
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
        self.assertEqual(Export.objects.get().calculation_options,
                         {"group_by_supplier": True, "include_source_tax": True})

    def test_calculation_pages_format_currency_without_losing_precision(self):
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

    def test_calculations_group_suppliers_and_keep_xml_tax_separate_from_line_amounts(self):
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

    def test_purchase_cost_allocation_keeps_the_invoice_and_archived_export_separate(self):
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

        membership = self.user.membership
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        self.assertContains(self.client.get(url), "CT-01")
        self.assertEqual(self.client.post(url, data).status_code, 403)

    def test_registration_roles_and_profile(self):
        self.client.logout()
        password = "secure-test-password-2026"
        account = {"username": "new-owner", "password1": password, "password2": password, "workspace": "New company"}
        self.assertRedirects(self.client.post(reverse("sign-up"), account), reverse("register"))
        owner = get_user_model().objects.get(username="new-owner")
        self.assertEqual(owner.membership.role, Membership.Role.OWNER)
        self.assertContains(self.client.post(reverse("profile"), {
            "action": "details", "first_name": "Demo", "email": "demo@example.com",
        }, follow=True), "Profile updated.")
        invite_page = self.client.post(reverse("people"), {"role": "viewer"})
        code = invite_page.context["code"]
        self.assertTrue(code)
        self.client.logout()
        account.update({"username": "new-viewer", "invite": code, "workspace": ""})
        self.assertRedirects(self.client.post(reverse("sign-up"), account), reverse("register"))
        member = get_user_model().objects.get(username="new-viewer").membership
        self.assertEqual(member.company, owner.membership.company)
        self.assertNotContains(self.client.get(reverse("register")), reverse("import-batch"))
        self.assertEqual(self.client.post(reverse("import-batch")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reconcile")).status_code, 403)
        self.assertEqual(self.client.get(reverse("people")).status_code, 403)
        self.client.logout()
        account["username"] = "cannot-redeem"
        self.assertContains(self.client.post(reverse("sign-up"), account), "invitation is unavailable")
        self.client.force_login(owner)
        self.assertRedirects(self.client.post(reverse("change-role", args=[member.pk]), {"role": "processor"}),
                             reverse("people"))
        member.refresh_from_db()
        self.assertEqual(member.role, Membership.Role.PROCESSOR)

    def test_invoice_template_formats_identifiers_and_large_requests_are_rejected(self):
        response = self.client.get(reverse("invoice-template"))
        sheet = load_workbook(BytesIO(b"".join(response.streaming_content)))["Invoices"]
        self.assertEqual(sheet.column_dimensions["B"].number_format, "@")
        response = self.client.generic("POST", reverse("import-batch"), b"", CONTENT_LENGTH=str(43 * 1024 * 1024))
        self.assertEqual(response.status_code, 413)

    def test_password_change_validates_the_current_password_and_keeps_the_session(self):
        new_password = "new-test-password-2026"
        data = {"action": "password", "old_password": "incorrect",
                "new_password1": new_password, "new_password2": new_password}
        invalid = self.client.post(reverse("profile"), data)
        self.assertIn("old_password", invalid.context["password"].errors)
        data["old_password"] = "example-test-password"
        changed = self.client.post(reverse("profile"), data, follow=True)
        self.assertContains(changed, "Password updated.")
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username=self.user.username, password=data["old_password"]))
        self.assertTrue(self.client.login(username=self.user.username, password=new_password))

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

    def test_document_filters_combine_search_status_and_inclusive_dates(self):
        later = SAMPLE.replace(b"0000123", b"0000124").replace(b"2026-11-25", b"2026-11-26")
        self.upload_batch(("vendor-first.xml", SAMPLE), ("vendor-later.xml", later), ("bad.xml", b"<HDon>"))
        result = self.client.get(reverse("documents"), {
            "q": "vendor", "status": "ready", "from": "2026-11-25", "to": "2026-11-25",
        })
        self.assertEqual([doc.filename for doc in result.context["page"]], ["vendor-first.xml"])
        self.assertContains(self.client.get(reverse("documents"), {"from": "wrong-date"}), "Enter filter dates")

    def test_expired_invitation_does_not_create_a_user(self):
        invite = "synthetic-expired-invitation"
        expired = Invitation.objects.create(
            company=self.company, role=Membership.Role.VIEWER,
            code_hash=sha256(invite.encode()).hexdigest(), expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.client.logout()
        response = self.client.post(reverse("sign-up"), {
            "username": "expired-invite-user", "password1": "example-test-password",
            "password2": "example-test-password", "invite": invite,
        })
        self.assertContains(response, "invitation is unavailable or has expired")
        self.assertFalse(get_user_model().objects.filter(username="expired-invite-user").exists())
        expired.refresh_from_db()
        self.assertIsNone(expired.used_at)

    def test_viewer_can_download_existing_export_but_cannot_create_or_edit(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        original_export = b"".join(response.streaming_content)
        export = Export.objects.get(batch=batch)
        invoice = Document.objects.get()
        membership = self.reviewer.membership
        membership.role = Membership.Role.VIEWER
        membership.save(update_fields=["role"])
        self.client.force_login(self.reviewer)
        saved = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(saved.streaming_content), original_export)
        self.assertEqual(self.client.post(reverse("batch-export", args=[batch.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("batch-review", args=[batch.pk, invoice.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("calculation-settings")).status_code, 403)
        self.assertEqual(Export.objects.count(), 1)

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

    def test_missing_source_tax_stays_blank_in_grouped_export(self):
        self.company.include_source_tax = True
        self.company.save(update_fields=["include_source_tax"])
        without_tax = SAMPLE.replace(b"0000123", b"0000124").replace(b"<TgTThue>10000</TgTThue>", b"")
        _, batch = self.upload_batch(("normal.xml", SAMPLE), ("tax-blank.xml", without_tax))
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        output = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(list(output["Summary"].values)[1], ("VND", 2, 220000, 200000, None))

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
        self.assertEqual(workbook.sheetnames, ["Invoices", "Line items"])
        self.assertEqual(workbook["Invoices"]["B2"].value, "0000123")
        self.assertEqual(workbook["Invoices"]["F2"].value, "=1+1")
        self.assertEqual(workbook["Invoices"]["F2"].data_type, "s")
        self.assertEqual(workbook["Invoices"]["L2"].value, 110000)
        self.assertEqual(workbook["Line items"]["H2"].value, 100000)
        self.assertEqual(Export.objects.get().documents, [{"id": str(document.id), "revision": 1}])

    def test_batch_reports_individual_failures_and_repeat_uploads(self):
        response = self.upload(
            ("first.xml", SAMPLE), ("same.xml", SAMPLE), ("unreadable.xml", b"<HDon>"),
            ("different.xml", b"<Unknown/>"), ("doctype.xml", b"<!DOCTYPE HDon><HDon/>"),
        )
        self.assertContains(response, "Skipped 1 file(s)")
        self.assertEqual(sorted(Document.objects.values_list("status", flat=True)),
                         ["invalid", "invalid", "review", "unsupported"])

    def test_an_envelope_containing_multiple_invoices_needs_review_as_unsupported(self):
        invoice = SAMPLE.split(b"\n", 1)[1]
        self.upload(("bundle.xml", b"<Envelope><DLieu>" + invoice * 2 + b"</DLieu></Envelope>"))
        self.assertEqual(Document.objects.get().status, Document.Status.UNSUPPORTED)

    def test_review_requires_acknowledging_an_amount_difference(self):
        self.upload(("mismatch.xml", SAMPLE.replace(b"110000", b"110001")))
        document = Document.objects.get()
        response = self.review(document)
        self.assertContains(response, "Subtotal plus tax differs")
        self.assertContains(response, "Describe your correction")
        self.assertContains(self.review(document, note="Confirmed source total"), "Invoice approved.")

    def test_duplicate_invoice_is_flagged_and_only_one_can_be_approved(self):
        self.upload(("a.xml", SAMPLE), ("b.xml", SAMPLE + b"\n"))
        first = Document.objects.get(filename="a.xml")
        second = Document.objects.get(filename="b.xml")
        self.assertContains(self.client.get(reverse("review", args=[first.pk])), "Possible duplicate")
        self.assertContains(self.review(first), "Invoice approved.")
        self.assertContains(self.review(second), "is already approved")
        self.assertEqual(Document.objects.filter(status=Document.Status.APPROVED).count(), 1)

    def test_stale_review_cannot_overwrite_newer_corrections(self):
        self.upload(("invoice.xml", SAMPLE))
        invoice = Document.objects.get()
        self.assertContains(self.review(invoice, action="save", note="Changed seller name",
                                        seller_name="Updated name"), "Corrections saved.")
        self.assertContains(self.review(invoice, note="An outdated page"), "changed while you were reviewing")
        self.assertEqual(Review.objects.count(), 1)

    def test_documents_and_exports_are_private_to_the_company(self):
        self.upload(("private.xml", SAMPLE))
        document = Document.objects.get()
        self.review(document)
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(reverse("register")), "private.xml")
        self.assertEqual(self.client.get(reverse("review", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("original", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("export")).status_code, 302)
        self.assertFalse(Export.objects.exists())

    def compare(self, *rows, start="2026-11-01", end="2026-11-30"):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Total", "Invoice date", "Seller tax code", "Currency", "Invoice symbol", "Invoice number"])
        for row in rows:
            sheet.append(row)
        output = BytesIO()
        workbook.save(output)
        return self.client.post(reverse("reconcile"), {
            "start": start, "end": end, "workbook": SimpleUploadedFile("external.xlsx", output.getvalue()),
        })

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

    def test_reconciliation_flags_invalid_cells_instead_of_comparing_their_values(self):
        self.upload(("private.xml", SAMPLE))
        self.review(Document.objects.get())
        response = self.compare(
            ("=110000", "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"),
            (110000, "2026-11-25", 1, "VND", "C26DEMO", "0000124"),
        )
        self.assertContains(response, "Workbook row needs correction")
        self.assertNotContains(response, "Missing from workbook")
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
