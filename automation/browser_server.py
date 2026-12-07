import os
from datetime import timedelta
from io import StringIO
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.utils import timezone


class QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, format, *args):
        pass


def main():
    os.environ["DJANGO_SETTINGS_MODULE"] = "automation.settings"
    application = StaticFilesHandler(get_wsgi_application())
    call_command("migrate", interactive=False, verbosity=0)

    from automation.django.support.fixtures import reconciliation_sample_xlsx, sample_workbook_register, sample_xlsx
    from register.models import Company, CompanyCreationCode, Membership
    from register.workspace.registration import hash_code

    user_model = get_user_model()
    founder = user_model.objects.create_user(
        username="evidence-system-owner", password="Synthetic-browser-test-only-2026",
        first_name="Alex", last_name="Morgan", email="alex@example.com",
    )
    member = user_model.objects.create_user(username="evidence-standard-user", password="Synthetic-browser-test-only-2026")
    call_command("platform_owner", founder.username, verbosity=0, stdout=StringIO())
    expires_at = timezone.now() + timedelta(days=7)
    CompanyCreationCode.objects.bulk_create([
        CompanyCreationCode(
            code_hash=hash_code(f"synthetic-browser-company-{index}"), issued_by=founder, expires_at=expires_at,
        )
        for index in range(1, 51)
    ])

    company = Company.objects.create(name="Example Logistics")
    Membership.objects.create(user=founder, company=company, role=Membership.Role.OWNER)
    Membership.objects.create(user=member, company=company, role=Membership.Role.PROCESSOR)

    data_dir = Path(os.environ["ACCOUNTING_DATA_DIR"])
    (data_dir / "example-invoice.xlsx").write_bytes(sample_xlsx())
    (data_dir / "invoice-register.xlsx").write_bytes(sample_workbook_register())
    (data_dir / "matching-register.xlsx").write_bytes(sample_xlsx("0000123"))
    (data_dir / "different-register.xlsx").write_bytes(reconciliation_sample_xlsx())
    (data_dir / "different-total.xlsx").write_bytes(reconciliation_sample_xlsx("VND", total=115000))
    with make_server("127.0.0.1", 0, application, handler_class=QuietRequestHandler) as server:
        print(f"SMARTLEDGER_TEST_URL=http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
