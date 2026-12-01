from django.test import Client
from django.urls import reverse

from ..models import Document, Export, Membership, UploadBatch
from .base import RegisterTestCase
from .fixtures import SAMPLE


class ImportCleanupTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for owner in (cls.user, cls.outsider):
            owner.membership.role = Membership.Role.OWNER
            owner.membership.save(update_fields=["role"])

    def test_delete_document_excludes_old_batch_rows_and_allows_reimport(self):
        _, batch = self.upload_batch(("wrong.xml", SAMPLE))
        document = batch.items.get().document
        delete_url = reverse("delete-document", args=[document.pk])
        first_preview = self.client.get(delete_url)
        self.assertContains(first_preview, "wrong.xml")
        self.assertContains(first_preview, reverse("batch", args=[batch.pk]))
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

        _, second_batch = self.upload_batch(("same.xml", SAMPLE))
        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        original_excel = b"".join(exported.streaming_content)
        saved_export = Export.objects.get(batch=batch)
        stale = self.client.post(delete_url, {"confirm": "on", "batches": [str(batch.pk)]})
        self.assertContains(stale, "The batches using this document changed.")
        self.assertContains(stale, reverse("batch", args=[second_batch.pk]))
        self.assertContains(stale, "Included in calculations", count=2)
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
        doc_details = self.client.get(reverse("review", args=[document.pk]))
        self.assertContains(doc_details, reverse("batch", args=[batch.pk]))
        self.assertContains(doc_details, reverse("batch", args=[second_batch.pk]))
        unconfirmed = self.client.post(delete_url)
        self.assertContains(unconfirmed, "Confirm the deletion before continuing.")
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())

        deleted = self.client.post(delete_url, {
            "confirm": "on", "batches": [str(second_batch.pk), str(batch.pk)],
        }, follow=True)
        self.assertContains(deleted, "Document deleted.")
        self.assertNotContains(deleted, "wrong.xml")
        tombstone = Document.all_objects.get(pk=document.pk)
        self.assertEqual(tombstone.deleted_by, self.user)
        self.assertIsNotNone(tombstone.deleted_at)
        self.assertEqual(self.client.get(reverse("original", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("review", args=[document.pk])).status_code, 404)
        self.assertEqual(self.client.post(delete_url, {"confirm": "on"}).status_code, 404)
        for affected in (batch, second_batch):
            page = self.client.get(reverse("batch", args=[affected.pk]))
            self.assertContains(page, "This document was deleted from the workspace.")
            self.assertEqual(page.context["included_count"], 0)
        retained_excel = self.client.get(reverse("download-export", args=[saved_export.pk]))
        self.assertEqual(b"".join(retained_excel.streaming_content), original_excel)
        _, imported = self.upload_batch(("corrected-name.xml", SAMPLE))
        replacement = imported.items.get().document
        self.assertNotEqual(replacement.pk, document.pk)
        self.assertEqual(replacement.status, Document.Status.READY)

    def test_delete_batch_can_remove_unshared_documents_and_preserve_saved_excel(self):
        _, batch = self.upload_batch(("shared.xml", SAMPLE), ("bad.xml", b"<broken"))
        _, second_batch = self.upload_batch(("other-name.xml", SAMPLE))
        saved = self.client.post(reverse("batch-export", args=[batch.pk]), {"allow_partial": "yes"})
        workbook = b"".join(saved.streaming_content)
        export = Export.objects.get(batch=batch)
        shared, exclusive = [item.document for item in batch.items.all()]
        delete_url = reverse("delete-batch", args=[batch.pk])
        confirm = self.client.get(delete_url)
        self.assertContains(confirm, "bad.xml")
        self.assertNotContains(confirm, "shared.xml")
        response = self.client.post(delete_url, {
            "confirm": "on", "delete_documents": "on", "documents": [str(shared.pk), str(exclusive.pk)],
        })
        self.assertContains(response, "The documents linked to this batch changed.")
        self.assertTrue(UploadBatch.objects.filter(pk=batch.pk).exists())

        deleted = self.client.post(delete_url, {
            "confirm": "on", "delete_documents": "on", "documents": [str(exclusive.pk)],
        }, follow=True)
        self.assertContains(deleted, "Batch deleted.")
        self.assertNotContains(deleted, reverse("batch", args=[batch.pk]))
        self.assertEqual(self.client.get(reverse("batch", args=[batch.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("batch-export", args=[batch.pk])).status_code, 404)
        self.assertFalse(Document.objects.filter(pk=exclusive.pk).exists())
        self.assertTrue(Document.objects.filter(pk=shared.pk).exists())
        self.assertEqual(self.client.get(reverse("batch", args=[second_batch.pk])).context["included_count"], 1)
        retained = self.client.get(reverse("download-export", args=[export.pk]))
        self.assertEqual(b"".join(retained.streaming_content), workbook)

    def test_delete_export_and_batch_are_independent_and_restricted_to_workspace_owner(self):
        _, batch = self.upload_batch(("invoice.xml", SAMPLE))
        document = batch.items.get().document
        exported = self.client.post(reverse("batch-export", args=[batch.pk]))
        exported.close()
        export = Export.objects.get(batch=batch)
        routes = [reverse(name, args=[record.pk]) for name, record in (
            ("delete-document", document), ("delete-batch", batch), ("delete-export", export),
        )]
        blocked = Client(enforce_csrf_checks=True)
        blocked.force_login(self.user)
        other_company = Client()
        other_company.force_login(self.outsider)
        processor = Client()
        processor.force_login(self.reviewer)
        for url in routes:
            self.assertEqual(blocked.post(url, {"confirm": "on"}).status_code, 403)
            self.assertEqual(other_company.post(url, {"confirm": "on"}).status_code, 404)
            self.assertEqual(processor.post(url, {"confirm": "on"}).status_code, 403)
        self.assertNotContains(processor.get(reverse("history")), "Delete batch")
        self.assertNotContains(processor.get(reverse("documents")), "Delete document")

        deleted = self.client.post(routes[2], {"confirm": "on"}, follow=True)
        self.assertContains(deleted, "Excel export deleted.")
        self.assertEqual(self.client.get(reverse("download-export", args=[export.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("batch", args=[batch.pk])).status_code, 200)
        self.client.post(routes[1], {"confirm": "on"})
        self.assertTrue(Document.objects.filter(pk=document.pk).exists())
