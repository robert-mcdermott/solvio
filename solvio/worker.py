"""Database-backed runner for bounded searches and model calls."""

import asyncio
import logging
from contextlib import aclosing
from datetime import timedelta
from time import monotonic

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import DatabaseError, close_old_connections
from django.utils import timezone

from .access import role_for, visible_threads
from .agent import run
from .catalog import routes
from .labs import permits
from .models import Conversation, Turn

log = logging.getLogger(__name__)


@sync_to_async
def claim():
    close_old_connections()
    waiting = Turn.objects.filter(status="running", started=None)
    candidate = waiting.values_list("pk", flat=True).first()
    if not candidate or not waiting.filter(pk=candidate).update(started=timezone.now()):
        return None
    return Turn.objects.filter(pk=candidate, status="running").first()


async def expire():
    # Never silently replay a billed request whose outcome is unknown.
    await Turn.objects.filter(
        status="running", started__lt=timezone.now() - timedelta(minutes=4)
    ).aupdate(
        status="failed", notice="The worker was interrupted. Review the partial output and retry."
    )


@sync_to_async
def authorized(turn, route):
    thread = (
        Conversation.objects.select_related("lab", "owner")
        .only("id", "owner__is_active", "lab__owner_id", "lab__policy")
        .filter(pk=turn.thread_id)
        .order_by("pk")
        .first()
    )
    if not thread or not thread.owner.is_active:
        return False
    if thread.lab_id:
        return (
            bool(role_for(thread.lab, thread.owner_id))
            and permits(thread.lab, route, turn.reasoning)
            and visible_threads(thread.owner, thread.lab).filter(pk=thread.pk).exists()
        )
    return True


async def execute(turn):
    active = Turn.objects.filter(pk=turn.pk, status="running")
    route = routes().get(turn.route)
    if (
        not route
        or (turn.provider, turn.model) != (route.provider, route.model)
        or (turn.route_fingerprint and turn.route_fingerprint != route.fingerprint)
        or not route.accepts(turn.reasoning)
    ):
        await active.aupdate(
            status="failed", notice="The configured model changed. Please submit again."
        )
        return
    if not await authorized(turn, route) or not await active.aexists():
        await active.aupdate(status="stopped", notice="Workspace access changed.")
        return
    # A one-turn selection is a boundary. Skipping across it could make a reference
    # to "study 2" silently resolve to an older, unrelated public search.
    history = []
    if turn.mode != "collection" and not turn.project_context:
        previous = Turn.objects.filter(
            thread_id=turn.thread_id,
            status="complete",
            route=turn.route,
            route_fingerprint=turn.route_fingerprint,
        ).order_by("-created")[:5]
        async for item in previous:
            if (
                item.project_origin != turn.project_origin
                or item.project_context
                or item.mode == "collection"
            ):
                break
            history.append(item)
    last_write = 0
    last_stage = None
    async with aclosing(run(turn, history, route)) as steps:
        async for snapshot in steps:
            now = monotonic()
            if (
                snapshot.status == "running"
                and last_stage == snapshot.stage
                and now - last_write < 0.12
            ):
                continue
            update = dict(
                status=snapshot.status,
                stage=snapshot.stage[:100],
                answer=snapshot.answer,
                notice=snapshot.notice,
            )
            if last_stage != snapshot.stage or snapshot.status != "running":
                update.update(
                    searches=snapshot.searches,
                    sources=snapshot.sources,
                    plan=snapshot.plan,
                    review=snapshot.review,
                )
            if not await active.aupdate(**update):
                return
            last_write, last_stage = now, snapshot.stage


async def serve():
    """Run outside request lifetimes, with atomic claims across worker processes."""
    workers = {}
    last_sweep = 0
    try:
        while True:
            try:
                if monotonic() - last_sweep > 15:
                    await expire()
                    last_sweep = monotonic()
                if workers:
                    active = {
                        key
                        async for key in Turn.objects.filter(
                            pk__in=list(workers), status="running"
                        ).values_list("pk", flat=True)
                    }
                    for key, task in list(workers.items()):
                        if task.done() or key not in active:
                            if not task.done():
                                task.cancel()
                            (result,) = await asyncio.gather(task, return_exceptions=True)
                            if isinstance(result, Exception):
                                log.error("Worker task failed (%s)", type(result).__name__)
                            del workers[key]
                while len(workers) < settings.CONCURRENCY and (turn := await claim()):
                    workers[turn.pk] = asyncio.create_task(execute(turn))
            except DatabaseError as exc:
                log.error("Queue unavailable (%s)", type(exc).__name__)
                await asyncio.sleep(2)
            await asyncio.sleep(0.4)
    finally:
        for task in workers.values():
            task.cancel()
        await asyncio.gather(*workers.values(), return_exceptions=True)
        if workers:
            await Turn.objects.filter(pk__in=list(workers), status="running").aupdate(
                status="stopped", notice="The worker shut down. Please retry."
            )
