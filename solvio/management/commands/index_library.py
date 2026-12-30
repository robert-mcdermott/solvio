"""One-time, operator-initiated backfill for uploads made before discovery."""

from django.core.management.base import BaseCommand, CommandError
from django.db.models import OuterRef, Subquery

from solvio import library_storage as storage
from solvio.library_contract import MAX_SIZE
from solvio.library_metadata import column_names
from solvio.models import LibraryVersion


class Command(BaseCommand):
    help = "Index missing column metadata for current versions in the configured library."

    def handle(self, **options):
        # A larger file was indexed when it was uploaded.
        latest = LibraryVersion.objects.filter(file_id=OuterRef("file_id")).order_by("-number")
        pending = LibraryVersion.objects.filter(
            store__in=storage.stores(),
            columns__isnull=True,
            size__lte=MAX_SIZE,
            pk=Subquery(latest.values("pk")[:1]),
        )
        count = failed = 0
        for version in pending.select_related("file").iterator(chunk_size=50):
            try:
                with storage.verified_copy(version) as stream:
                    columns = column_names(version.file.name, stream)
                count += LibraryVersion.objects.filter(pk=version.pk, columns__isnull=True).update(
                    columns=columns
                )
            except storage.ERRORS:
                failed += 1
        self.stdout.write(f"Indexed {count} current file versions.")
        if failed:
            raise CommandError(f"{failed} objects could not be verified. Check storage and retry.")
