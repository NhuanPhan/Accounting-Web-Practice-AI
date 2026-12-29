from contextlib import closing
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from register.local_data import DATABASE, MEDIA, SnapshotError, create_snapshot, restore_snapshot


class LocalSnapshotTests(SimpleTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.database = self.folder / "source.sqlite3"
        self.media = self.folder / "source-files"
        self.media.mkdir()
        (self.media / "invoice.xml").write_bytes(b"synthetic invoice")
        with closing(connect(self.database)) as database, database:
            database.executescript("""
                CREATE TABLE register_document (original TEXT NOT NULL);
                CREATE TABLE register_export (file TEXT NOT NULL);
                CREATE TABLE django_session (session_key TEXT NOT NULL);
                INSERT INTO register_document VALUES ('invoice.xml');
                INSERT INTO django_session VALUES ('synthetic session');
            """)

    def test_restores_data_to_a_new_directory_and_requires_a_new_login(self):
        backup, restored = self.folder / "backup", self.folder / "restored"
        self.assertEqual(create_snapshot(self.database, self.media, backup), 1)
        (self.media / "invoice.xml").write_bytes(b"later source change")
        self.assertEqual(restore_snapshot(backup, restored), 1)
        self.assertEqual((restored / MEDIA / "invoice.xml").read_bytes(), b"synthetic invoice")
        with closing(connect(restored / DATABASE)) as database:
            self.assertEqual(database.execute("SELECT original FROM register_document").fetchall(), [("invoice.xml",)])
            self.assertEqual(database.execute("SELECT COUNT(*) FROM django_session").fetchone(), (0,))
        with closing(connect(self.database)) as database:
            self.assertEqual(database.execute("SELECT COUNT(*) FROM django_session").fetchone(), (1,))

    def test_refuses_a_changed_backup_without_creating_a_restore_directory(self):
        backup, restored = self.folder / "backup", self.folder / "restored"
        create_snapshot(self.database, self.media, backup)
        (backup / MEDIA / "invoice.xml").write_bytes(b"damaged")
        with self.assertRaisesMessage(SnapshotError, "does not match"):
            restore_snapshot(backup, restored)
        self.assertFalse(restored.exists())

    def test_refuses_missing_referenced_files_and_existing_destinations(self):
        existing = self.folder / "existing"
        existing.mkdir()
        with self.assertRaisesMessage(SnapshotError, "new directory"):
            create_snapshot(self.database, self.media, existing)
        (self.media / "invoice.xml").unlink()
        incomplete = self.folder / "incomplete"
        with self.assertRaisesMessage(SnapshotError, "referenced by SQLite"):
            create_snapshot(self.database, self.media, incomplete)
        self.assertFalse(incomplete.exists())
