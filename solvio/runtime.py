"""FastAPI stream gateway. Session identity and row visibility belong to the control plane."""

import asyncio
import json
from contextlib import asynccontextmanager
from time import monotonic
from uuid import UUID

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import get_user
from django.contrib.sessions.backends.db import SessionStore
from django.db import close_old_connections
from django.http import Http404, HttpRequest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import claim_audit, conclusion_audit, papers, trial_comparison
from .access import owned, workspace_transaction
from .models import Turn
from .oidc import session_valid
from .worker import serve


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(serve()) if settings.INLINE_WORKER else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


runtime = FastAPI(
    title="Solvio runtime", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
)
runtime.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.ALLOWED_HOSTS)


@sync_to_async
def snapshot(session_key, run_id, evidence, lab=None):
    close_old_connections()
    request = HttpRequest()
    request.session = SessionStore(session_key)
    request.user = get_user(request)
    if not session_valid(request):
        return None
    if lab is not None:
        request.META["HTTP_X_SOLVIO_LAB"] = lab
    try:
        return read_snapshot(request, run_id, evidence)
    except Http404:
        return None


@workspace_transaction
def read_snapshot(request, run_id, evidence):
    fields = ["stage", "answer", "notice", "status", "plan", "review", "usage"]
    if evidence:
        fields.extend(["sources", "searches"])
    query = Turn.objects.filter(pk=run_id, thread__in=owned(request))
    row = query.values(*fields, unread=Turn.UNREAD).first()
    conclusion_audit.withhold_draft(row)
    if row and row["status"] == "running":
        row["plan"] = papers.light(row["plan"])
    if (
        row
        and row["status"] == "complete"
        and row["plan"].get("pipelineReview", {}).get("action") == "execute"
    ):
        row["attachment"] = query.values_list("attachment", flat=True).first()
    if (
        row
        and row["status"] == "complete"
        and (row["plan"].get("registration") or row["plan"].get("multiStep"))
    ):
        if not evidence:
            saved = query.values("sources", "searches").first()
            if not saved:
                return None
            row.update(saved)
        row["id"] = UUID(str(run_id))
        claim_audit.attach(row)
        trial_comparison.attach([row])
        row.pop("id")
    return row


@runtime.get("/api/runs/{run_id}/events")
async def events(run_id: UUID, request: Request):
    cookie = request.cookies.get(settings.SESSION_COOKIE_NAME)
    lab = request.query_params.get("lab")
    first = await snapshot(cookie, run_id, True, lab)
    if first is None:
        raise HTTPException(404)

    async def updates():
        # Each connection starts with an absolute snapshot, then only changed text.
        row = first
        previous = {}
        has_records = False
        last_sent = monotonic()
        while row:
            if row != previous:
                payload = row.copy()
                if previous and row["answer"].startswith(previous["answer"]):
                    payload["delta"] = payload.pop("answer")[len(previous["answer"]) :]
                yield "data: " + json.dumps(payload) + "\n\n"
                if row["status"] != "running":
                    return
                last_sent = monotonic()
                previous = row
                # Keep polling until all evidence sets are available, even if the first
                # papers were already visible at a follow-up approval.
                plan = row["plan"]
                waiting = (
                    plan.get("registration") or plan.get("decision", {}).get("action") == "search"
                ) and not any(
                    s.get("focus") == plan["steps"][-1]["focus"] for s in row.get("searches", [])
                )
                if plan.get("orchestrated"):
                    waiting = not plan.get("stopReason")
                # A PDF gets its title, and an updated answer more papers, while it is read.
                waiting = waiting or "more" in plan or bool("comparison" in plan and plan.get("pdfs"))
                has_records = has_records or (bool(row.get("sources")) and not waiting)
            elif monotonic() - last_sent > 12:
                yield ": keep-alive\n\n"
                last_sent = monotonic()
            await asyncio.sleep(0.25)
            row = await snapshot(cookie, run_id, not has_records, lab)
        yield 'data: {"revoked":true}\n\n'

    return StreamingResponse(
        updates(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "X-Content-Type-Options": "nosniff",
        },
    )
