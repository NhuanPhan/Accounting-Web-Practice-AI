from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from register.models import Export, UploadBatch

from ..support.base import RegisterTestCase
from ..support.fixtures import SAMPLE


class ProcessingHistoryTests(RegisterTestCase):
    def test_accentless_search_matches_vietnamese(self):
        _, batch = self.upload_batch(("Đối chiếu tháng 11.xml", SAMPLE))
        documents = self.client.get(reverse("documents"), {"q": "nha cung cap mau"})
        self.assertContains(documents, "Đối chiếu tháng 11.xml")
        history = self.client.get(reverse("history"), {"q": "DOI CHIEU THANG"})
        self.assertEqual(list(history.context["batches"].object_list), [batch])
        no_match = self.client.get(reverse("documents"), {"q": "nha%cap"})
        self.assertNotContains(no_match, "Đối chiếu tháng 11.xml")

    def test_overview_shows_four_recent_batches(self):
        batches = [UploadBatch.objects.create(company=self.company, uploaded_by=self.user) for _ in range(5)]
        start = timezone.now() - timedelta(minutes=5)
        for offset, batch in enumerate(batches):
            UploadBatch.objects.filter(pk=batch.pk).update(created_at=start + timedelta(minutes=offset))
        UploadBatch.objects.create(company=self.outsider.memberships.get().company, uploaded_by=self.outsider)

        overview = self.client.get(reverse("register"))
        self.assertEqual(list(overview.context["recent_batches"]), list(reversed(batches[-4:])))
        self.assertContains(overview, '<details class="recent-uploads">')
        self.assertContains(overview, reverse("history"))
        self.assertNotContains(overview, reverse("batch", args=[batches[0].pk]))
        history = self.client.get(reverse("history"))
        self.assertEqual(history.context["batches"].paginator.count, 5)

    def test_history_filters_preserve_file_counts(self):
        second_xml = SAMPLE.replace(b"0000123", b"0000124")
        _, batch = self.upload_batch(("service-transport.xml", SAMPLE), ("parts.xml", second_xml))
        self.client.post(reverse("batch-export", args=[batch.pk])).close()
        export = Export.objects.get(batch=batch)
        in_period = timezone.make_aware(datetime(2026, 12, 1, 0, 15))
        UploadBatch.objects.filter(pk=batch.pk).update(created_at=in_period)
        Export.objects.filter(pk=export.pk).update(created_at=in_period)
        awaiting = UploadBatch.objects.create(company=self.company, uploaded_by=self.user)
        UploadBatch.objects.filter(pk=awaiting.pk).update(created_at=in_period)
        UploadBatch.objects.create(company=self.outsider.memberships.get().company, uploaded_by=self.outsider)
        history = reverse("history")

        for query in ("transport", str(batch.pk), str(batch.pk)[:8], str(batch.pk)[2:4]):
            result = self.client.get(history, {"q": query, "start": "2026-12-01", "end": "2026-12-01",
                                               "status": "processed"})
            self.assertEqual(list(result.context["batches"]), [batch])
            self.assertEqual(result.context["batches"][0].file_count, 2)
            self.assertEqual(list(result.context["exports"]), [export])
        by_user = self.client.get(history, {"section": "exports", "q": self.user.username[:2]})
        self.assertFalse(list(by_user.context["batches"]))
        self.assertEqual(list(by_user.context["exports"]), [export])

        waiting = self.client.get(history, {"status": "awaiting"})
        self.assertEqual(list(waiting.context["batches"]), [awaiting])
        self.assertEqual(list(waiting.context["exports"]), [export])
        outside = self.client.get(history, {"end": "2026-11-30"})
        self.assertFalse(list(outside.context["batches"]))
        self.assertFalse(list(outside.context["exports"]))
        invalid = self.client.get(history, {"start": "2026-12-02", "end": "2026-12-01"})
        self.assertContains(invalid, "Choose an end date on or after the start date.")

    def test_history_pagination_preserves_filters(self):
        UploadBatch.objects.bulk_create([UploadBatch(company=self.company, uploaded_by=self.user) for _ in range(21)])
        Export.objects.bulk_create([
            Export(company=self.company, actor=self.user, template_version="test", documents=[]) for _ in range(9)
        ])
        Export.objects.create(company=self.company, actor=self.reviewer, template_version="test", documents=[])
        history = reverse("history")
        params = {"status": "awaiting"}
        first = self.client.get(history, params)
        self.assertContains(first, "status=awaiting&amp;section=batches&amp;batches=2")
        self.assertContains(first, "Showing 1–6 of 21")
        self.assertNotContains(first, 'id="excel-exports"')
        second = self.client.get(history, {**params, "batches": 2})
        self.assertEqual(second.context["batches"].paginator.count, 21)
        self.assertEqual(len(second.context["batches"]), 6)
        self.assertContains(second, "Showing 7–12 of 21")
        exports = self.client.get(history, {**params, "q": self.user.username[:2], "section": "exports", "exports": 2})
        self.assertEqual(len(exports.context["exports"]), 3)
        self.assertContains(exports, "Showing 7–9 of 9")
        self.assertNotContains(exports, 'id="uploaded-batches"')

    def test_exports_sort_by_invoice_count(self):
        smaller = Export.objects.create(company=self.company, actor=self.user, template_version="test",
                                        documents=[{"id": "one"}])
        larger = Export.objects.create(company=self.company, actor=self.user, template_version="test",
                                       documents=[{"id": "one"}, {"id": "two"}])
        for sort, expected, counts in (
            ("invoices", [smaller, larger], [1, 2]), ("-invoices", [larger, smaller], [2, 1]),
        ):
            response = self.client.get(reverse("history"), {"section": "exports", "sort": sort})
            entries = list(response.context["exports"])
            self.assertEqual(entries, expected)
            self.assertEqual([entry.invoice_count for entry in entries], counts)
            self.assertTrue(all("documents" in entry.get_deferred_fields() for entry in entries))
