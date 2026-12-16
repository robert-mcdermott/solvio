"""Descriptive snapshots of the researcher's verified project runs across chats."""

import json
from typing import Literal
from uuid import UUID

from django.db import transaction
from django.db.models import F, Window
from django.db.models.functions import RowNumber
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import project_measurements as measurements
from .access import error, owned, projects, scope
from .audit import record
from .db_scope import bind_workspace
from .measurement_contract import Offer, Result, Submission
from .models import Turn
from .pipeline_contract import fingerprint
from .visit_contract import Hex


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run: UUID
    checksum: Hex
    label: str = Field(min_length=1, max_length=50)


class Compare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["compareMeans"]
    selections: list[Selection] = Field(min_length=2, max_length=8)
    confirmed: StrictBool
    missingReviewed: StrictBool


class Incompatible(ValueError):
    pass


def summary(turn, item, project):
    review = turn.plan["pipelineReview"]
    spec = review["spec"]
    data = measurements.read(item, for_run=False)
    projected = data.projection()
    # Historical comparisons bind the original method and input, even after
    # project notes change. Neither an active runner nor a current ticket is needed.
    if (
        review["digest"]
        != fingerprint({key: review[key] for key in ("spec", "runner", "policy", "expires")})
        or spec["project"] != str(project.pk)
        or spec["series"] != str(item.series)
        or spec["version"] != item.version
        or spec["title"] != item.title
        or spec["column"] != data.column
        or spec["unit"] != data.unit
        or spec["input"] != item.sha256
        or spec["method"] != json.loads(item.report)["method"]
        or spec.get("paired") != measurements.pairing(data, item).get("paired")
        or spec["included"] != projected.included
        or spec["excluded"] != item.rows - projected.included
    ):
        raise ValueError
    runner = Offer.model_validate(review["runner"])
    ticket = Submission(
        values=projected.values,
        input=item.sha256,
        digest=runner.digest,
        profile=runner.verify(spec["method"]),
    )
    result = Result.model_validate_json(json.dumps(review["result"], allow_nan=False)).checked(
        ticket, runner
    )
    row = {
        "run": str(turn.pk),
        "date": turn.created.isoformat(),
        "spec": spec,
        "session": result.session,
        "estimate": result.estimate,
        "interval95": result.interval95,
        "image": runner.image,
        "approval": review["digest"],
        "figure": result.sha256,
    }
    return {**row, "checksum": fingerprint(row)}


def verified(request, project, selected=None):
    # Only private runs in chats that still belong to this project qualify.
    runs = Turn.objects.filter(
        thread__in=owned(request).filter(project=project),
        project_origin=project.pk,
        mode="chat",
        status="complete",
        plan__savedAnalysis=True,
        plan__pipelineReview__action="runMean",
    )
    items = {
        str(item.pk): item
        for item in project.artifacts.filter(operation=measurements.OPERATION).defer("table")
    }
    if not items:
        return []
    if selected is not None:
        runs = runs.filter(pk__in=selected)
    else:
        # Collapse reruns before fetching the large histograms. There are at
        # most 50 saved artifact revisions per project.
        runs = (
            runs.filter(plan__pipelineReview__spec__artifact__in=list(items))
            .annotate(
                position=Window(
                    RowNumber(),
                    partition_by=F("plan__pipelineReview__spec__artifact"),
                    order_by=[F("created").desc(), F("id").desc()],
                )
            )
            .filter(position=1)
        )
    rows = []
    for turn in (
        runs.only("id", "created", "plan").order_by("-created", "-id").iterator(chunk_size=4)
    ):
        try:
            key = turn.plan["pipelineReview"]["spec"]["artifact"]
            rows.append(summary(turn, items[key], project))
        except (KeyError, TypeError, ValueError, AttributeError, OSError):
            continue
    return rows


@require_GET
@transaction.atomic
def inventory(request, pk):
    if not measurements.local(request):
        return error("Open an editable local project.", 403)
    lab = scope(request, lock=True)
    if lab and lab.role not in ("owner", "editor"):
        return error("Project editing access is required.", 403)
    bind_workspace(request.user.pk, lab.pk if lab else None)
    project = get_object_or_404(projects(request), pk=pk)
    rows = verified(request, project)
    record(lab, request.user, "Measurement results reviewed", project=str(pk), results=len(rows))
    return JsonResponse({"rows": rows}, headers=measurements.HEADERS)


def compare(request, project, action):
    available = {
        row["run"]: row for row in verified(request, project, [s.run for s in action.selections])
    }
    rows = []
    for selection in action.selections:
        row = available.get(str(selection.run))
        if not row or row["checksum"] != selection.checksum:
            raise Incompatible(
                "A selected result changed or is unavailable. Reopen the comparison."
            )
        if not selection.label.isprintable() or selection.label.strip() != selection.label:
            raise Incompatible("Choose a short, plain text label for each cohort.")
        rows.append({**row, "label": selection.label})
    if len({r["label"].casefold() for r in rows}) != len(rows):
        raise Incompatible("Give each cohort a distinct label.")
    if any(len({r[key] for r in rows}) != len(rows) for key in ("run", "session")) or len(
        {r["spec"]["artifact"] for r in rows}
    ) != len(rows):
        raise Incompatible(
            "Select distinct input versions. Repeated runs are not separate cohorts."
        )
    if len({r["spec"]["unit"] for r in rows}) != 1:
        raise Incompatible("Units differ. Verify the scale and prepare inputs in the same units.")
    if (
        len(
            {
                (
                    r["spec"].get("paired", {}).get("baseline"),
                    r["spec"].get("paired", {}).get("followup"),
                )
                for r in rows
            }
        )
        != 1
    ):
        raise Incompatible("Choose the same paired visits in the same order for all cohorts.")
    schedules = [r["spec"].get("paired", {}).get("longitudinal", {}).get("schedule") for r in rows]
    if any(s != schedules[0] for s in schedules):
        raise Incompatible(
            "Visit schedules or windows differ. Choose matching longitudinal results."
        )
    if len({r["spec"]["column"] for r in rows}) != 1:
        raise Incompatible(
            "Endpoint columns differ. Verify the endpoint and visit before comparing."
        )
    if len({r["spec"]["method"] for r in rows}) != 1:
        raise Incompatible("Workflow methods differ. Rerun with the same method.")
    if not action.confirmed:
        raise Incompatible("Confirm the same endpoint, scale, visit and observation unit.")
    if any(row["spec"]["excluded"] for row in rows) and not action.missingReviewed:
        raise Incompatible("Review the missing observations before comparing.")
    snapshot = {
        "action": "compareMeans",
        "rows": rows,
        "confirmed": True,
        "missingReviewed": action.missingReviewed,
    }
    return {**snapshot, "digest": fingerprint(snapshot)}
