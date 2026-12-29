from pathlib import Path
from sqlite3 import Error as SQLiteError

from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.management.base import BaseCommand, CommandError

from ...local_data import SnapshotError, create_snapshot, restore_snapshot


class Command(BaseCommand):
    help = "Back up local SQLite and upload files with writers stopped, or restore to a new directory."

    def add_arguments(self, parser):
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("backup").add_argument("destination", type=Path)
        restore = actions.add_parser("restore")
        restore.add_argument("snapshot", type=Path)
        restore.add_argument("destination", type=Path)

    def handle(self, *, action, destination, snapshot=None, **options):
        try:
            if action == "backup":
                config = settings.DATABASES["default"]
                if config["ENGINE"] != "django.db.backends.sqlite3" or not isinstance(default_storage, FileSystemStorage):
                    raise SnapshotError("Use this command with local SQLite and filesystem storage.")
                files = create_snapshot(Path(config["NAME"]), Path(default_storage.location), destination)
            else:
                files = restore_snapshot(snapshot, destination)
        except (OSError, SQLiteError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Verified {action}: SQLite and {files} uploaded files."))
