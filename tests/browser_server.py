import os
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application


class QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, format, *args):
        pass


def main():
    os.environ["DJANGO_SETTINGS_MODULE"] = "tests.settings"
    application = StaticFilesHandler(get_wsgi_application())
    call_command("migrate", interactive=False, verbosity=0)

    from register.tests.fixtures import sample_xlsx

    data_dir = Path(os.environ["ACCOUNTING_DATA_DIR"])
    (data_dir / "example-invoice.xlsx").write_bytes(sample_xlsx())
    with make_server("127.0.0.1", 0, application, handler_class=QuietRequestHandler) as server:
        print(f"SMARTLEDGER_TEST_URL=http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
