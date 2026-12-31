from django.core.management.base import BaseCommand, CommandError

from solvio.library_storage import remove
from solvio.models import LibraryRemoval
from solvio.research_files import purge


class Command(BaseCommand):
    help = "Remove files whose restore period is over and retry pending deletions."

    def handle(self, **options):
        if count := purge():
            self.stdout.write(f"Removed {count} deleted files whose restore period is over.")
        failed = sum(not remove(ticket) for ticket in LibraryRemoval.objects.all().iterator())
        if failed:
            raise CommandError(f"{failed} pending removals. Check library location and access.")
        self.stdout.write("No outstanding file deletions.")
