"""Owner decisions for a saved search plan. Clients never supply executable queries."""

from django.db import connection, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import body, error, owned, scope
from .agent import REVIEW_WINDOW
from .audit import record
from .budget import BudgetDenied, admit
from .catalog import routes
from .db_scope import bind_workspace
from .evidence import matches_review
from .labs import permits
from .models import Turn
from .search_policy import enabled_services, permitted_search, signature


def requeue(turn):
    # The restricted web role cannot write plan, stage or started directly.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NOT NULL")
            if cursor.fetchone()[0]:
                cursor.execute("SELECT public.solvio_approve_search(%s)", [turn.pk])
                return cursor.fetchone()[0]
    return Turn.objects.filter(pk=turn.pk, status="awaiting").update(
        status="running", started=None, stage="Queued", plan={**turn.plan, "checkpoint": "approved"}
    )


def invalid_reason(turn, target, lab):
    if not turn.started or turn.started + REVIEW_WINDOW <= timezone.now():
        return "Search approval expired. Submit the question again to start a new search."
    if (
        not target
        or target.fingerprint != turn.route_fingerprint
        or not target.accepts(turn.reasoning)
        or not permits(lab, target, turn.reasoning)
        or not permitted_search(turn.mode, turn.tools, lab)
        or signature(lab) != turn.plan.get("policy")
        or not matches_review(turn, enabled_services(lab))
    ):
        return "Model or search settings changed. Submit the question again."
    return ""


@require_POST
@transaction.atomic
def decision(request, pk):
    data = body(request)
    if (
        not isinstance(data, dict)
        or set(data) - {"decision", "reviewId"}
        or data.get("decision") not in ("approve", "cancel")
    ):
        return error("Choose whether to approve or cancel this search plan.")
    lab = scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    turn = get_object_or_404(Turn.objects.select_for_update(), pk=pk, thread__in=owned(request))
    conflict = "This search plan is no longer awaiting approval."
    if turn.status != "awaiting" or turn.plan.get("checkpoint") != "ready":
        return error(conflict, 409)

    if data.get("reviewId") != turn.plan.get("reviewId") or (
        (turn.plan.get("traceTrial") or turn.plan.get("adaptive")) and not turn.plan.get("reviewId")
    ):
        return error("The search proposal changed. Review the current step.", 409)
    canceled = data["decision"] == "cancel"
    target = routes().get(turn.route)
    follow_up = (
        turn.plan.get("registration") or turn.plan.get("decision", {}).get("action") == "search"
    )
    cancel_notice = (
        "Follow-up canceled. The retrieved papers are still available."
        if follow_up
        else "Search canceled before retrieval."
    )
    reason = cancel_notice if canceled else invalid_reason(turn, target, lab)
    if reason:
        changed = Turn.objects.filter(pk=pk, status="awaiting").update(
            status="stopped", notice=reason
        )
        action = "Search plan canceled" if canceled else "Search plan invalidated"
    else:
        try:
            admit(lab.pk if lab else None, target, reserve=False)
        except BudgetDenied as exc:
            return error(str(exc), 429)
        changed = requeue(turn)
        action = "Search plan approved"
    if not changed:
        return error(conflict, 409)
    record(
        lab,
        request.user,
        action,
        run=str(pk),
        route=turn.route,
        tools=turn.plan["sources"][-1:] if follow_up else turn.plan["sources"],
    )
    if reason and not canceled:
        return error(reason, 409)
    return JsonResponse({"ok": True})
