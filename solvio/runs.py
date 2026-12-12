"""Private, workspace-scoped run monitoring. Keep the lab audit log separate."""

from uuid import UUID

from django.db.models import Count, F, Q
from django.db.models.functions import Substr
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .access import error, owned, projects, scope, workspace_transaction
from .models import Turn

PAGE_SIZE = 20
GROUPS = {
    "running": ("running",),
    "awaiting": ("awaiting",),
    "complete": ("complete",),
    "ended": ("failed", "stopped"),
}


def visible_runs(request):
    scope(request)  # Reject invalid lab headers even for an anonymous SQLite request.
    return Turn.objects.filter(thread__in=owned(request))


@require_GET
@workspace_transaction
def open_runs(request):
    # At most one open turn per thread. No prompts or results in sidebar polling.
    rows = (
        visible_runs(request)
        .filter(status__in=("running", "awaiting"))
        .order_by()
        .values_list("thread_id", "status")
    )
    return JsonResponse(
        {"open": {str(key): state for key, state in rows}}, headers={"Cache-Control": "no-store"}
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

    totals = dict(
        runs.order_by().values("status").annotate(total=Count("pk")).values_list("status", "total")
    )
    counts = {
        label: sum(totals.get(status, 0) for status in states) for label, states in GROUPS.items()
    }
    counts["all"] = sum(totals.values())
    if group != "all":
        runs = runs.filter(status__in=GROUPS[group])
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
