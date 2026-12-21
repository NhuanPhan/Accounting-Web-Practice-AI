from copy import deepcopy
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from register.models import Document, Export, Review

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class ExportVersionTests(RegisterTestCase):
    def mark_confirmed(self, document, revision):
        document.status = Document.Status.APPROVED
        document.approval_state = Document.ApprovalState.CONFIRMED
        document.save(update_fields=["status", "approval_state"])
        return Review.objects.create(
            document=document, actor=self.user, action=Review.Action.CONFIRMED,
            revision=revision, approved=True, snapshot=document.current,
        )

    def comparison(self, record, total):
        workbook = Workbook()
        workbook.active.append(["Total", "Invoice date", "Seller tax code", "Currency", "Invoice symbol", "Invoice number"])
        workbook.active.append([total, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"])
        output = BytesIO()
        workbook.save(output)
        return self.client.post(reverse("reconcile"), {
            "export": record.pk,
            "start": "1999-01-01", "end": "1999-01-02",
            "workbook": SimpleUploadedFile("external.xlsx", output.getvalue()),
        }, follow=True)

    def test_batch_workbook_is_labeled_for_reconciliation(self):
        page, batch = self.upload_batch(("invoice.xml", SAMPLE))
        self.assertContains(page, "may include invoices awaiting confirmation")
        response = self.client.post(reverse("batch-export", args=[batch.pk]))
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(workbook.active["B1"].value, "Excel đối soát")
        self.assertIn("-reconciliation.xlsx", response.headers["Content-Disposition"])
        self.assertEqual(Export.objects.get().calculation_options["purpose"], "reconciliation")

    def test_approved_export_excludes_legacy_or_stale_decisions(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        document = batch.items.get().document
        document.status = Document.Status.APPROVED
        document.save(update_fields=["status"])
        export_url = reverse("export")
        self.assertRedirects(self.client.post(export_url), reverse("register"))
        previous_revision = document.revision
        document.revision += 1
        document.save(update_fields=["revision"])
        self.mark_confirmed(document, previous_revision)
        self.assertRedirects(self.client.post(export_url), reverse("register"))
        self.assertFalse(Export.objects.exists())

    def test_saved_export_preserves_versions_after_source_edit(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        document = batch.items.get().document
        decision = self.mark_confirmed(document, document.revision)
        response = self.client.post(reverse("export"))
        self.assertEqual(response.status_code, 200)
        original_bytes = b"".join(response.streaming_content)
        workbook = load_workbook(BytesIO(original_bytes))
        self.assertEqual(workbook.active["B1"].value, "Excel đã xác nhận nội bộ")
        self.assertIn("-confirmed.xlsx", response.headers["Content-Disposition"])
        record = Export.objects.get()
        self.assertEqual(record.documents[0]["decision_id"], decision.pk)
        self.assertEqual(record.documents[0]["revision"], document.revision)
        self.assertContains(self.client.get(reverse("history"), {"section": "exports"}), "Compare this export")

        edited = deepcopy(document.current)
        edited["header"]["total"] = "115000"
        Document.objects.filter(pk=document.pk).update(
            reviewed=edited, revision=document.revision + 1,
            approval_state=Document.ApprovalState.DRAFT, status=Document.Status.REVIEW,
        )
        page = self.client.get(reverse("reconcile"), {"export": record.pk})
        self.assertContains(page, "Saved Excel export")
        self.assertEqual(page.context["period"]["invoices"][0]["revision"], document.revision)
        comparison = self.comparison(record, 115000)
        self.assertContains(comparison, "Excel minus SmartLedger · 5,000 VND")
        self.assertContains(comparison, f'{reverse("review", args=[document.pk])}#review-{decision.pk}')
        result = comparison.context["result"]
        self.assertEqual(result["source_export_id"], record.pk)
        exception = result["exceptions"][0]
        self.assertEqual(exception["reasons"], ["Total differs"])
        self.assertEqual((exception["invoice"]["total"], exception["workbook"]["total"]), ("110000", "115000"))
        saved = self.client.get(reverse("download-export", args=[record.pk]))
        self.assertEqual(b"".join(saved.streaming_content), original_bytes)

    def test_other_company_cannot_compare_export(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        self.client.post(reverse("batch-export", args=[batch.pk])).close()
        record = Export.objects.get()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("reconcile"), {"export": record.pk}).status_code, 404)
        self.assertEqual(self.comparison(record, 110000).status_code, 404)
