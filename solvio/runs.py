"""Private, workspace-scoped run monitoring. Keep the lab audit log separate."""

from uuid import UUID

from django.db import connection, transaction
from django.db.models import Count, F, Q, Window
from django.db.models.fields.json import KT
from django.db.models.functions import Substr
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import claim_audit, conclusion_audit, watch_reads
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
    fields = ["sources", "searches"]
    if request.GET.get("review") == "1":
        fields.extend(["review", "plan", "status", "answer"])
    result = (
        visible_runs(request)
        .filter(pk=pk, status__in=("complete", "stopped", "failed"))
        .values(*fields)
        .first()
    )
    if not result or not result["searches"]:
        raise Http404
    if "review" in result:
        conclusion_audit.withhold_draft(result)
        claim_audit.attach(result)
        for key in ("plan", "status", "answer"):
            result.pop(key)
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
            "unread": runs.filter(Turn.UNREAD).count() + watch_reads.pending(request).count(),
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
        set(params) - {"status", "project", "before", "plans"}
        or params.get("plans", "1") != "1"
        or any(len(params.getlist(k)) != 1 for k in params)
        or (group != "all" and group not in GROUPS)
    ):
        return error("Check the research activity filters.")

    if "plans" in params:
        runs = runs.filter(mode="investigation", plan__orchestrated=True)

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


def study_hint(row):
    """Only fixed descriptions leave the chat. Never copy notes or measurements."""
    recorded = row.pop("recorded")
    scheduled = row.pop("scheduled")
    passed = row.pop("passed")
    retry = row.pop("retryable")
    if not row["release"]:
        return ""
    if row["status"] == "failed":
        if passed is False:
            return "Study checks failed. Review the flagged records in chat."
        if retry is True:
            return "The service was unavailable. Check retry options in chat."
        return "Open the study to review the failed check."
    if not isinstance(recorded, list):
        return ""
    labels = {
        "direction": "Estimate reversed direction",
        "interval": "Interval coverage of the null changed",
        "threshold": "Change threshold reached",
    }
    hints = [label for key, label in labels.items() if key in recorded]
    if recorded and isinstance(scheduled, list):
        if not scheduled:
            hints.append("No alert at scheduled visit times")
        elif scheduled == recorded:
            hints.append("Same rules at scheduled visit times")
        else:
            hints.append("Different rules at scheduled visit times")
    return " · ".join(hints)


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
            release=KT("plan__studyRelease__label"),
            scale=KT("plan__studyRelease__sensitivity__scaleCheck__note"),
            recorded=F("plan__studyRelease__alertReview__recorded"),
            scheduled=F("plan__studyRelease__alertReview__scheduled"),
            passed=F("plan__studyRelease__validation__passed"),
            retryable=F("plan__studyRelease__retryable"),
            total=Window(Count("pk")),
        )[:PAGE_SIZE]
    )
    total = rows[0]["total"] if rows else 0
    for row in rows:
        del row["total"]
        if hint := study_hint(row):
            row["studyHint"] = hint
        if row.pop("scale"):
            row["scaleReview"] = True
        if not row["release"]:
            del row["release"]
    digests, n = watch_reads.alerts(request, PAGE_SIZE)
    rows.extend(digests)
    rows.sort(key=lambda item: (item["unread_since"], item["id"]), reverse=True)
    return JsonResponse(
        {"items": rows[:PAGE_SIZE], "unread": total + n}, headers={"Cache-Control": "no-store"}
    )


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
    watches = {}
    for item in pending:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("id"), str)
            or not isinstance(item.get("status"), str)
        ):
            return error("Invalid notification.")
        try:
            key = UUID(item["id"])
        except ValueError:
            return error("Invalid notification ID.")
        if key in items or key in watches:
            return error("Choose each notification once.")
        if item["status"] == "watch":
            if (
                set(item) != {"id", "status", "delivered"}
                or type(item["delivered"]) is not int
                or item["delivered"] <= 0
            ):
                return error("Invalid digest.")
            watches[key] = item["delivered"]
        elif set(item) == {"id", "status"} and item["status"] in Turn.NOTIFIABLE:
            items[key] = item["status"]
        else:
            return error("Invalid notification.")
    # A delayed read of a plan must never clear a newer answer on the same run.
    if items:
        clear_unread(runs, items)
    if watches:
        for watch in (
            watch_reads.pending(request).filter(pk__in=watches).only("delivered").order_by("id")
        ):
            if watches[watch.pk] == watch.delivered:
                watch_reads.mark(request.user, watch)
    return JsonResponse(
        {"unread": runs.filter(Turn.UNREAD).count() + watch_reads.pending(request).count()},
        headers={"Cache-Control": "no-store"},
    )
