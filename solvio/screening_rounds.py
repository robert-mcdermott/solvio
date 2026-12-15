"""Independent human screening of an explicitly shared project snapshot."""

from uuid import UUID

from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from . import cohort_reviews, screening_conflicts, study_review
from .access import body, error, projects, workspace_transaction, writable
from .audit import record
from .models import ScreeningResolution
from .runs import visible_runs
from .screening_synthesis import RoundSet, combine, disputed, final_choices, single


def agreement(first, second):
    """Binary inclusion agreement on jointly decided records, before reconciliation."""
    both_in = both_out = first_only = second_only = deferred = reason_differences = 0
    for uid, left in first.items():
        right = second[uid]
        if "Defer" in (left, right):
            deferred += 1
        elif left == right == "Include":
            both_in += 1
        elif left == "Include":
            first_only += 1
        elif right == "Include":
            second_only += 1
        else:
            both_out += 1
            reason_differences += left != right
    n = len(first) - deferred
    agreed = both_in + both_out
    expected = (both_in + first_only) * (both_in + second_only) + (both_out + first_only) * (
        both_out + second_only
    )
    return {
        "decided": n,
        "agreed": agreed,
        "deferred": deferred,
        "bothIn": both_in,
        "bothOut": both_out,
        "firstOnly": first_only,
        "secondOnly": second_only,
        "differentReasons": reason_differences,
        "kappa": (agreed * n - expected) / (n * n - expected) if n * n != expected else None,
    }


EXCLUSIONS = [x for x in study_review.EXCLUSIONS if x != "Five-study limit"]


def resolve(request, item):
    if not item.submitted or hasattr(item, "resolution") or not (required := disputed(item)):
        return error("No unresolved decisions. Reopen the screening.", 409)
    data = body(request)
    decisions = data.get("decisions")
    if (
        set(data) != {"decisions"}
        or not isinstance(decisions, dict)
        or set(decisions) != set(required)
    ):
        return error(
            "Resolve every deferred paper and every difference, leaving agreements intact."
        )
    for decision in decisions.values():
        if (
            not isinstance(decision, dict)
            or set(decision) != {"choice", "reason"}
            or decision["choice"] not in ["Include", *EXCLUSIONS]
            or not isinstance(decision["reason"], str)
            or not 1 <= len(decision["reason"].strip()) <= 500
        ):
            return error(
                "Choose inclusion or an exclusion category and explain each decision in 1–500 characters."
            )
        decision["reason"] = decision["reason"].strip()
    ScreeningResolution.objects.create(
        screening=item, resolver=request.user.username, decisions=decisions
    )


def summary(item, actor):
    return {
        "id": item.pk,
        "created": item.created,
        "question": item.question,
        "submitted": item.submitted,
        "mine": item.author == actor,
        "pending": len(disputed(item)) if item.submitted and not hasattr(item, "resolution") else 0,
    }


def detail(item, actor):
    result = {**summary(item, actor), "papers": item.papers, "options": EXCLUSIONS}
    result["sharedCriteria"] = item.shared_criteria
    if item.submitted:
        result.update(
            disputed=disputed(item),
            first=item.first,
            second=item.second,
            agreement=agreement(item.first["choices"], item.second["choices"]),
        )
        if resolution := getattr(item, "resolution", None):
            result["resolution"] = {
                "name": resolution.resolver,
                "created": resolution.created,
                "decisions": resolution.decisions,
            }
        if choices := final_choices(item):
            result["final"] = choices
            snapshot = single(item, choices, include_audit=True)
            snapshot.pop("papers")
            result.update(snapshot)
    return JsonResponse(result, headers={"Cache-Control": "no-store"})


