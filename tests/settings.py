import os
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

# Set the environment before importing app settings so production DB or storage
# variables cannot take effect even during test startup.
test_data_dir = os.environ.get("SMARTLEDGER_TEST_DATA_DIR")
if test_data_dir:
    requested_directory = Path(test_data_dir).resolve()
    if (requested_directory.parent != Path(gettempdir()).resolve()
            or not requested_directory.name.startswith("smartledger-e2e-")):
        raise ValueError("Use the temporary directory created by the browser test runner.")
    test_data_dir = str(requested_directory)
else:
    temporary_data = TemporaryDirectory(prefix="smartledger-test-")
    test_data_dir = temporary_data.name

os.environ.update({
    "ACCOUNTING_DATA_DIR": test_data_dir,
    "ACCOUNTING_DB_HOST": "",
    "ACCOUNTING_S3_BUCKET": "",
    "DJANGO_DEBUG": "1",
    "DJANGO_ALLOWED_HOSTS": "127.0.0.1,localhost,testserver",
    "DJANGO_BEHIND_HTTPS_PROXY": "0",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "",
    "DJANGO_SECRET_KEY": "smartledger-automated-tests-local-only",
    "DJANGO_USE_WHITENOISE": "0",
})

from accounting.settings import *  # noqa: F403, E402
