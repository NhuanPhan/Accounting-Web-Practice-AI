from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from .models import Company, Document, Export, Membership, Review

SAMPLE = (Path(__file__).resolve().parent.parent / "samples" / "example-invoice.xml").read_bytes()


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

    def review(self, document, revision=None, note="", action="approve", **changes):
        current = document.current
        data = {**current["header"], **changes, "action": action, "note": note,
                "revision": document.revision if revision is None else revision,
                "lines-TOTAL_FORMS": str(len(current["lines"])),
                "lines-INITIAL_FORMS": str(len(current["lines"]))}
        for index, line in enumerate(current["lines"]):
            data.update({f"lines-{index}-{key}": value for key, value in line.items()})
        return self.client.post(reverse("review", args=[document.pk]), data, follow=True)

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