def share(request, project, data):
    try:
        origin = UUID(data["run"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return error("Choose a saved screening from this project.")
    run = get_object_or_404(
        visible_runs(request),
        pk=origin,
        thread__project=project,
        project_origin=project.pk,
        mode="investigation",
        status__in=["complete", "failed", "stopped"],
        plan__has_key="inventoryReview",
        plan__screening__has_key="choices",
    )
    criteria = data.get("sharedCriteria", "")
    if not isinstance(criteria, str) or len(criteria) > 1000:
        return error("Shared eligibility criteria must be at most 1,000 characters.")
    if set(data) - {"run", "sharedCriteria"} or project.screenings.filter(origin=origin).exists():
        return error("This screening is already in the project. Open Screening to review it.", 409)
    if project.screenings.count() >= 100:
        return error("This project already has 100 shared screenings.")
    pending = run.plan["screening"].copy()
    choices = pending.pop("choices")
    pending.pop("criteria", None)
    try:
        study_review.validate_selection(run.sources, pending, choices, inventory=True)
        papers = []
        first = {}
        for n in pending["eligible"]:
            uid = run.plan["inventoryReview"]["pmids"][n - 1]
            source = run.sources[n - 1]
            if source["key"] != "PMID " + uid or uid in first:
                raise ValueError
            papers.append({"pmid": uid, "title": source["title"], "excerpt": source["excerpt"]})
            first[uid] = choices[str(n)]
    except (ValueError, TypeError, KeyError, IndexError):
        return error("The original screening could not be verified.", 409)
    return project.screenings.create(
        origin=origin,
        author=request.user.pk,
        question=run.question,
        shared_criteria=criteria.strip(),
        papers=papers,
        first={
            "name": request.user.username,
            "choices": first,
            "assisted": bool(run.plan.get("suggestions")),
        },
    )


@require_http_methods(["POST"])
@workspace_transaction
@transaction.atomic
def preview(request, pk):
    lab = writable(request)
    if not lab:
        raise Http404
    project = get_object_or_404(projects(request), pk=pk)
    try:
        selection = RoundSet.model_validate(body(request))
        data = combine(project, selection.ids, include_audit=True)
        screening_conflicts.annotate(project, data)
    except (KeyError, TypeError, ValueError, AttributeError):
        return error("Choose two to ten different finalized screenings from this project.", 409)
    record(
        lab,
        request.user,
        "Screenings compared",
        project=str(pk),
        screenings=[str(key) for key in selection.ids],
        records=data["unique"],
    )
    return JsonResponse(data, headers={"Cache-Control": "no-store"})


@require_http_methods(["POST"])
@workspace_transaction
@transaction.atomic
def review_conflict(request, pk):
    lab = writable(request)
    if not lab:
        raise Http404
    project = get_object_or_404(projects(request), pk=pk)
    try:
        data = screening_conflicts.Review.model_validate(body(request))
    except ValueError:
        return error("Choose a review action and enter a reason of 1–500 characters.")
    try:
        pool = combine(project, data.ids, include_audit=True)
        conflict = screening_conflicts.annotate(project, pool)[data.fingerprint]
        reviews = conflict["reviews"]
        revision = reviews[0]["revision"] if reviews else 0
        if conflict["pmid"] != data.pmid or data.revision != revision:
            raise ValueError
        with transaction.atomic():
            saved = project.conflict_reviews.create(
                fingerprint=data.fingerprint,
                revision=revision + 1,
                reviewer=request.user.username,
                action=data.action,
                rationale=data.rationale,
            )
    except (IntegrityError, KeyError, TypeError, ValueError, AttributeError):
        return error("The screenings or review changed. Reopen the preview before saving.", 409)
    record(
        lab,
        request.user,
        "Screening conflict reviewed",
        project=str(pk),
        review=str(saved.pk),
        revision=saved.revision,
    )
    return JsonResponse(screening_conflicts.serialize(saved), headers={"Cache-Control": "no-store"})


def assessment_pool(project, ids):
    if len(ids) > 1:
        return combine(project, ids)
    item = get_object_or_404(project.screenings.select_related("resolution"), pk=ids[0])
    choices = final_choices(item)
    if not choices:
        raise ValueError
    return single(item, choices)


@require_http_methods(["POST"])
@workspace_transaction
@transaction.atomic
def assess_cohort(request, pk):
    lab = writable(request)
    if not lab:
        raise Http404
    project = get_object_or_404(projects(request), pk=pk)
    try:
        data = cohort_reviews.Assessment.model_validate(body(request))
        snapshot = assessment_pool(project, data.ids)
        if data.version != snapshot["version"]:
            return error("Review data changed. Reopen the screening before saving.", 409)
        with transaction.atomic():
            saved = cohort_reviews.save(
                project, snapshot["papers"], snapshot, data, request.user.username
            )
    except IntegrityError:
        return error("Another reviewer saved this pair. Reopen the screening.", 409)
    except (KeyError, TypeError, ValueError, AttributeError):
        return error(
            "Choose a flagged pair, one passage from each paper and a rationale of 1–500 characters."
        )
    record(
        lab,
        request.user,
        "Cohort assessed",
        project=str(pk),
        assessment=str(saved.pk),
        revision=saved.revision,
    )
    updated = assessment_pool(project, data.ids)
    return JsonResponse(
        {"version": updated["version"], "cohortReviews": updated["cohortReviews"]},
        headers={"Cache-Control": "no-store"},
    )


@require_http_methods(["GET", "POST", "PATCH", "DELETE"])
@workspace_transaction
@transaction.atomic
def screenings(request, pk, key=None):
    lab = writable(request, owner_only=request.method == "DELETE")
    if not lab:
        raise Http404
    project = get_object_or_404(projects(request), pk=pk)
    actor = request.user.pk
    if request.method == "GET":
        if key:
            return detail(get_object_or_404(project.screenings, pk=key), actor)
        items = project.screenings.select_related("resolution").defer(
            "papers", "resolution__decisions"
        )
        return JsonResponse(
            {"items": [summary(item, actor) for item in items]},
            headers={"Cache-Control": "no-store"},
        )
    if key is None:
        if request.method != "POST":
            raise Http404
        item = share(request, project, body(request))
        if isinstance(item, JsonResponse):
            return item
        event = "Screening shared"
    else:
        item = get_object_or_404(project.screenings, pk=key)
        if request.method == "DELETE":
            item.delete()
            record(lab, request.user, "Screening removed", project=str(pk), screening=str(key))
            return JsonResponse({"ok": True})
        if request.method == "PATCH":
            if failure := resolve(request, item):
                return failure
            record(
                lab,
                request.user,
                "Screening resolved",
                project=str(pk),
                screening=str(key),
                records=len(disputed(item)),
            )
            return detail(item, actor)
        if actor == item.author:
            return error("A different project editor must submit the second review.", 403)
        data = body(request)
        choices = data.get("choices")
        allowed = ["Include", "Defer", *EXCLUSIONS]
        if (
            set(data) != {"choices"}
            or not isinstance(choices, dict)
            or set(choices) != {p["pmid"] for p in item.papers}
            or any(value not in allowed for value in choices.values())
        ):
            return error("Submit one independent decision for every listed paper.")
        item.second = {"name": request.user.username, "choices": choices}
        item.submitted = timezone.now()
        if not project.screenings.filter(pk=key, submitted__isnull=True).update(
            second=item.second, submitted=item.submitted
        ):
            return error("Another reviewer already submitted. Reopen the results.", 409)
        event = "Independent screening saved"
    record(
        lab, request.user, event, project=str(pk), screening=str(item.pk), records=len(item.papers)
    )
    return detail(item, actor)
