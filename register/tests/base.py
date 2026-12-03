from io import BytesIO
from datetime import timedelta
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from ..models import Company, CompanyCreationCode, Membership
from ..workspace.registration import hash_code


class RegisterTestCase(TestCase):
    def company_creation_code(self):
        code = token_urlsafe(24)
        CompanyCreationCode.objects.create(code_hash=hash_code(code), expires_at=timezone.now() + timedelta(days=7))
        return code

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
        }, follow=True)
