"""Move research files from the folder on this server to the configured bucket."""

import time
from copy import copy

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.models import Sum

from solvio import library_storage as storage
from solvio.models import LibraryUpload, LibraryVersion


def amount(size):
    for unit in ("bytes", "KiB", "MiB"):
        if size < 1024:
            return f"{size:.4g} {unit}"
        size /= 1024
    return f"{size:.4g} GiB"


def sees_everything():
    """Whether this database account sees the files of every person and lab."""
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute("SELECT row_security_active('solvio_libraryversion'::regclass)")
        return not cursor.fetchone()[0]


HIDDEN = (
    "This database account can't see every file, because of the restricted PostgreSQL profile. "
    "Use a maintenance role."
)


class Command(BaseCommand):
    help = (
        "Copy files from the folder on this server to the S3 bucket and use the copies. "
        "Solvio can keep running. You can stop this command and start it again."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true", help="Show how much there is to move, then stop."
        )

    def handle(self, **options):
        old, new = storage.folder_id(), storage.store_id()
        if old == new:
            raise CommandError("Set SOLVIO_LIBRARY_BUCKET first, then run check_storage.")
        if not sees_everything():
            raise CommandError(HIDDEN)
        waiting = LibraryVersion.objects.filter(store=old).order_by("created", "pk")
        total = waiting.aggregate(total=Sum("size"))["total"] or 0
        keys = list(waiting.values_list("pk", flat=True))
        self.stdout.write(f"{len(keys)} file versions in the folder, {amount(total)}.")
        if options["dry_run"]:
            return
        moved = done = 0
        failed, shown = [], time.monotonic()
        for key in keys:
            # Someone can delete a file while this runs.
            version = waiting.filter(pk=key).first()
            if not version:
                continue
            try:
                moved += self.move(version, new)
            except storage.ERRORS as exc:
                failed.append(key)
                self.stderr.write(f"{key} stays in the folder. {exc}")
            done += version.size
            if time.monotonic() - shown > 5:
                shown = time.monotonic()
                self.stdout.write(f"{amount(done)} of {amount(total)}")
                self.stdout.flush()
        self.stdout.write(f"Moved {moved} file versions to the bucket.")
        if arriving := LibraryUpload.objects.filter(store=old).count():
            self.stdout.write(
                f"{arriving} unfinished uploads still go to the folder. Run this again later."
            )
        if failed:
            raise CommandError(f"{len(failed)} file versions stay in the folder. See above.")
        if not arriving:
            self.stdout.write(
                f"Nothing in {storage.root()} is needed any more. Make a backup and open a few "
                "files in Solvio before you delete that folder."
            )

    def move(self, version, new):
        """Copy one version, read the copy back, and only then use it."""
        target = copy(version)
        target.store, target.multipart = new, ""
        storage.send(version, target)
        check = storage.Checked(target, sha256=version.sha256)
        try:
            while check.read():
                pass
        except storage.ERRORS as exc:
            raise OSError(
                "The copy does not match the checksum of the file. Restore the file from a backup."
            ) from exc
        finally:
            check.close()
        updated = LibraryVersion.objects.filter(pk=version.pk, store=version.store).update(
            store=new
        )
        if not updated:
            # It was deleted during the copy.
            storage.erase(target)
        return updated
