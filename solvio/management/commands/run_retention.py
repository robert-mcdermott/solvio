"""Run from a deployment scheduler using the web service's database profile."""

from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from solvio.models import Lab
from solvio.retention import Changed, daily_batch


class Command(BaseCommand):
    help = "Preview due daily lab chat cleanup. Use --apply to commit at most one batch per lab per UTC day."

    def add_arguments(self, parser):
        parser.allow_abbrev = False
        parser.add_argument(
            "--apply", action="store_true", help="Apply owner-authorized daily cleanup."
        )
        parser.add_argument("--lab", type=UUID, help="Limit to one lab UUID.")

    def handle(self, *args, **options):
        apply = options["apply"]
        labs = Lab.objects.filter(retention_scheduled=True, chat_hold=False)
        if options["lab"]:
            labs = labs.filter(pk=options["lab"])
        failures = processed = 0
        label = "Applied" if apply else "Dry run"
        for pk in list(labs.order_by("pk").values_list("pk", flat=True)):
            try:
                stats = daily_batch(pk, apply=apply)
            except (Changed, DatabaseError) as exc:
                failures += 1
                self.stderr.write(f"{pk} cleanup failed ({type(exc).__name__})")
                continue
            if stats is None:
                continue
            processed += 1
            self.stdout.write(
                f"{label} {pk} · {stats['chats']} chats · {stats['turns']} turns · {stats['attachments']} attachments · more={stats['more']}"
            )
        self.stdout.write(f"{label} · {processed} labs processed")
        if failures:
            raise CommandError(
                f"{failures} labs could not be processed. Check the activity log before retrying."
            )
