from django.core.management.base import BaseCommand, CommandError

from solvio.library_storage import remove
from solvio.models import LibraryRemoval


class Command(BaseCommand):
    help = "Retry pending research file deletions for the configured storage location."

    def handle(self, **options):
        failed = sum(not remove(ticket) for ticket in LibraryRemoval.objects.all().iterator())
        if failed:
            raise CommandError(f"{failed} pending removals. Check library location and access.")
        self.stdout.write("No outstanding file deletions.")
