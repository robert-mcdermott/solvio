import asyncio

from django.core.management.base import BaseCommand

from solvio.worker import serve


class Command(BaseCommand):
    help = "Run Solvio research jobs independently of the web server."

    def handle(self, *args, **options):
        try:
            asyncio.run(serve())
        except KeyboardInterrupt:
            pass
