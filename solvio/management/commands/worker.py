import asyncio
import signal
from contextlib import suppress

from django.core.management.base import BaseCommand

from solvio.worker import serve


async def run():
    """Service managers and containers stop a process with SIGTERM. Save the open questions first."""
    task = asyncio.current_task()

    def stop():
        # A repeated signal must not interrupt the saving.
        if not task.cancelling():
            task.cancel()

    # Windows has no such handlers.
    with suppress(NotImplementedError):
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop)
    await serve()


class Command(BaseCommand):
    help = "Run Solvio research jobs independently of the web server."

    def handle(self, *args, **options):
        with suppress(KeyboardInterrupt, asyncio.CancelledError):
            asyncio.run(run())
