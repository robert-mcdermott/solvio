"""Owner decisions for a saved search plan. Clients never supply executable queries."""

import json
from uuid import uuid4

from django.db import connection, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import adaptive, study_review
from .access import body, error, owned, scope
from .agent import REVIEW_WINDOW
from .audit import record
from .budget import BudgetDenied, admit
from .catalog import reviewer_route, routes
from .db_scope import bind_workspace
from .evidence import PAPER_FOCUS, matches_review, preview_search
from .labs import permits, permits_reviewer
from .models import Turn
from .search_policy import enabled_services, permitted_search, signature


def restricted():
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NOT NULL")
        return cursor.fetchone()[0]


def requeue(turn):
    # The restricted web role cannot write plan, stage or started directly.
    if restricted():
        with connection.cursor() as cursor:
            cursor.execute("SELECT public.solvio_approve_search(%s)", [turn.pk])
            return cursor.fetchone()[0]
    return Turn.objects.filter(pk=turn.pk, status="awaiting").update(
        status="running", started=None, stage="Queued", plan={**turn.plan, "checkpoint": "approved"}
    )


def revised_plan(turn, terms, available):
    """Change only the two concepts. Keep the source, basis, expiry and completed work."""
    plan = turn.plan
    if (
        not plan.get("adaptive")
        or plan.get("decision", {}).get("action") != "search"
        or plan.get("finished") != [PAPER_FOCUS]
        or not turn.searches
        or turn.retrieval is not None
        or turn.answer
    ):
        raise ValueError
    previous = plan["decision"]
    choice = adaptive.Search.model_validate({**previous, "terms": terms})
    if choice.terms != terms or adaptive.normalized(terms) == adaptive.normalized(
        previous["terms"]
    ):
        raise ValueError
    first, second = plan["steps"]
    adaptive.validate_search(
        choice, available, turn.sources, first["terms"], multi=plan.get("multiStep")
    )
    updated = {
        **plan,
        "modelTerms": plan.get("modelTerms", previous["terms"]),
        "decision": choice.model_dump(),
        "steps": [first, {**second, "terms": terms}],
        "reviewId": uuid4().hex,
    }
    updated["queries"] = preview_search(updated, available)
    return updated


def save_revision(turn, updated):
    if restricted():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.solvio_revise_followup(%s,%s,%s,%s)",
                [
                    turn.pk,
                    turn.plan["reviewId"],
                    updated["decision"]["terms"],
                    updated["queries"][1]["query"],
                ],
            )
            return cursor.fetchone()[0]
    return Turn.objects.filter(
        pk=turn.pk, status="awaiting", plan__reviewId=turn.plan["reviewId"]
    ).update(plan=updated)


def save_screening(turn, criteria, choices, count):
    if restricted():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.solvio_screen_studies(%s,%s,%s,%s::jsonb)",
                [turn.pk, turn.plan["reviewId"], criteria, json.dumps(choices)],
            )
            return cursor.fetchone()[0]
    plan = {
        **turn.plan,
        "checkpoint": "approved",
        "screening": {
            **turn.plan["screening"],
            "criteria": criteria,
            "choices": choices,
        },
    }
    waiting = Turn.objects.filter(
        pk=turn.pk, status="awaiting", plan__reviewId=turn.plan["reviewId"]
    )
    if not count:
        return waiting.update(
            status="stopped", plan=plan, notice="No studies included. Screening saved."
        )
    return waiting.update(
        status="running", stage="Queued", started=None, plan={**plan, "resumeAt": "extraction"}
    )


def invalid_reason(turn, target, lab):
    if not turn.started or turn.started + REVIEW_WINDOW <= timezone.now():
        return "Search approval expired. Submit the question again to start a new search."
    if (
        not target
        or target.fingerprint != turn.route_fingerprint
        or not target.accepts(turn.reasoning)
        or not permits(lab, target, turn.reasoning)
        or not permits_reviewer(lab, turn)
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
    revising = data.get("decision") == "revise"
    selecting = data.get("decision") == "select"
    if selecting:
        if set(data) != {"decision", "reviewId", "criteria", "choices"}:
            return error("Provide screening criteria and one decision for each eligible study.")
        criteria = data["criteria"]
        if not isinstance(criteria, str) or len(criteria) > 500:
            return error("Use up to 500 characters for screening criteria.")
    elif revising:
        if set(data) != {"decision", "reviewId", "terms"}:
            return error("Supply only two replacement terms and the current review ID.")
    elif set(data) - {"decision", "reviewId"} or data.get("decision") not in ("approve", "cancel"):
        return error("Choose whether to approve, revise or cancel this search plan.")
    lab = scope(request, lock=True)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    turn = get_object_or_404(Turn.objects.select_for_update(), pk=pk, thread__in=owned(request))
    conflict = "This search plan is no longer awaiting approval."
    if turn.status != "awaiting" or turn.plan.get("checkpoint") != "ready":
        return error(conflict, 409)

    if data.get("reviewId") != turn.plan.get("reviewId") or (
        (turn.plan.get("traceTrial") or turn.plan.get("adaptive") or "projectLink" in turn.plan)
        and not turn.plan.get("reviewId")
    ):
        return error("The search proposal changed. Review the current step.", 409)
    canceled = data["decision"] == "cancel"
    screening = "screening" in turn.plan
    if not canceled and selecting != screening:
        return error("Review the current step before continuing.", 409)
    if selecting:
        if (
            not turn.plan.get("reviewId")
            or not turn.plan.get("screenStudies")
            or not turn.plan.get("studyReview")
            or turn.mode != "investigation"
            or turn.answer
            or turn.retrieval is not None
        ):
            return error(conflict, 409)
        try:
            count = study_review.validate_selection(
                turn.sources,
                turn.plan["screening"],
                data["choices"],
                inventory="inventoryReview" in turn.plan,
            )
        except ValueError:
            return error("Decide on every eligible study and include at most five.")
    target = routes().get(turn.route)
    follow_up = (
        turn.plan.get("registration") or turn.plan.get("decision", {}).get("action") == "search"
    )
    cancel_notice = (
        "Follow-up canceled. The retrieved papers are still available."
        if follow_up
        else "Search canceled before retrieval."
    )
    if turn.plan.get("projectLink", {}).get("pmids"):
        follow_up = True
        cancel_notice = "Abstract lookup canceled. The project publication IDs are still available."
    if screening:
        cancel_notice = "Screening canceled. The retrieved papers are still available."
    reason = cancel_notice if canceled else invalid_reason(turn, target, lab)
    if reason:
        changed = Turn.objects.filter(pk=pk, status="awaiting").update(
            status="stopped", notice=reason
        )
        action = "Search plan canceled" if canceled else "Search plan invalidated"
    else:
        try:
            if not selecting or count:
                admit(lab.pk if lab else None, target, reserve=False)
                if lab and turn.reviewer and turn.reviewer["route"] != target.id:
                    admit(lab.pk, reviewer_route(turn.reviewer), reserve=False)
        except BudgetDenied as exc:
            return error(str(exc), 429)
        if selecting:
            changed = save_screening(turn, criteria.strip(), data["choices"], count)
            action = "Study screening saved"
        elif revising:
            try:
                updated = revised_plan(turn, data["terms"], enabled_services(lab))
            except ValueError:
                return error(
                    "Use two distinct follow-up concepts. Avoid operators, links and repeated searches."
                )
            changed = save_revision(turn, updated)
            action = "Follow-up terms revised"
        else:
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
