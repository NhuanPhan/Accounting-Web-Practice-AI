import json
from contextlib import closing, contextmanager
from hashlib import file_digest
from pathlib import Path, PurePosixPath
from shutil import copyfile, copytree
from sqlite3 import connect
from tempfile import TemporaryDirectory


DATABASE = "register.sqlite3"
MEDIA = "originals"
MANIFEST = "manifest.json"


class SnapshotError(ValueError):
    pass


def media_files(media):
    if media.is_symlink():
        raise SnapshotError("Local storage must use regular files and directories.")
    for entry in media.rglob("*"):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise SnapshotError("Local storage must use regular files and directories.")
        if entry.is_file():
            yield entry


def inventory(folder):
    database = folder / DATABASE
    media = folder / MEDIA
    if database.is_symlink() or not database.is_file() or not media.is_dir():
        raise SnapshotError("The database or originals directory is missing.")
    result = {}
    for path in (database, *sorted(media_files(media))):
        with path.open("rb") as contents:
            result[path.relative_to(folder).as_posix()] = file_digest(contents, "sha256").hexdigest()
    return result


def verify_database(folder):
    files = set()
    with closing(connect((folder / DATABASE).as_uri() + "?mode=ro", uri=True)) as database:
        if database.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise SnapshotError("The SQLite integrity check failed.")
        if database.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise SnapshotError("The SQLite foreign-key check failed.")
        for query in ("SELECT original FROM register_document WHERE original <> ''",
                      "SELECT file FROM register_export WHERE file <> ''"):
            files.update(name for name, in database.execute(query))
    media = folder / MEDIA
    for name in files:
        relative = PurePosixPath(name)
        if (relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name
                or not (media / relative).is_file()):
            raise SnapshotError("An original or saved workbook referenced by SQLite is missing or invalid.")


@contextmanager
def new_bundle(destination):
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise SnapshotError("Choose a new directory under an existing parent.")
    # Build and validate next to the destination so the completed bundle can be
    # published without a cross-volume copy.
    with TemporaryDirectory(prefix=".smartledger-snapshot-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "bundle"
        stage.mkdir(mode=0o700)
        yield stage
        if destination.exists() or destination.is_symlink():
            raise SnapshotError("The destination already exists.")
        stage.rename(destination)


def create_snapshot(database, media, destination):
    database, media = database.resolve(strict=True), media.absolute()
    if not database.is_file():
        raise SnapshotError("The configured SQLite database is not a file.")
    if destination.resolve().is_relative_to(media.resolve()):
        raise SnapshotError("Store backups outside the uploaded files directory.")
    if media.is_symlink() or (media.exists() and not media.is_dir()):
        raise SnapshotError("The configured originals path is not a directory.")
    with new_bundle(destination) as stage:
        if media.exists():
            # Preserve links during copying so inventory can reject them without dereferencing.
            copytree(media, stage / MEDIA, symlinks=True)
        else:
            (stage / MEDIA).mkdir()
        with closing(connect(database.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(connect(stage / DATABASE)) as target:
                source.backup(target)
        files = inventory(stage)
        verify_database(stage)
        (stage / MANIFEST).write_text(json.dumps({"format": 1, "sha256": files}, indent=2) + "\n", encoding="utf-8")
    return len(files) - 1


def restore_snapshot(snapshot, destination):
    snapshot = snapshot.absolute()
    manifest_file = snapshot / MANIFEST
    if snapshot.is_symlink() or manifest_file.is_symlink() or not manifest_file.is_file():
        raise SnapshotError("Choose a completed local backup directory.")
    if destination.resolve().is_relative_to(snapshot.resolve()):
        raise SnapshotError("Restore into a separate directory outside the backup.")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("format") != 1 or manifest.get("sha256") != inventory(snapshot):
        raise SnapshotError("The backup inventory does not match its manifest.")
    with new_bundle(destination) as stage:
        copyfile(snapshot / DATABASE, stage / DATABASE)
        copytree(snapshot / MEDIA, stage / MEDIA, symlinks=True)
        if manifest["sha256"] != inventory(stage):
            raise SnapshotError("The restored files do not match the backup.")
        verify_database(stage)
        with closing(connect(stage / DATABASE)) as database:
            with database:
                database.execute("DELETE FROM django_session")
    return len(manifest["sha256"]) - 1
