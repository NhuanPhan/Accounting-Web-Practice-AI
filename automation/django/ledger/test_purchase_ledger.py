from datetime import date
from decimal import Decimal
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED, SQLITE_READONLY, OperationalError as SQLiteOperationalError
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.urls import reverse
from django.utils import timezone

from register.ledger.services import post_entry, trial_balance
from register.models.documents import Document, Review
from register.models.ledger import LedgerAccount, LedgerEntry, LedgerLine, LedgerPeriod
from register.models.trade import BusinessTransaction, ExpenseCategory, Partner
from register.models.workspace import Membership

from ..support.base import RegisterTestCase


class PurchaseLedgerTests(RegisterTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Membership.objects.filter(user=cls.user, company=cls.company).update(role=Membership.Role.OWNER)
        cls.period = LedgerPeriod.objects.create(company=cls.company, name="November", start=date(2026, 11, 1),
                                                 end=date(2026, 11, 30))
        cls.debit = LedgerAccount.objects.create(company=cls.company, code="EXP", name="Services")
        cls.credit = LedgerAccount.objects.create(company=cls.company, code="PAY", name="Supplier payable")
        cls.tax = LedgerAccount.objects.create(company=cls.company, code="TAX", name="Input tax")
        partner = Partner.objects.create(company=cls.company, code="SUP", name="Supplier", is_supplier=True,
                                         tax_identifier="0000000001")
        category = ExpenseCategory.objects.create(company=cls.company, code="SERV", name="Services")
        issued = date(2026, 11, 25)
        header = {"seller_tax_code": "0000000001", "date": issued.isoformat(), "currency": "VND",
                  "subtotal": "100000", "tax": "10000", "total": "110000"}
        cls.document = Document.objects.create(
            company=cls.company, filename="source.xml", digest=uuid4().hex, status=Document.Status.APPROVED,
            approval_state=Document.ApprovalState.CONFIRMED, direction=Document.Direction.PURCHASE,
            extracted={"header": header}, invoice_number="0000123", seller_tax_code="0000000001",
            invoice_symbol="C26DEMO", invoice_date=issued, uploaded_by=cls.user,
        )
        review = Review.objects.create(
            document=cls.document, revision=cls.document.revision, actor=cls.user, approved=True,
            action=Review.Action.CONFIRMED, snapshot={"header": header, "direction": Document.Direction.PURCHASE},
        )
        cls.purchase = BusinessTransaction.objects.create(
            company=cls.company, source_document=cls.document, source_review=review, partner=partner,
            expense_category=category, kind=BusinessTransaction.Kind.PURCHASE, reference="PUR-1", issued_on=issued,
            currency="VND", subtotal=Decimal("100000"), tax=Decimal("10000"), total=Decimal("110000"),
            created_by=cls.user, status=BusinessTransaction.Status.APPROVED, approved_at=timezone.now(), approved_by=cls.user,
        )

    def request_draft(self, **overrides):
        values = {"source": self.purchase.pk, "period": self.period.pk, "debit_account": self.debit.pk,
                  "credit_account": self.credit.pk, "tax_account": self.tax.pk}
        return self.client.post(reverse("ledger-draft"), {**values, **overrides})

    def draft_entry(self):
        self.assertEqual(self.request_draft().status_code, 302)
        return LedgerEntry.objects.get()

    def test_account_code_is_normalized_and_duplicate_is_rejected(self):
        url = reverse("ledger-settings")
        values = {"action": "account", "code": "test-1", "name": "Accounts"}
        self.assertRedirects(self.client.post(url, values), url)
        self.assertEqual(LedgerAccount.objects.get(name="Accounts").code, "TEST-1")
        self.assertContains(self.client.post(url, values), "An account already uses this code.")

    def test_overlapping_and_inverted_periods_are_rejected(self):
        url = reverse("ledger-settings")
        values = {"action": "period", "name": "Overlap", "start": "2026-11-30", "end": "2026-12-31"}
        self.assertContains(self.client.post(url, values), "This period overlaps an existing period")
        self.assertContains(self.client.post(url, {**values, "end": "2026-10-01"}),
                            "The period start date must be on or before its end date.")
        self.assertEqual(LedgerPeriod.objects.count(), 1)

    def test_draft_validates_distinct_scoped_accounts_and_explicit_tax(self):
        foreign_account = LedgerAccount.objects.create(
            company=Membership.objects.get(user=self.outsider).company, code="PAY", name="Foreign payable",
        )
        self.assertContains(self.request_draft(credit_account=foreign_account.pk), "Select a valid choice.")
        self.assertContains(self.request_draft(credit_account=self.debit.pk), "Select different active accounts")
        self.assertContains(self.request_draft(tax_account=""), "Select a separate tax account")
        self.assertFalse(LedgerEntry.objects.exists())

    def test_draft_rejects_foreign_currency_and_fractional_amounts(self):
        BusinessTransaction.objects.filter(pk=self.purchase.pk).update(currency="USD")
        self.assertContains(self.request_draft(), "This ledger accepts purchases in VND.")
        BusinessTransaction.objects.filter(pk=self.purchase.pk).update(
            currency="VND", subtotal=Decimal("100000.5"), total=Decimal("110000.5"),
        )
        self.assertContains(self.request_draft(), "Use nonnegative whole-unit amounts within the ledger limit.")
        self.assertFalse(LedgerEntry.objects.exists())

    def test_post_is_balanced_and_repeated_requests_create_one_entry(self):
        entry = self.draft_entry()
        self.assertRedirects(self.request_draft(), reverse("ledger-entry", args=[entry.pk]))
        self.assertEqual(trial_balance(self.company, self.period), ([], Decimal(0), Decimal(0)))
        url = reverse("ledger-post", args=[entry.pk])
        self.assertContains(self.client.post(url, follow=True), "Entry posted.")
        entry.refresh_from_db()
        posted_at = entry.finalized_at
        self.assertContains(self.client.post(url, follow=True), "This entry is already posted.")
        entry.refresh_from_db()
        self.assertEqual(entry.finalized_at, posted_at)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        self.assertEqual(entry.lines.count(), 3)
        self.assertEqual(trial_balance(self.company, self.period)[1:], (Decimal("110000"), Decimal("110000")))
        self.assertContains(self.client.get(reverse("ledger-period", args=[self.period.pk])), entry.reference)

    def test_unbalanced_or_stale_draft_remains_unposted(self):
        entry = self.draft_entry()
        line = entry.lines.get(side=LedgerLine.Side.CREDIT)
        LedgerLine.objects.filter(pk=line.pk).update(amount=Decimal("110001"))
        url = reverse("ledger-post", args=[entry.pk])
        self.assertContains(self.client.post(url, follow=True), "Debits and credits must balance.")
        LedgerLine.objects.filter(pk=line.pk).update(amount=Decimal("110000"))
        Document.objects.filter(pk=self.document.pk).update(revision=self.document.revision + 1)
        self.assertContains(self.client.post(url, follow=True),
                            "Choose a current approved purchase invoice without a related change.")
        entry.refresh_from_db()
        self.assertEqual(entry.status, LedgerEntry.Status.DRAFT)

    def test_closed_period_and_wrong_date_are_rejected(self):
        later = LedgerPeriod.objects.create(company=self.company, name="December",
                                            start=date(2026, 12, 1), end=date(2026, 12, 31))
        self.assertContains(self.request_draft(period=later.pk), "Choose an open period that includes the posting date.")
        self.assertRedirects(self.client.post(reverse("ledger-close-period", args=[self.period.pk]), {"confirm": "on"}),
                             reverse("ledger-settings"))
        self.assertContains(self.request_draft(), "Select a valid choice.")
        self.assertFalse(LedgerEntry.objects.exists())

    def test_cancel_preserves_the_draft_and_allows_replacement(self):
        entry = self.draft_entry()
        close = reverse("ledger-close-period", args=[self.period.pk])
        self.assertContains(self.client.post(close, {"confirm": "on"}, follow=True),
                            "Post or cancel all drafts before closing the period.")
        self.client.post(reverse("ledger-cancel", args=[entry.pk]))
        self.assertEqual(self.request_draft().status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.status, LedgerEntry.Status.CANCELED)
        self.assertEqual(entry.finalized_by, self.user)
        self.assertEqual(LedgerEntry.objects.count(), 2)

    def test_reversal_leaves_original_and_swaps_its_amounts_once(self):
        entry = self.draft_entry()
        self.client.post(reverse("ledger-post", args=[entry.pk]))
        url = reverse("ledger-reverse", args=[entry.pk])
        values = {"period": self.period.pk, "posting_date": "2026-11-25", "reason": "Supplier amount review"}
        self.assertContains(self.client.post(url, {**values, "posting_date": "2026-11-24"}),
                            "The reversal date cannot precede the original posting date.")
        result = self.client.post(url, values, follow=True)
        reversal = LedgerEntry.objects.get(reverses=entry)
        self.assertContains(result, reversal.reference)
        self.assertRedirects(self.client.post(url, values), reverse("ledger-entry", args=[reversal.pk]))
        entry.refresh_from_db()
        self.assertEqual(entry.status, LedgerEntry.Status.POSTED)
        self.assertEqual(reversal.lines.get(account=self.debit).side, LedgerLine.Side.CREDIT)
        rows, debit, credit = trial_balance(self.company, self.period)
        self.assertEqual((debit, credit), (Decimal("220000"), Decimal("220000")))
        self.assertTrue(all(row["net"] == 0 for row in rows))

    def test_processor_cannot_post_and_outside_users_cannot_read_period_or_entry(self):
        self.client.force_login(self.reviewer)
        entry = self.draft_entry()
        self.assertEqual(self.client.post(reverse("ledger-post", args=[entry.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("ledger-settings")).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("ledger-entry", args=[entry.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ledger-period", args=[self.period.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("ledger-account", args=[self.period.pk, self.debit.pk])).status_code, 404)

    def test_django_superuser_requires_a_company_owner_membership_to_post(self):
        entry = self.draft_entry()
        self.reviewer.is_superuser = True
        self.reviewer.save(update_fields=("is_superuser",))
        self.client.force_login(self.reviewer)
        detail = reverse("ledger-entry", args=[entry.pk])
        post = reverse("ledger-post", args=[entry.pk])
        self.assertNotContains(self.client.get(detail), "Post entry")
        self.assertEqual(self.client.get(reverse("ledger-settings")).status_code, 403)
        self.assertEqual(self.client.post(post).status_code, 403)
        with self.assertRaises(PermissionDenied):
            post_entry(self.company, entry, self.reviewer)

        self.client.force_login(self.user)
        self.assertContains(self.client.post(post, follow=True), "Entry posted.")

    def test_sqlite_contention_returns_conflict_and_other_errors_propagate(self):
        entry = self.draft_entry()
        post = reverse("ledger-post", args=[entry.pk])

        def fail(*args):
            error = SQLiteOperationalError("simulated sqlite error")
            error.sqlite_errorcode = code
            raise OperationalError("simulated database error") from error

        for code in (SQLITE_BUSY, SQLITE_LOCKED | (1 << 8)):
            with self.subTest(code=code), patch("register.ledger.services.post_entry", side_effect=fail):
                response = self.client.post(post)
                self.assertContains(response, "The ledger is busy.", status_code=409)
                self.assertEqual(response.headers["Retry-After"], "1")
        entry.refresh_from_db()
        self.assertEqual(entry.status, LedgerEntry.Status.DRAFT)

        code = SQLITE_READONLY
        with patch("register.ledger.services.post_entry", side_effect=fail), self.assertRaises(OperationalError):
            self.client.post(post)
