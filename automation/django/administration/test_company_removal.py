from django.urls import reverse
from django.utils import timezone

from register.models import Company, Document, Export, Membership, PlatformAuditEvent, ReconciliationRun, RemovedCompanyFile

from ..support.base import PlatformTestCase
from ..support.fixtures import SAMPLE


Action = PlatformAuditEvent.Action


class CompanyRemovalTests(PlatformTestCase):
    def test_owner_confirms_empty_company_removal(self):
        founder = self.open_as(self.owner)
        company = Company.objects.create(name="Empty workspace")
        url = reverse("platform-company-remove", args=[company.pk])
        self.assertEqual(founder.get(url).status_code, 403)
        Company.objects.filter(pk=company.pk).update(archived_at=timezone.now())
        self.assertEqual(self.client.get(url).status_code, 403)
        page = founder.get(url)
        self.assertFalse(page.context["contains_data"])
        confirmation = page.context["confirmation"]
        self.assertContains(founder.post(url, {
            "step": "remove", "confirmation": confirmation,
        }), "Confirm that you want to permanently remove this company.")
        self.assertTrue(Company.objects.filter(pk=company.pk).exists())
        self.assertRedirects(founder.post(url, {
            "step": "remove", "confirmation": confirmation, "confirm_remove": "yes",
        }), reverse("platform-users"))
        self.assertFalse(Company.objects.filter(pk=company.pk).exists())

    def test_removal_requires_backup_and_confirmation(self):
        _, batch = self.upload_batch(("company-original.xml", SAMPLE))
        self.client.post(reverse("batch-export", args=[batch.pk])).close()
        self.compare((110000, "2026-11-25", "0000000001", "VND", "C26DEMO", "0000123"))
        original = Document.objects.get().original
        export_file = Export.objects.get().file
        founder = self.open_as(self.owner)
        self.assertEqual(founder.post(reverse("platform-company-update", args=[self.company.pk]), {
            "action": "archive", "confirm": "on", "reason": "Closed test workspace",
        }).status_code, 302)
        url = reverse("platform-company-remove", args=[self.company.pk])
        page = founder.get(url)
        self.assertEqual(page.context["inventory"], {
            "documents": 1, "batches": 1, "exports": 1, "comparisons": 1, "transactions": 0, "ledger_entries": 0,
        })
        self.assertNotContains(page, "Remove company permanently")
        self.assertContains(founder.post(url, {"step": "remove", "confirm_remove": "yes"}),
                            "The removal confirmation expired")
        confirmed = founder.post(url, {"step": "backup", "backup": "yes"})
        self.assertContains(confirmed, "Remove company permanently")
        self.assertTrue(Company.objects.filter(pk=self.company.pk).exists())
        response = founder.post(url, {"step": "remove", "confirm_remove": "yes",
                                      "confirmation": confirmed.context["confirmation"]})
        self.assertRedirects(response, reverse("platform-users"))
        self.assertFalse(Company.objects.filter(pk=self.company.pk).exists())
        self.assertTrue(Company.objects.filter(pk=self.outsider.memberships.get().company_id).exists())
        self.assertFalse(ReconciliationRun.objects.exists())
        self.assertFalse(original.storage.exists(original.name))
        self.assertFalse(export_file.storage.exists(export_file.name))
        self.assertFalse(RemovedCompanyFile.objects.exists())
        self.reviewer.refresh_from_db()
        self.assertFalse(self.reviewer.is_active)
        self.assertFalse(Membership.objects.filter(user=self.reviewer).exists())
        self.assertTrue(PlatformAuditEvent.objects.filter(action=Action.REMOVE_COMPANY, target_name=self.company.name).exists())
