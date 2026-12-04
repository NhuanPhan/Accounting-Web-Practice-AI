from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from register.models import Company, CompanyCreationCode, CompanyCreationRequest, Membership, PlatformAccess, PlatformAuditEvent
from register.workspace.registration import hash_code

from ..support.base import CompanyTestCase


User = get_user_model()
Role = Membership.Role


class CompanyProvisioningTests(CompanyTestCase):
    def test_request_code_reopens_after_submission(self):
        guest = Client()
        sign_up = reverse("sign-up")
        request_page = f"{sign_up}?request_code=1"

        registration = guest.get(sign_up)
        self.assertContains(registration, f'href="{request_page}"')
        self.assertNotContains(registration, 'id="company-code-request-form"')
        first_request = guest.get(request_page)
        self.assertContains(first_request, 'id="company-code-request-form"')
        self.assertNotContains(first_request, 'id="registration-form"')

        confirmation = self.request_company_code(guest)
        self.assertRedirects(confirmation, sign_up)
        self.assertContains(confirmation, "Code request sent.")
        self.assertContains(confirmation, f'href="{request_page}"')
        reopened = guest.get(request_page)
        self.assertContains(reopened, 'id="company-code-request-form"')
        self.assertNotContains(reopened, 'id="registration-form"')
        self.assertEqual(CompanyCreationRequest.objects.count(), 1)

    def test_only_system_owner_issues_company_code(self):
        queue = reverse("platform-company-codes")
        guest = Client()
        self.assertRedirects(guest.get(queue), reverse("login") + "?next=" + queue)
        self.assertEqual(self.client.get(queue).status_code, 403)
        lookup = reverse("signup-company")
        duplicate = guest.get(lookup, {"name": " bẾN  giÓ logistics ", "purpose": "creation-code"})
        self.assertEqual(duplicate.json(), {
            "company": None,
            "message": "This company already exists. Send a join request from Create an account.",
        })
        self.assertEqual(guest.get(lookup, {"name": "New business", "purpose": "creation-code"}).json(),
                         {"company": None})
        self.assertContains(self.request_company_code(guest, company=self.company.name.upper()),
                            "This company already exists.")
        self.assertContains(self.request_company_code(guest, email="invalid"), "Enter a valid email address.")
        self.assertContains(self.request_company_code(guest, email="requester@GMAIL.CO"),
                            "gmail.co does not accept email.")
        self.assertFalse(CompanyCreationRequest.objects.exists())
        self.assertContains(self.request_company_code(guest), "Code request sent.")
        self.assertContains(self.request_company_code(guest, company="new  BUSINESS"), "Code request sent.")
        application = CompanyCreationRequest.objects.get()
        self.assertFalse(Company.objects.filter(name=application.company_name).exists())
        self.assertFalse(User.objects.filter(username=application.username).exists())
        self.assertFalse(CompanyCreationCode.objects.exists())

        admin_user = User.objects.create_user(username="system-request-admin")
        PlatformAccess.objects.create(user=admin_user, role=PlatformAccess.Role.ADMIN)
        admin = Client()
        admin.force_login(admin_user)
        self.assertContains(admin.get(reverse("platform-users")),
                            'data-pending-request-count="pending_codes"> · 1</span>')
        self.assertContains(admin.get(queue), application.contact_email)
        self.assertContains(admin.get(queue), "Awaiting code")
        issue = reverse("platform-company-code-request", args=[application.pk])
        self.assertContains(admin.get(issue), "The system owner can issue a code for this request.")
        self.assertEqual(admin.post(issue, {"action": "issue"}).status_code, 403)
        self.assertEqual(self.client.post(issue, {"action": "issue"}).status_code, 403)

        founder = Client()
        founder.force_login(self.system_owner)
        code = founder.post(issue, {"action": "issue"}).context["code"]
        stored = CompanyCreationCode.objects.get()
        self.assertEqual((stored.code_hash, stored.issued_by), (hash_code(code), self.system_owner))
        self.assertEqual(stored.creation_request, application)
        self.assertNotContains(founder.get(issue), code)
        self.assertContains(founder.get(queue), "Code issued")
        self.assertContains(founder.post(issue, {"action": "issue"}, follow=True), "A valid code has already been issued")
        self.assertTrue(PlatformAuditEvent.objects.filter(action=PlatformAuditEvent.Action.ISSUE_COMPANY_CODE,
                                                          actor=self.system_owner).exists())

    def test_company_code_requires_matching_registration(self):
        founder = Client()
        founder.force_login(self.system_owner)
        guest = Client()
        self.request_company_code(guest, email="requester@gmail.com")
        application = CompanyCreationRequest.objects.get()
        issue = reverse("platform-company-code-request", args=[application.pk])
        first_code = founder.post(issue, {"action": "issue"}).context["code"]
        CompanyCreationCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        sign_up = reverse("sign-up")
        data = self.sign_up_data(name="New business", username="new-business-owner")
        self.assertContains(guest.post(sign_up, data), "A code from the system owner is required")
        self.assertContains(guest.post(sign_up, {**data, "company_code": first_code}), "This company creation code is invalid")
        code = founder.post(issue, {"action": "issue"}).context["code"]
        for wrong in [
            {**data, "company_code": "wrong"},
            {**data, "company_code": first_code},
            {**data, "company_code": code, "workspace": "Another business"},
            {**data, "company_code": code, "username": "another-business-owner"},
        ]:
            self.assertContains(guest.post(sign_up, wrong), "This company creation code is invalid")
        self.assertIsNone(CompanyCreationCode.objects.get().used_at)
        self.assertFalse(Company.objects.filter(name=data["workspace"]).exists())
        result = guest.post(sign_up, {**data, "workspace": "new  BUSINESS", "company_code": code}, follow=True)
        self.assertRedirects(result, reverse("login"))
        self.assertContains(result, "Company and owner account created successfully.")
        self.assertNotIn("_auth_user_id", guest.session)
        new_company = Company.objects.get(name=data["workspace"])
        self.assertEqual(new_company.max_members, 2)
        member = Membership.objects.get(company=new_company)
        self.assertEqual(member.role, Role.OWNER)
        self.assertEqual(member.user.email, application.contact_email)
        self.assertContains(Client().post(sign_up, {
            **self.sign_up_data(name="Another business", username="second-business-owner"),
            "company_code": code,
        }), "This company creation code is invalid")
        self.assertContains(founder.get(reverse("platform-company-codes")), "Company created")
        self.assertContains(founder.post(issue, {"action": "replace"}, follow=True),
                            "This request has already been used to create a company.")
        self.assertRedirects(guest.post(reverse("login"), {
            "username": data["username"], "password": data["password1"],
        }), reverse("register"))
