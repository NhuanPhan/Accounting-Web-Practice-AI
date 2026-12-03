from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from ..models import Company, CompanyCreationCode, CompanyCreationRequest, CompanyJoinRequest, Membership, PlatformAccess, PlatformAuditEvent
from ..workspace.registration import hash_code
from .base import RegisterTestCase


User = get_user_model()
Role = Membership.Role


class CompanyAccessTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.company.name = "Bến Gió Logistics"
        cls.company.max_members = 4
        cls.company.save(update_fields=["name", "max_members"])
        Membership.objects.filter(user=cls.user).update(role=Role.OWNER)
        cls.system_owner = User.objects.create_user(username="system-owner")
        PlatformAccess.objects.create(user=cls.system_owner, role=PlatformAccess.Role.OWNER)
        cls.company_admin = User.objects.create_user(username="company-admin")
        Membership.objects.create(user=cls.company_admin, company=cls.company, role=Role.ADMIN)

    def sign_up_data(self, name="bẾN  giÓ logistics", username="workspace-join-applicant"):
        return {"username": username, "password1": "example-applicant-password-2026",
                "password2": "example-applicant-password-2026", "workspace": name}

    def test_pending_badge_and_alerts_are_scoped_to_company_managers(self):
        applicant = User.objects.create_user(username="pending-company-alert")
        join_request = CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        url = reverse("company-alerts")
        self.assertEqual(self.client.get(url).json(), {"pending_join_count": 1})
        self.assertContains(self.client.get(reverse("register")),
                            'data-notification-scope="company" data-notification-count="total" aria-hidden="true">1</span>')
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertEqual(admin.get(url).json(), {"pending_join_count": 1})
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        self.assertEqual(ordinary.get(url).status_code, 403)
        self.assertNotContains(ordinary.get(reverse("register")), "data-notifications-url")
        outsider = Client()
        Membership.objects.filter(user=self.outsider).update(role=Role.OWNER)
        outsider.force_login(self.outsider)
        self.assertEqual(outsider.get(url, {"company": self.company.pk}).json(), {"pending_join_count": 0})
        self.client.post(reverse("review-join-request", args=[join_request.pk]), {"action": "approve"})
        self.assertEqual(admin.get(url).json(), {"pending_join_count": 0})

    def request_company_code(self, guest, *, company="New business", username="new-business-owner",
                             email="requester@example.test"):
        return guest.post(reverse("sign-up"), {
            "action": "request_code", "request-workspace": company, "request-username": username,
            "request-contact_email": email,
        }, follow=True)

    def test_company_code_request_is_visible_to_system_admin_and_only_owner_can_issue(self):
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
                            'data-notification-scope="system" data-notification-count="codes" data-count-prefix=" · "> · 1</span>')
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

    def test_notifications_track_unread_requests_per_system_manager(self):
        applicant = User.objects.create_user(username="notification-applicant")
        join = CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        self.request_company_code(Client(), company="Harbor Transport")
        creation = CompanyCreationRequest.objects.get()
        admin_user = User.objects.create_user(username="notification-admin")
        PlatformAccess.objects.create(user=admin_user, role=PlatformAccess.Role.ADMIN)
        admin = Client()
        admin.force_login(admin_user)
        founder = Client()
        founder.force_login(self.system_owner)
        endpoint = reverse("platform-notifications")
        read_code = reverse("platform-notification-read", args=["company-code", creation.pk])
        mark_all = reverse("platform-notifications-read-all")
        self.assertEqual(self.client.get(endpoint).status_code, 403)
        self.assertEqual(self.client.post(read_code).status_code, 403)
        self.assertEqual(self.client.post(mark_all).status_code, 403)

        expected = {"codes": 1, "joins": 1, "total": 2}
        before = founder.get(endpoint, {"panel": 1}).json()
        self.assertEqual(before["counts"], expected)
        self.assertIn(creation.company_name, before["panel"])
        self.assertIn(applicant.username, before["panel"])
        self.assertEqual(founder.get(read_code).status_code, 405)
        self.assertEqual(founder.get(endpoint).json()["counts"], expected)
        target = reverse("platform-company-code-request", args=[creation.pk])
        self.assertRedirects(founder.post(read_code), target)
        self.assertRedirects(founder.post(read_code), target)
        self.assertEqual(founder.get(endpoint).json()["counts"], {"codes": 0, "joins": 1, "total": 1})
        self.assertEqual(admin.get(endpoint).json()["counts"], expected)

        result = founder.post(mark_all, headers={"Accept": "application/json"}).json()
        self.assertEqual(result["counts"], {"codes": 0, "joins": 0, "total": 0})
        self.assertIn("No unread notifications.", result["panel"])
        self.assertEqual(admin.get(endpoint).json()["counts"], expected)
        join.refresh_from_db()
        self.assertEqual(join.status, CompanyJoinRequest.Status.PENDING)
        self.assertContains(founder.get(reverse("platform-company-codes")), creation.company_name)

        founder.logout()
        founder.force_login(self.system_owner)
        self.assertEqual(founder.get(endpoint).json()["counts"]["total"], 0)
        self.request_company_code(Client(), company="New Rail Services", username="rail-owner")
        self.assertEqual(founder.get(endpoint).json()["counts"], {"codes": 1, "joins": 0, "total": 1})

    def test_notification_preview_preserves_unread_total_when_list_is_full(self):
        for index in range(9):
            applicant = User.objects.create_user(username=f"queue-applicant-{index}")
            CompanyJoinRequest.objects.create(user=applicant, company=self.company)
        response = self.client.get(reverse("company-notifications"), {"panel": 1}).json()
        self.assertEqual(response["counts"], {"codes": 0, "joins": 9, "total": 9})
        self.assertIn("Showing 6 of 9 unread notifications.", response["panel"])
        self.assertIn("queue-applicant-8", response["panel"])
        self.assertNotIn("queue-applicant-0", response["panel"])

    def test_workspace_notifications_keep_reads_and_request_details_company_scoped(self):
        own = CompanyJoinRequest.objects.create(user=User.objects.create_user(username="local-applicant"),
                                                company=self.company)
        foreign = CompanyJoinRequest.objects.create(user=User.objects.create_user(username="external-applicant"),
                                                    company=self.outsider.membership.company)
        self.request_company_code(Client())
        admin = Client()
        admin.force_login(self.company_admin)
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        endpoint = reverse("company-notifications")
        mark_all = reverse("company-notifications-read-all")
        read = reverse("company-notification-read", args=[own.pk])
        self.assertEqual(ordinary.get(endpoint).status_code, 403)
        self.assertEqual(ordinary.post(read).status_code, 403)
        self.assertEqual(ordinary.post(mark_all).status_code, 403)
        self.assertEqual(admin.get(reverse("platform-notifications")).status_code, 403)
        initial = admin.get(endpoint, {"panel": 1, "company": foreign.company_id}).json()
        self.assertEqual(initial["counts"], {"codes": 0, "joins": 1, "total": 1})
        self.assertNotIn("system_counts", initial)
        self.assertIn(own.user.username, initial["panel"])
        self.assertNotIn(foreign.user.username, initial["panel"])
        self.assertNotIn("New business", initial["panel"])
        self.assertEqual(admin.post(reverse("company-notification-read", args=[foreign.pk])).status_code, 404)
        self.assertEqual(admin.get(reverse("company-join-requests"), {"request": foreign.pk}).status_code, 404)

        opened = admin.post(read, follow=True)
        self.assertRedirects(opened, reverse("company-join-requests", query={"request": own.pk}))
        self.assertContains(opened, own.user.username)
        self.assertNotContains(opened, "Approve request")
        self.assertEqual(admin.get(endpoint).json()["counts"]["total"], 0)
        self.assertEqual(self.client.get(endpoint).json()["counts"]["total"], 1)
        self.assertEqual(self.client.post(mark_all, headers={"Accept": "application/json"}).json()["counts"]["total"], 0)
        self.assertContains(admin.get(reverse("company-join-requests")), own.user.username)

        Membership.objects.filter(user=self.outsider).update(role=Role.OWNER)
        outsider = Client()
        outsider.force_login(self.outsider)
        self.assertEqual(outsider.get(endpoint).json()["counts"]["total"], 1)
        own.refresh_from_db()
        self.assertEqual(own.status, CompanyJoinRequest.Status.PENDING)

    def test_company_managers_can_filter_history_without_platform_or_other_company_events(self):
        activity = reverse("company-activity")
        foreign = self.outsider.membership.company
        old_name = self.company.name
        self.client.post(reverse("update-company-name"), {"name": "Bến Gió Transport"})
        admin = Client()
        admin.force_login(self.company_admin)
        invite = admin.post(reverse("people"), {"role": Role.VIEWER}).context["code"]
        PlatformAuditEvent.objects.create(
            company=foreign, actor_name="another-owner", target_name="other-private-event",
            action=PlatformAuditEvent.Action.RENAME_COMPANY,
        )
        PlatformAuditEvent.objects.create(
            company=self.company, actor_name="system-owner", target_name="platform-private-event",
            action=PlatformAuditEvent.Action.GRANT_ADMIN,
        )
        for manager in self.client, admin:
            page = manager.get(activity, {"company": foreign.pk})
            self.assertContains(page, f"{old_name} → Bến Gió Transport")
            self.assertContains(page, "Generated company invitation")
            self.assertNotContains(page, invite)
            self.assertNotContains(page, "other-private-event")
            self.assertNotContains(page, "platform-private-event")
            self.assertNotContains(page, reverse("platform-company", args=[self.company.pk]))
        filtered = admin.get(activity, {"user": "company-adm", "action": "issue_invite"})
        self.assertEqual([event.action for event in filtered.context["page"].object_list],
                         [PlatformAuditEvent.Action.ISSUE_INVITATION])
        ordinary = Client()
        ordinary.force_login(self.reviewer)
        self.assertEqual(ordinary.get(activity).status_code, 403)

    def test_company_code_is_single_use_bound_to_request_and_redirects_to_login(self):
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

    def test_rename_and_member_limit_appear_only_in_the_correct_company_history(self):
        rename = reverse("update-company-name")
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertEqual(admin.post(rename, {"name": "Company Admin Rename"}).status_code, 403)
        self.assertContains(self.client.post(rename, {"name": self.outsider.membership.company.name.upper()}, follow=True),
                            "This company name is already in use.")
        old_name = self.company.name
        name = "Bến Gió Vận tải"
        self.assertContains(self.client.post(rename, {"name": name}, follow=True), "Company name updated.")
        self.company.refresh_from_db()
        self.assertEqual(self.company.name, name)
        self.assertEqual(self.client.get(reverse("signup-company"), {"name": name.upper()}).json(),
                         {"company": self.company.pk})
        limit = reverse("platform-company-member-limit", args=[self.company.pk])
        self.assertEqual(self.client.post(limit, {"max_members": 5}).status_code, 403)
        founder = Client()
        founder.force_login(self.system_owner)
        self.assertContains(founder.post(limit, {"max_members": 0}, follow=True), "greater than or equal to 1")
        self.assertContains(founder.post(limit, {"max_members": 5}, follow=True), "Member limit updated.")
        activity = reverse("platform-company-activity", args=[self.company.pk])
        self.assertEqual(self.client.get(activity).status_code, 403)
        self.assertContains(founder.get(activity), f"{old_name} → {name}")
        self.assertContains(founder.get(activity), "4 → 5")
        self.assertNotContains(founder.get(reverse("platform-company-activity", args=[self.outsider.membership.company_id])),
                               f"{old_name} → {name}")

    def test_member_limit_counts_locked_members_and_failed_requests_stay_pending(self):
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

    def test_existing_company_requires_confirmation_then_approval(self):
        applicant = Client()
        signup = reverse("sign-up")
        data = self.sign_up_data()
        self.assertEqual(applicant.get(reverse("signup-company"), {"name": data["workspace"]}).json(),
                         {"company": self.company.pk})
        self.assertContains(applicant.post(signup, data), "Confirm that you want to send a join request.")
        self.assertFalse(User.objects.filter(username=data["username"]).exists())
        self.assertContains(applicant.post(signup, {**data, "confirm_join": "on", "confirm_company": 999}),
                            "Confirm that you want to send a join request.")
        username_lookup = reverse("signup-username")
        self.assertEqual(applicant.get(username_lookup, {"name": self.user.username.upper()}).json(), {
            "message": "This username is already in use. Choose another username.",
        })
        self.assertEqual(applicant.get(username_lookup, {"name": data["username"]}).json(), {})
        self.assertContains(applicant.post(signup, {
            **data, "username": self.user.username.upper(), "confirm_join": "on", "confirm_company": self.company.pk,
        }), "A user with that username already exists.")
        awaiting = applicant.post(signup, {**data, "confirm_join": "on", "confirm_company": self.company.pk}, follow=True)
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

    def test_archived_company_cannot_receive_or_approve_requests(self):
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

    def test_company_owner_can_decline_without_creating_membership(self):
        applicant = Client()
        applicant.post(reverse("sign-up"), {
            **self.sign_up_data(), "confirm_join": "on", "confirm_company": self.company.pk,
        })
        request = CompanyJoinRequest.objects.get()
        self.assertContains(self.client.post(reverse("review-join-request", args=[request.pk]),
                                             {"action": "decline"}, follow=True), "Join request declined.")
        self.assertContains(applicant.get(reverse("join-status")), "Declined")
        self.assertFalse(Membership.objects.filter(user=request.user).exists())

    def test_company_owner_and_system_owner_can_delegate_only_company_admin_access(self):
        self.assertRedirects(self.client.post(reverse("change-role", args=[self.reviewer.membership.pk]), {
            "role": Role.ADMIN,
        }), reverse("people"))
        founder = Client()
        founder.force_login(self.system_owner)
        update = reverse("platform-user-update", args=[self.reviewer.pk])
        self.assertRedirects(founder.post(update, {"action": "company_revoke"}), reverse("platform-user", args=[self.reviewer.pk]))
        self.assertRedirects(founder.post(update, {"action": "company_grant"}), reverse("platform-user", args=[self.reviewer.pk]))
        self.assertEqual(Membership.objects.get(user=self.reviewer).role, Role.ADMIN)
        self.assertFalse(PlatformAccess.objects.filter(user=self.reviewer).exists())
        outside_member = self.outsider.membership
        self.assertEqual(self.client.post(reverse("change-role", args=[outside_member.pk]), {
            "role": Role.ADMIN,
        }).status_code, 404)
        Membership.objects.create(user=self.system_owner, company=self.company, role=Role.OWNER)
        detail = reverse("platform-user", args=[self.outsider.pk])
        self.assertContains(founder.get(detail), "Grant company admin access")
        self.assertRedirects(founder.post(reverse("platform-user-update", args=[self.outsider.pk]), {
            "action": "company_grant",
        }), detail)
        self.assertEqual(Membership.objects.get(user=self.outsider).role, Role.ADMIN)
        self.assertFalse(PlatformAccess.objects.filter(user=self.outsider).exists())

    def test_system_owner_in_company_can_approve_from_account_detail(self):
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

    def test_company_admin_locks_own_member_and_cannot_act_outside_scope(self):
        admin = Client()
        admin.force_login(self.company_admin)
        self.assertContains(admin.get(reverse("people")), self.reviewer.username)
        self.assertEqual(admin.get(reverse("platform-users")).status_code, 403)
        self.assertEqual(admin.get(reverse("platform-company", args=[self.outsider.membership.company_id])).status_code, 403)
        self.assertEqual(admin.post(reverse("change-role", args=[self.reviewer.membership.pk]),
                                    {"role": Role.ADMIN}).status_code, 403)
        status = reverse("company-member-status", args=[self.reviewer.membership.pk])
        self.assertEqual(admin.post(reverse("company-member-status", args=[self.outsider.membership.pk]),
                                    {"action": "lock", "reason": "Outside company"}).status_code, 404)
        self.assertEqual(admin.post(reverse("company-member-status", args=[self.user.membership.pk]),
                                    {"action": "lock", "reason": "Owner protected"}).status_code, 403)
        self.assertContains(admin.post(status, {"action": "lock"}, follow=True), "enter a reason")
        member = Client()
        member.force_login(self.reviewer)
        self.assertRedirects(admin.post(status, {"action": "lock", "reason": "Access review"}), reverse("people"))
        self.reviewer.refresh_from_db()
        self.assertFalse(self.reviewer.is_active)
        self.assertRedirects(member.get(reverse("register")), reverse("login") + "?next=/")
        self.assertRedirects(admin.post(status, {"action": "unlock", "reason": "Access restored"}), reverse("people"))
        self.reviewer.refresh_from_db()
        self.assertTrue(self.reviewer.is_active)
        self.assertTrue(PlatformAuditEvent.objects.filter(
            company=self.company, actor=self.company_admin, action=PlatformAuditEvent.Action.LOCK,
        ).exists())
