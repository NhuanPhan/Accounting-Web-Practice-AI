from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from register.models import CompanyJoinRequest, Invitation, Membership
from register.workspace.registration import hash_code

from ..support.base import CompanyTestCase


User = get_user_model()
Role = Membership.Role


class JoinRequestTests(CompanyTestCase):
    def test_member_limit_counts_locked_accounts(self):
        self.company.max_members = 3
        self.company.save(update_fields=["max_members"])
        User.objects.filter(pk=self.reviewer.pk).update(is_active=False)
        target = User.objects.create_user(username="applicant-at-capacity")
        application = CompanyJoinRequest.objects.create(user=target, company=self.company)
        url = reverse("review-join-request", args=[application.pk])
        self.assertContains(self.client.post(url, {"action": "approve"}, follow=True), "reached its member limit")
        application.refresh_from_db()
        self.assertEqual(application.status, CompanyJoinRequest.Status.PENDING)
        self.assertFalse(Membership.objects.filter(user=target).exists())
        founder = Client()
        founder.force_login(self.system_owner)
        founder.post(reverse("platform-company-member-limit", args=[self.company.pk]), {"max_members": 4})
        self.assertContains(self.client.post(url, {"action": "approve"}, follow=True), "Join request approved.")
        self.assertEqual(Membership.objects.filter(company=self.company).count(), 4)

    def test_company_lookup_requires_only_a_name(self):
        data = self.sign_up_data()
        response = Client().get(reverse("signup-company"), {"name": data["workspace"]})
        self.assertEqual(response.json(), {"company": self.company.pk})

    def test_join_request_requires_company_confirmation(self):
        applicant = Client()
        signup = reverse("sign-up")
        data = self.sign_up_data()
        self.assertContains(applicant.post(signup, data), "Confirm that you want to send a join request.")
        self.assertContains(applicant.post(signup, {**data, "confirm_join": "on", "confirm_company": 999}),
                            "Confirm that you want to send a join request.")
        self.assertFalse(User.objects.filter(username=data["username"]).exists())
        self.assertFalse(CompanyJoinRequest.objects.exists())

    def test_join_request_rejects_duplicate_username(self):
        applicant = Client()
        data = self.sign_up_data()
        username_lookup = reverse("signup-username")
        self.assertEqual(applicant.get(username_lookup, {"name": self.user.username.upper()}).json(), {
            "message": "This username is already in use. Choose another username.",
        })
        self.assertEqual(applicant.get(username_lookup, {"name": data["username"]}).json(), {})
        self.assertContains(applicant.post(reverse("sign-up"), {
            **data, "username": self.user.username.upper(), "confirm_join": "on", "confirm_company": self.company.pk,
        }), "A user with that username already exists.")
        self.assertFalse(CompanyJoinRequest.objects.exists())

    def test_pending_request_requires_company_owner_approval(self):
        applicant = Client()
        data = self.sign_up_data()
        awaiting = applicant.post(reverse("sign-up"), {
            **data, "confirm_join": "on", "confirm_company": self.company.pk,
        }, follow=True)
        self.assertContains(awaiting, "In progress")
        request = CompanyJoinRequest.objects.get()
        self.assertEqual(request.company, self.company)
        self.assertFalse(Membership.objects.filter(user=request.user).exists())

        self.assertEqual(applicant.get(reverse("documents")).status_code, 403)
        applicant.logout()
        self.assertRedirects(applicant.post(reverse("login"), {
            "username": data["username"], "password": data["password1"],
        }), reverse("join-status"))

        founder = Client()
        founder.force_login(self.system_owner)
        directory = founder.get(reverse("platform-users"), {
            "company": "unassigned", "status": "pending", "requested_company": self.company.pk,
        })
        self.assertContains(directory, "In progress")
        self.assertContains(directory, f"<td>{self.company.name}</td>", html=True)
        self.assertContains(directory, "Review request")
        details_url = reverse("platform-user", args=[request.user_id])
        detail = founder.get(details_url)
        self.assertContains(detail, self.company.name)
        self.assertContains(detail, "The company owner can review the request")
        self.assertNotContains(detail, "Approve request")
        update = reverse("platform-user-update", args=[request.user_id])
        self.assertEqual(founder.post(update, {"action": "approve_join"}).status_code, 403)
        self.assertFalse(Membership.objects.filter(user=request.user).exists())

        approve = reverse("review-join-request", args=[request.pk])
        outsider = Client()
        Membership.objects.filter(user=self.outsider).update(role=Role.OWNER)
        outsider.force_login(self.outsider)
        self.assertNotContains(outsider.get(reverse("company-join-requests")), data["username"])
        self.assertEqual(outsider.post(approve, {"action": "approve"}).status_code, 404)
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertContains(admin.get(reverse("company-join-requests")), data["username"])
        self.assertEqual(admin.post(approve, {"action": "approve"}).status_code, 403)
        self.assertContains(self.client.post(approve, {"action": "approve"}, follow=True), "Join request approved.")
        request.refresh_from_db()
        self.assertEqual((request.status, request.reviewer), (CompanyJoinRequest.Status.APPROVED, self.user))
        self.assertEqual(Membership.objects.get(user=request.user).role, Role.PROCESSOR)
        self.assertContains(self.client.post(approve, {"action": "approve"}, follow=True), "already been reviewed")
        self.assertRedirects(applicant.get(reverse("join-status")), reverse("register"))

    def test_invitation_preview_keeps_code_unused(self):
        code = self.client.post(reverse("people"), {"role": Role.VIEWER}).context["code"]
        response = Client().post(reverse("signup-invitation"), {"code": code})
        self.assertEqual(response.json()["invited_company"], self.company.name)
        self.assertIsNone(Invitation.objects.get(code_hash=hash_code(code)).used_at)

    def test_invitation_preview_requires_post_and_csrf(self):
        endpoint = reverse("signup-invitation")
        guest = Client(enforce_csrf_checks=True)
        self.assertEqual(guest.get(endpoint).status_code, 405)
        self.assertEqual(guest.post(endpoint, {"code": "invalid-code"}).status_code, 403)
        guest.get(reverse("sign-up"))
        headers = {"X-CSRFToken": guest.cookies["csrftoken"].value}
        self.assertEqual(guest.post(endpoint, {"code": "invalid-code"}, headers=headers).status_code, 200)

    def test_invitation_preview_rejects_invalid_or_expired_code(self):
        code = self.client.post(reverse("people"), {"role": Role.VIEWER}).context["code"]
        Invitation.objects.filter(code_hash=hash_code(code)).update(expires_at=timezone.now() - timedelta(seconds=1))
        guest = Client()
        for invalid in ("invalid-code", code):
            with self.subTest(code=invalid):
                response = guest.post(reverse("signup-invitation"), {"code": invalid}).json()
                self.assertNotIn("invited_company", response)
                self.assertIn("unavailable or has expired", response["message"])

    def test_archive_blocks_join_requests(self):
        request = CompanyJoinRequest.objects.create(user=User.objects.create_user(username="pending"), company=self.company)
        self.company.archived_at = timezone.now()
        self.company.save(update_fields=["archived_at"])
        client = Client()
        self.assertContains(client.post(reverse("sign-up"), {
            **self.sign_up_data(), "confirm_join": "on", "confirm_company": self.company.pk,
        }), "This company is archived and cannot accept join requests.")
        url = reverse("review-join-request", args=[request.pk])
        self.assertRedirects(self.client.post(url, {"action": "approve"}), reverse("login") + "?next=" + url)
        self.assertFalse(Membership.objects.filter(user=request.user).exists())

    def test_decline_creates_no_membership(self):
        applicant = Client()
        applicant.post(reverse("sign-up"), {
            **self.sign_up_data(), "confirm_join": "on", "confirm_company": self.company.pk,
        })
        request = CompanyJoinRequest.objects.get()
        self.assertContains(self.client.post(reverse("review-join-request", args=[request.pk]),
                                             {"action": "decline"}, follow=True), "Join request declined.")
        self.assertContains(applicant.get(reverse("join-status")), "Declined")
        self.assertFalse(Membership.objects.filter(user=request.user).exists())

    def test_system_owner_approves_own_company_request(self):
        self.company.max_members = 5
        self.company.save(update_fields=["max_members"])
        Membership.objects.create(user=self.system_owner, company=self.company, role=Role.OWNER)
        target = User.objects.create_user(username="pending-detail-review")
        request = CompanyJoinRequest.objects.create(user=target, company=self.company)
        founder = Client()
        founder.force_login(self.system_owner)
        detail = reverse("platform-user", args=[target.pk])
        self.assertContains(founder.get(detail), "Approve request")
        result = founder.post(reverse("platform-user-update", args=[target.pk]), {
            "action": "approve_join",
        }, follow=True)
        self.assertContains(result, "Join request approved.")
        self.assertNotContains(result, "Approve request")
        self.assertEqual(Membership.objects.get(user=target).company, self.company)
        request.refresh_from_db()
        self.assertEqual(request.reviewer, self.system_owner)
