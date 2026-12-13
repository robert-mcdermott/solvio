"""Opt-in PubMed monitoring. Only explicit search terms and a date window leave Solvio."""

from datetime import timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID

import httpx
from asgiref.sync import sync_to_async
from django.contrib.auth.models import User
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from pydantic import Field

from . import evidence, watch_reads
from .access import (
    body,
    denied_projects,
    error,
    is_guest,
    limited,
    projects,
    role_for,
    scope,
    workspace_transaction,
    writable,
)
from .audit import record
from .labs import PROJECT_EXPORT
from .library import fingerprint
from .models import Lab, LiteratureWatch, Paper
from .ncbi import NCBI
from .outbound import AccessChanged, run_access
from .search_http import WATCH_LIMIT, route_for, watch_disclosure
from .search_policy import search_access
from .sources import PUBMED, TOOLS
from .tool_registry import Contract, SearchArguments

MAX_WATCHES = 8
HISTORY_LIMIT = 30
DIGEST_LIMIT = WATCH_LIMIT
LEASE = timedelta(minutes=2)
ROUTE = route_for(PUBMED, NCBI)
POLICY = sha256(repr((ROUTE, TOOLS[PUBMED], watch_disclosure(), "crdt-v2")).encode()).hexdigest()


class Subscription(SearchArguments):
    days: Literal[1, 7]
    policy: str
    approved: bool


class Action(Contract):
    id: str = Field(max_length=36)
    version: int = Field(ge=1)
    action: Literal["pause", "resume", "remove", "read", "save", "export"]
    key: str | None = None
    policy: str | None = None
    approved: bool = False


def available(lab):
    services, reviews = search_access(lab)
    return services.get(PUBMED) == NCBI and PUBMED not in reviews


def check_summary(trace):
    """Keep query reproducibility and screening totals without storing record lists."""
    fields = (
        "time",
        "from",
        "through",
        "query",
        "requests",
        "pages",
        "limit",
        "count",
        "checked",
        "error",
        "failure",
        "catchingUp",
        "retries",
    )
    result = {key: trace[key] for key in fields if key in trace}
    count = trace.get("count")
    checked = trace.get("checked")
    if trace.get("failure"):
        status = "failed"
    elif trace.get("error"):
        status = "paused"
    else:
        for key in ("kept", "added", "excludedPublications"):
            if key in trace:
                result[key] = trace[key]
        if count == 0:
            status = "empty"
        elif count is None:
            status = "unknown"
        elif checked is None:
            # Older watches recorded a cap but no actual count of returned records.
            status = "partial" if trace.get("limit", count) < count else "unknown"
        else:
            status = "partial" if checked < count else "checked"
    result["status"] = status
    return result


def history(last):
    if not last:
        return []
    return [check_summary(last), *last.get("previous", [])]


def describe(watch):
    return {
        "id": watch.pk,
        "terms": watch.terms,
        "days": watch.days,
        "version": watch.version,
        "next": watch.next_run,
        "running": bool(watch.started),
        "last": {k: v for k, v in watch.last.items() if k != "previous"},
        "history": history(watch.last),
        "success": watch.success,
        "digest": watch.digest,
        "unread": watch_reads.unread(watch),
        "through": watch.through,
        "needsApproval": watch.policy != POLICY,
    }


def save_paper(project, watch, key):
    item = next((entry for entry in watch.digest if entry["source"]["key"] == key), None)
    if not item:
        raise Http404
    source = item["source"]
    identity = fingerprint(source)
    if project.papers.filter(Q(fingerprint=identity) | Q(source__key=key)).exists():
        return "Already in the library."
    if project.papers.count() >= 200:
        return error("A project holds up to 200 papers and documents.")
    Paper.objects.create(project=project, source=source, fingerprint=identity)
    return "Added to the project library."


