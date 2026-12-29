from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from register.batches.service import batch_file_count
from register.models import Document, Membership, UploadBatch
from register.models.workspace import WorkbookColumnMapping

from ..support.base import RegisterTestCase
from ..support.fixtures import sample_workbook_register


class WorkbookImportTests(RegisterTestCase):
    def submit(self, action, raw, **fields):
        return self.client.post(reverse("import-workbook"), {
            "action": action, "workbook": SimpleUploadedFile("register.xlsx", raw), **fields,
        })

    def preview(self, raw, **changes):
        layout = {"worksheet": "Purchase data", "header_row": 2}
        inspected = self.submit("inspect", raw, **layout)
        mapping = inspected.context["preview"].suggested_mapping
        self.assertNotIn("number", mapping)
        fields = {
            **layout, **{f"column_{key}": value for key, value in mapping.items()},
            "column_number": 4, "layout": inspected.context["layout"], **changes,
        }
        preview = self.submit("preview", raw, **fields)
        confirmation = preview.context["confirmation"] if "confirmation" in preview.context else ""
        return preview, {**fields, "confirmation": confirmation}

    def test_groups_rows_and_retains_one_original(self):
        raw = sample_workbook_register()
        preview, fields = self.preview(raw)
        self.assertContains(preview, "2 invoices grouped for import.")
        self.assertFalse(Document.objects.exists())
        self.assertFalse(UploadBatch.objects.exists())
        self.assertEqual(self.submit("confirm", raw, **fields).status_code, 302)
        self.assertFalse(WorkbookColumnMapping.objects.exists())
        batch = UploadBatch.objects.annotate(file_count=batch_file_count()).get()
        self.assertEqual((batch.file_count, batch.items.count()), (1, 2))
        first, second = Document.objects.order_by("invoice_number")
        self.assertEqual(first.invoice_number, "0000411")
        self.assertEqual(first.current["header"]["total"], "110000")
        self.assertEqual(first.current["lines"][1]["description"], "Labels")
        self.assertEqual(first.extracted["source_fields"]["header"]["number"]["path"], "'Purchase data'!D3")
        self.assertEqual(first.extracted["source_fields"]["lines"][1]["amount"]["path"], "'Purchase data'!M4")
        self.assertEqual(first.extracted["source_provenance"]["rows"], [3, 4])
        self.assertEqual(first.original.name, second.original.name)
        self.assertEqual(first.approval_state, Document.ApprovalState.DRAFT)
        original = self.client.get(reverse("original", args=[second.pk]))
        self.assertEqual(b"".join(original.streaming_content), raw)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("original", args=[second.pk])).status_code, 404)

    def test_repeat_confirmation_does_not_copy_documents(self):
        raw = sample_workbook_register()
        _, fields = self.preview(raw)
        self.assertEqual(self.submit("confirm", raw, **fields).status_code, 302)
        repeated = self.submit("confirm", raw, **fields)
        self.assertContains(self.client.get(repeated.url), "This workbook invoice is already in the workspace.", count=2)
        self.assertEqual(Document.objects.count(), 2)

    def test_checks_worksheet_layout_before_applying_existing_columns(self):
        preview, _ = self.preview(sample_workbook_register(), header_row=3)
        self.assertContains(preview, "The worksheet, header row or workbook changed.")
        self.assertNotIn("confirmation", preview.context)

    def test_shared_column_mapping_is_rejected(self):
        preview, _ = self.preview(sample_workbook_register(), column_number=2)
        self.assertContains(preview, "Map each source column to a single field.")
        self.assertNotIn("confirmation", preview.context)

    def test_conflicting_repeated_total_reports_source_cell(self):
        preview, _ = self.preview(sample_workbook_register(changes={"I4": 170000}))
        self.assertContains(preview, "I4: This invoice field differs across rows with the same invoice key.")
        self.assertNotIn("confirmation", preview.context)
        self.assertFalse(Document.objects.exists())

    def test_rejects_invalid_cells_before_import(self):
        raw = sample_workbook_register(changes={"D3": 411, "E3": "25-11-2026", "I3": "=1+2",
                                               "I5": "1.200,00"})
        preview, _ = self.preview(raw)
        for message in (
            "D3: Store this identifier as text", "E3: Use an Excel date or YYYY-MM-DD.",
            "I3: Paste a calculated value", "I5: Use a decimal in the selected format",
        ):
            self.assertContains(preview, message)
        self.assertNotIn("confirmation", preview.context)

    def test_confirmation_requires_unmodified_source_and_actor(self):
        raw = sample_workbook_register()
        _, fields = self.preview(raw)
        changed = sample_workbook_register(changes={"F5": "EUR"})
        self.assertContains(self.submit("confirm", changed, **fields), "The workbook or mapping changed")
        self.client.force_login(self.reviewer)
        self.assertContains(self.submit("confirm", raw, **fields), "The workbook or mapping changed")
        self.client.force_login(self.outsider)
        self.assertContains(self.submit("confirm", raw, **fields), "The workbook or mapping changed")
        self.assertFalse(Document.objects.exists())

    def test_viewer_cannot_preview_or_import_workbook(self):
        Membership.objects.filter(user=self.user).update(role=Membership.Role.VIEWER)
        self.assertEqual(self.client.get(reverse("import-workbook")).status_code, 403)
        response = self.submit("inspect", sample_workbook_register())
        self.assertEqual(response.status_code, 403)
        self.assertFalse(UploadBatch.objects.exists())

    def test_confirmed_mapping_is_reused_with_new_source_values(self):
        raw = sample_workbook_register()
        _, fields = self.preview(raw, numeric_style="comma")
        self.assertFalse(WorkbookColumnMapping.objects.exists())
        self.assertEqual(self.submit("confirm", raw, **fields, remember_mapping="1").status_code, 302)

        profile = WorkbookColumnMapping.objects.get()
        self.assertEqual(profile.company_id, self.user.memberships.get().company_id)
        self.assertEqual(profile.updated_by, self.user)
        self.assertEqual(profile.mapping["number"], 4)
        self.assertEqual(profile.numeric_style, "comma")
        changed = sample_workbook_register(changes={"D3": "0000991"})
        inspected = self.submit("inspect", changed, worksheet="Purchase data", header_row=2)
        self.assertTrue(inspected.context["has_saved_mapping"])
        self.assertEqual(inspected.context["numeric_style"], "comma")
        self.assertContains(inspected, "D3 · 0000991")
        self.assertNotIn("0000411", str(profile.mapping))

    def test_saved_mapping_is_isolated_by_company_and_heading_layout(self):
        raw = sample_workbook_register()
        _, fields = self.preview(raw)
        self.assertEqual(self.submit("confirm", raw, **fields, remember_mapping="1").status_code, 302)

        changed_headers = sample_workbook_register(changes={"D2": "Different internal reference"})
        inspected = self.submit("inspect", changed_headers, worksheet="Purchase data", header_row=2)
        self.assertFalse(inspected.context["has_saved_mapping"])
        self.assertTrue(inspected.context["unmapped_required"])

        self.client.force_login(self.outsider)
        inspected = self.submit("inspect", raw, worksheet="Purchase data", header_row=2)
        self.assertFalse(inspected.context["has_saved_mapping"])
        self.assertTrue(inspected.context["unmapped_required"])

    def test_invalid_confirmation_cannot_save_a_mapping(self):
        raw = sample_workbook_register()
        _, fields = self.preview(raw)
        changed = sample_workbook_register(changes={"F5": "EUR"})
        confirmation = self.submit("confirm", changed, **fields, remember_mapping="1")
        self.assertContains(confirmation, "The workbook or mapping changed")
        self.assertFalse(WorkbookColumnMapping.objects.exists())
        self.assertFalse(Document.objects.exists())
