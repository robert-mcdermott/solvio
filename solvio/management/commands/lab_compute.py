"""Run independently of HTTP requests and model workers."""

import time
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, close_old_connections

from solvio.compute_service import cycle


class Command(BaseCommand):
    help = "Advance approved shared statistical pipelines through the private runner."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once", action="store_true", help="Reconcile pending jobs once and exit"
        )

    def handle(self, *args, **options):
        try:
            if any(str(UUID(v)) != v for v in settings.COMPUTE_LABS):
                raise ValueError
        except ValueError:
            raise CommandError("Set SOLVIO_COMPUTE_LABS to comma-separated lab UUIDs.") from None
        try:
            self.run(options["once"])
        except KeyboardInterrupt:
            # Ctrl+C is the normal way to stop.
            return

    def run(self, once):
        while True:
            close_old_connections()
            try:
                cycle()
            except OperationalError:
                if once:
                    raise
                self.stderr.write("Database unavailable. Retrying pending jobs.")
            if once:
                return
            time.sleep(2)