@require_http_methods(["GET", "POST"])
@transaction.atomic
@workspace_transaction
def watches(request, pk):
    reading = request.method == "GET"
    data = {} if reading else body(request)
    reader_action = data.get("action") in ("read", "export")
    lab = scope(request, lock=reader_action) if reading or reader_action else writable(request)
    if is_guest(request.user):
        return error("Sign in to use literature watches.", 403)
    query = projects(request)
    project = get_object_or_404(
        query if reading or reader_action else query.select_for_update(), pk=pk
    )
    headers = {"Cache-Control": "no-store"}
    if reading:
        return JsonResponse(
            {
                "items": [
                    describe(w) for w in watch_reads.annotated(project.watches.all(), request.user)
                ],
                "policy": POLICY if available(lab) else None,
                "route": watch_disclosure(),
            },
            headers=headers,
        )
    try:
        action = data.get("action")
        if action == "create":
            proposal = Subscription.model_validate({k: v for k, v in data.items() if k != "action"})
            if type(data["days"]) is not int or len(proposal.terms) != len(data["terms"]):
                raise ValueError
        else:
            proposal = Action.model_validate(data)
            watch = get_object_or_404(
                project.watches.all() if reader_action else project.watches.select_for_update(),
                pk=UUID(proposal.id),
            )
            if watch.version != proposal.version:
                return error("The watch changed. Refresh it before continuing.", 409)
    except ValueError:
        return error(
            "Check the watch and use up to four distinct search terms, each up to 55 characters."
        )
    if action == "export":
        checks = history(watch.last)
        if not checks:
            return error("This watch has no checks to export.")
        if lab:
            record(
                lab,
                request.user,
                PROJECT_EXPORT,
                project=str(pk),
                role=lab.role,
                format="watch_csv",
                watch=str(watch.pk),
                records=len(checks),
            )
        return JsonResponse({"history": checks}, headers=headers)
    if action == "read":
        watch_reads.mark(request.user, watch)
        return JsonResponse({"message": "Digest marked as seen for you."}, headers=headers)
    if action in ("create", "resume"):
        if not proposal.approved or proposal.policy != POLICY or not available(lab):
            return error("Scheduled checks require approval and direct NCBI PubMed access.", 403)
        if limited(request, "watch_schedule", 12):
            return error("Please wait before scheduling another check.", 429)
    if action == "create":
        if project.watches.count() >= MAX_WATCHES:
            return error("Each project can have up to eight watches.")
        key = sorted(term.casefold() for term in proposal.terms)
        if any(
            sorted(t.casefold() for t in terms) == key
            for terms in project.watches.values_list("terms", flat=True)
        ):
            return error("This project already watches those terms.", 409)
        watch = project.watches.create(
            terms=proposal.terms,
            days=proposal.days,
            policy=POLICY,
            authorized_by=request.user.pk,
            lab_id=project.lab_id,
            next_run=timezone.now(),
        )
        message = "First check queued."
    elif action == "remove":
        if lab and lab.role != "owner":
            return error("Only the owner can remove a watch.", 403)
        watch.delete()
        message = "Watch removed. Library papers were kept."
    elif action == "save":
        message = save_paper(project, watch, proposal.key)
        if not isinstance(message, str):
            return message
    else:
        if action == "resume":
            if watch.next_run and watch.policy == POLICY:
                return error("This watch is already active.", 409)
            watch.authorized_by = request.user.pk
            watch.policy = POLICY
            watch.next_run = timezone.now()
            changes = ["authorized_by", "policy"]
            message = "Watch resumed. Next check queued."
        else:
            if not watch.next_run:
                return error("This watch is already paused.", 409)
            watch.next_run = None
            changes = []
            message = "Watch paused."
        watch.started = None
        changes.extend(["version", "started", "next_run"])
        watch.version += 1
        watch.save(update_fields=changes)
    record(
        lab,
        request.user,
        "PubMed watch updated",
        project=str(pk),
        watch=str(watch.pk or proposal.id),
        operation=action,
        days=watch.days,
    )
    return JsonResponse({"message": message}, headers=headers)


def permitted(watch):
    if (
        watch.policy != POLICY
        or not User.objects.filter(pk=watch.authorized_by, is_active=True).exists()
    ):
        return False
    lab = None
    if watch.lab_id:
        lab = Lab.objects.filter(pk=watch.lab_id).first()
        if not lab or role_for(lab, watch.authorized_by) not in ("owner", "editor"):
            return False
        if (
            lab.owner_id != watch.authorized_by
            and denied_projects(lab, watch.authorized_by)
            .filter(project_id=watch.project_id)
            .exists()
        ):
            return False
    return available(lab)


