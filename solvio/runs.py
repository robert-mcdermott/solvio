"""Private, workspace-scoped run monitoring. Keep the lab audit log separate."""

from uuid import UUID

from django.db import connection, transaction
from django.db.models import Count, F, Q, Window
from django.db.models.functions import Substr
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .access import body, error, owned, projects, scope, workspace_transaction
from .models import Turn

PAGE_SIZE = 20
GROUPS = {
    "running": Q(status="running"),  # Combined filter retained for API clients.
    "queued": Q(status="running", started=None),
    "active": Q(status="running", started__isnull=False),
    "awaiting": Q(status="awaiting"),
    "complete": Q(status="complete"),
    "ended": Q(status__in=("failed", "stopped")),
}


def visible_runs(request):
    scope(request)  # Reject invalid lab headers even for an anonymous SQLite request.
    return Turn.objects.filter(thread__in=owned(request))


@require_GET
@workspace_transaction
def evidence(request, pk):
    """Recheck access to the saved search before exporting the visible table."""
    result = (
        visible_runs(request)
        .filter(pk=pk, status__in=("complete", "stopped", "failed"))
        .values("sources", "searches")
        .first()
    )
    if not result or not result["searches"]:
        raise Http404
    return JsonResponse(result, headers={"Cache-Control": "no-store"})


@require_GET
@workspace_transaction
def open_runs(request):
    # At most one open turn per thread. No prompts or results in sidebar polling.
    runs = visible_runs(request)
    rows = (
        runs.filter(status__in=("running", "awaiting"))
        .order_by()
        .values_list("thread_id", "status", "plan__reviewId")
    )
    reviews = {str(key): token for key, state, token in rows if state == "awaiting" and token}
    return JsonResponse(
        {
            "open": {str(key): state for key, state, _ in rows},
            **({"reviews": reviews} if reviews else {}),
            "unread": runs.filter(Turn.UNREAD).count(),
        },
        headers={"Cache-Control": "no-store"},
    )


@require_GET
@workspace_transaction
def history(request):
    runs = visible_runs(request)
    params = request.GET
    group = params.get("status", "all")
    if (
        set(params) - {"status", "project", "before"}
        or any(len(params.getlist(k)) != 1 for k in params)
        or (group != "all" and group not in GROUPS)
    ):
        return error("Check the research activity filters.")

    if "project" in params:
        try:
            project = UUID(params["project"])
        except ValueError:
            return error("Choose a valid project.")
        runs = runs.filter(thread__project_id__in=projects(request).filter(pk=project))

    # Look up the cursor within the same visibility boundary. A status transition
    # between page requests must not invalidate the ordering key.
    boundary = None
    if "before" in params:
        try:
            key = UUID(params["before"])
        except ValueError:
            return error("Invalid activity cursor.")
        boundary = runs.filter(pk=key).values_list("created", "id").first()
        if not boundary:
            return error("This page changed. Return to the newest activity.", 409)

    counts = runs.aggregate(
        all=Count("pk"),
        **{label: Count("pk", filter=condition) for label, condition in GROUPS.items()},
    )
    if group != "all":
        runs = runs.filter(GROUPS[group])
    if boundary:
        when, key = boundary
        runs = runs.filter(Q(created__lt=when) | Q(created=when, pk__lt=key))

    # Project only the fields displayed by the center. Never load full answers,
    # attachments, model usage, evidence or in-progress retrieval buffers.
    rows = list(
        runs.order_by("-created", "-pk").values(
            "id",
            "thread_id",
            "created",
            "status",
            "stage",
            "mode",
            "model",
            queued=GROUPS["queued"],
            title=F("thread__title"),
            project=F("thread__project_id"),
            preview=Substr("question", 1, 121),
            expires=F("plan__expires"),
        )[: PAGE_SIZE + 1]
    )
    for row in rows:
        if len(row["preview"]) > 120:
            row["preview"] = row["preview"][:120] + "…"
        if row["status"] != "awaiting":
            row["expires"] = None
        if row["status"] != "running":
            row["stage"] = ""
    return JsonResponse(
        {
            "runs": rows[:PAGE_SIZE],
            "counts": counts,
            "next": rows[PAGE_SIZE - 1]["id"] if len(rows) > PAGE_SIZE else None,
        },
        headers={"Cache-Control": "no-store"},
    )


@require_GET
@workspace_transaction
def notifications(request):
    # Leave the underlying questions, plan and provider messages in the chat.
    rows = list(
        visible_runs(request)
        .filter(Turn.UNREAD)
        .order_by("-unread_since", "-pk")
        .values(
            "id",
            "thread_id",
            "status",
            "unread_since",
            title=F("thread__title"),
            total=Window(Count("pk")),
        )[:PAGE_SIZE]
    )
    total = rows[0]["total"] if rows else 0
    for row in rows:
        del row["total"]
    return JsonResponse({"items": rows, "unread": total}, headers={"Cache-Control": "no-store"})


def clear_unread(runs, items):
    # The web role may only acknowledge matching states in its own workspace.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NOT NULL")
            if cursor.fetchone()[0]:
                cursor.execute(
                    "SELECT public.solvio_acknowledge(%s::uuid[],%s::text[])",
                    [list(items), list(items.values())],
                )
                return
    matches = Q()
    for key, state in items.items():
        matches |= Q(pk=key, status=state)
    runs.filter(matches, Turn.UNREAD).update(unread_since=None)


@require_POST
@transaction.atomic
@workspace_transaction
def acknowledge(request):
    runs = visible_runs(request)
    data = body(request)
    pending = data.get("items")
    if (
        set(data) != {"items"}
        or not isinstance(pending, list)
        or not 1 <= len(pending) <= PAGE_SIZE
    ):
        return error("Choose one page of notifications or fewer.")
    items = {}
    for item in pending:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "status"}
            or not isinstance(item["id"], str)
            or item["status"] not in Turn.NOTIFIABLE
        ):
            return error("Invalid notification.")
        try:
            key = UUID(item["id"])
        except ValueError:
            return error("Invalid notification ID.")
        if key in items:
            return error("Choose each notification once.")
        items[key] = item["status"]
    # A delayed read of a plan must never clear a newer answer on the same run.
    clear_unread(runs, items)
    return JsonResponse(
        {"unread": runs.filter(Turn.UNREAD).count()}, headers={"Cache-Control": "no-store"}
    )
