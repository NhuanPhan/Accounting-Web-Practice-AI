from datetime import timedelta
from io import BytesIO, StringIO
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from register.models import Company, CompanyCreationCode, Membership, PlatformAccess
from register.workspace.registration import hash_code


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


class PlatformTestCase(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        member = cls.user.memberships.get()
        member.role = Membership.Role.OWNER
        member.save(update_fields=["role"])
        cls.owner = get_user_model().objects.create_user(username="system-founder", password="example-test-password")
        call_command("platform_owner", cls.owner.username, stdout=StringIO())

    def open_as(self, user):
        client = Client()
        client.force_login(user)
        return client

    def update(self, client, user, action, **fields):
        return client.post(reverse("platform-user-update", args=[user.pk]), {"action": action, **fields})


class CompanyTestCase(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.company.name = "Bến Gió Logistics"
        cls.company.max_members = 4
        cls.company.save(update_fields=["name", "max_members"])
        Membership.objects.filter(user=cls.user).update(role=Membership.Role.OWNER)
        cls.system_owner = get_user_model().objects.create_user(username="system-owner")
        PlatformAccess.objects.create(user=cls.system_owner, role=PlatformAccess.Role.OWNER)
        cls.company_admin = get_user_model().objects.create_user(username="company-admin")
        Membership.objects.create(user=cls.company_admin, company=cls.company, role=Membership.Role.ADMIN)

    def sign_up_data(self, name="bẾN  giÓ logistics", username="workspace-join-applicant"):
        return {"username": username, "password1": "example-applicant-password-2026",
                "password2": "example-applicant-password-2026", "workspace": name}

    def request_company_code(self, guest, *, company="New business", username="new-business-owner",
                             email="requester@example.test"):
        return guest.post(reverse("sign-up"), {
            "action": "request_code", "request-workspace": company, "request-username": username,
            "request-contact_email": email,
        }, follow=True)