def claim():
    close_old_connections()
    now = timezone.now()
    due = LiteratureWatch.objects.filter(next_run__lte=now).filter(
        Q(started=None) | Q(started__lt=now - LEASE)
    )
    if not due.exists():
        return None
    with transaction.atomic():
        watch = due.order_by("next_run", "id").select_for_update(skip_locked=True).first()
        if watch:
            watch.started = timezone.now()
            watch.save(update_fields=["started"])
        return watch


def current(watch):
    return LiteratureWatch.objects.filter(
        pk=watch.pk, started=watch.started, next_run__isnull=False
    )


@sync_to_async
def authorized(watch):
    # Recheck the exact approval held at claim time before every page and retry.
    unchanged = current(watch).filter(
        policy=watch.policy, authorized_by=watch.authorized_by, version=watch.version
    )
    return unchanged.exists() and permitted(watch)


def window(watch):
    end = watch.started.date()
    # Walk forward from the last committed window, including one overlap day.
    previous = watch.through or (watch.success.date() if watch.success else None)
    if previous:
        return previous - timedelta(days=1), min(end, previous + timedelta(days=7))
    first = watch.created.date() if watch.created else end
    return first - timedelta(days=watch.days), min(end, first + timedelta(days=7 - watch.days))


@transaction.atomic
def finish(watch, trace, records):
    row = current(watch).select_for_update().first()
    if not row:
        return
    now = timezone.now()
    start, end = window(watch)
    previous = history(row.last)
    row.started = None
    row.version += 1
    row.next_run = now + timedelta(days=row.days)
    if trace is None or not permitted(row):
        row.next_run = None
        row.last = {
            "time": now.isoformat(),
            "error": "Search access changed. Review before resuming.",
        }
    else:
        row.last = {"time": watch.started.isoformat(), **trace}
        if not trace.get("failure"):
            seen = set(row.seen)
            additions = []
            for source in records:
                if source["key"] not in seen:
                    additions.append({"source": source, "found": now.isoformat()})
                    seen.add(source["key"])
            row.last["added"] = len(additions)
            row.last["initial"] = row.success is None
            row.success = watch.started
            row.seen = ([item["source"]["key"] for item in additions] + row.seen)[:500]
            row.digest = (additions + row.digest)[:DIGEST_LIMIT]
            row.through = end
            if end < watch.started.date():
                row.last["catchingUp"] = True
                row.next_run = now + timedelta(minutes=15)
            if additions:
                row.last_match = now
                row.delivered += len(additions)
    # The trace, coverage log and digest commit together under the same lease.
    row.last.update(
        {
            "from": start.isoformat(),
            "through": end.isoformat(),
            "previous": previous[: HISTORY_LIMIT - 1],
        }
    )
    fields = ["version", "last", "success", "seen", "digest", "delivered", "last_match", "through"]
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT to_regprocedure('public.solvio_advance_watch(uuid,timestamptz,boolean)') IS NOT NULL"
            )
            if cursor.fetchone()[0]:
                row.save(update_fields=fields)
                cursor.execute(
                    "SELECT public.solvio_advance_watch(%s,%s,%s)",
                    [row.pk, watch.started, row.next_run is None],
                )
                if not cursor.fetchone()[0]:
                    raise DatabaseError("Watch claim expired.")
                return
    row.save(update_fields=fields + ["started", "next_run"])


async def check(watch):
    async def guard():
        return await authorized(watch)

    async def no_inference(stage):
        raise AccessChanged

    try:
        if not await guard():
            raise AccessChanged
        with run_access({PUBMED: NCBI}, frozenset(), guard, no_inference):
            async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
                trace, records = await evidence.search(
                    client, PUBMED, watch.terms, created=window(watch)
                )
    except AccessChanged:
        trace, records = None, []
    await sync_to_async(finish)(watch, trace, records)


async def poll():
    if watch := await sync_to_async(claim)():
        await check(watch)
