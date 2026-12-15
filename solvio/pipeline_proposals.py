"""Project chat review of a lab-approved synthetic configuration. Never dispatch jobs."""

import csv
import io
import json
import re
from collections import Counter
from datetime import datetime
from typing import Literal
from uuid import UUID

from django.utils import timezone
from pydantic import BaseModel, ConfigDict

from . import expression_results, nfcore
from .pipeline_contract import fingerprint
from .pipeline_review import WINDOW
from .visit_contract import Hex

QUESTIONS = {
    "readiness": "Check runner readiness for the confirmed proposal",
    "propose": "Review a proposed differentialabundance run",
    "confirm": "Confirm the proposed synthetic run",
    "reject": "Decline the proposed synthetic run",
}
# Limits were reviewed against this exact benchmark configuration.
RESOURCE_CONFIG = "99cb930f91f91cb96244695aeb82e9adfa57fbb5f02b375df4a914e2086dd999"


class Propose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["propose"]
    fingerprint: Hex


class Readiness(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["readiness"]
    after: UUID
    digest: Hex


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject"]
    proposal: UUID
    digest: Hex


def seconds_from_tenths(value):
    # Whole seconds must round-trip through JSON.stringify without changing the plan digest.
    return value // 10 if value % 10 == 0 else value / 10


def estimates(config):
    # Always use the bundled reference trace, even for equivalent development runs.
    root = expression_results.ROOT
    record = json.loads(expression_results.checked(root / "verified.json", config["reviewSHA256"]))
    if config["configSHA256"] != RESOURCE_CONFIG:
        raise ValueError("Unreviewed limits")
    [trace_hash] = [
        sha
        for name, sha in record["outputs"].items()
        if name.startswith("pipeline_info/execution_trace_")
    ]
    trace = expression_results.checked(root / "task-trace.tsv", trace_hash)
    counts = Counter()
    tenths = Counter()
    for row in csv.DictReader(io.StringIO(trace), delimiter="\t"):
        stage = row["name"].split(" (")[0].split(":")[-1]
        duration = re.fullmatch(r"(?:(\d+)m )?(\d+)(?:\.(\d))?s", row["duration"])
        if (
            not duration
            or row["status"] != "COMPLETED"
            or row["exit"] != "0"
            or row["container"] != config["images"].get(stage)
        ):
            raise ValueError("Unexpected reference task")
        minutes, seconds, fraction = map(int, duration.groups("0"))
        counts[stage] += 1
        tenths[stage] += minutes * 600 + seconds * 10 + fraction
    if counts != record["stages"]:
        raise ValueError("Incomplete reference trace")
    return {
        "traceSHA256": trace_hash,
        "tasks": counts.total(),
        "referenceSeconds": seconds_from_tenths(tenths.total()),
        "stages": [
            {"name": name, "tasks": counts[name], "seconds": seconds_from_tenths(value)}
            for name, value in tenths.most_common()
        ],
        "parallelTasks": 1,
        "cpusPerTask": 1,
        "memoryGiBPerTask": 2,
        "timeoutMinutesPerTask": 15,
    }


def specification(lab, project_id, project_revision, key, expires):
    [choice] = [
        item
        for item in nfcore.lab_review(lab)["available"]
        if item["approved"] and item["pin"]["fingerprint"] == key
    ]
    config = choice["configuration"]
    return {
        "format": "solvio.project-proposal.v1",
        "execution": "review-only",
        "lab": str(lab.pk),
        "labRevision": lab.revision,
        "project": str(project_id),
        "projectRevision": project_revision,
        "expires": expires,
        "fingerprint": key,
        "configuration": config,
        "resources": estimates(config),
        "comparisons": ["Basal vs Luminal", "Luminal vs Basal"],
        "outputs": ["Two limma tables", "Volcano plots", "Report bundle"],
    }


def validate(proposal, lab, project_id, project_revision, digest):
    if proposal["action"] != "propose" or proposal["digest"] != digest:
        raise ValueError
    spec = proposal["spec"]
    if datetime.fromisoformat(spec["expires"]) <= timezone.now() or fingerprint(spec) != digest:
        raise ValueError
    current = specification(lab, project_id, project_revision, spec["fingerprint"], spec["expires"])
    if fingerprint(current) != digest:
        raise ValueError


def linked_review(thread, key):
    item = thread.turns.filter(pk=key, project_origin=thread.project_id, status="complete").first()
    if not item:
        raise ValueError
    return item.plan["pipelineReview"]


def confirmed(thread, confirmation, digest):
    decision = linked_review(thread, confirmation)
    if decision["action"] != "confirm" or decision["digest"] != digest:
        raise ValueError
    return decision["proposal"]


def prepare(action, thread, project, lab):
    """The caller locks the lab and existing chat and checks project visibility."""
    if isinstance(action, Propose):
        expires = (timezone.now() + WINDOW).isoformat()
        spec = specification(lab, project.pk, project.revision, action.fingerprint, expires)
        return {"action": "propose", "spec": spec, "digest": fingerprint(spec)}
    latest = thread.turns.order_by("-created", "-id").first() if thread else None
    if not latest or latest.status != "complete" or latest.project_origin != project.pk:
        raise ValueError
    if isinstance(action, Readiness):
        previous = latest.plan["pipelineReview"]
        if (
            latest.pk != action.after
            or previous["action"] not in ("confirm", "readiness")
            or previous["digest"] != action.digest
        ):
            raise ValueError
        confirmation = (
            str(latest.pk) if previous["action"] == "confirm" else previous["confirmation"]
        )
        proposal = confirmed(thread, confirmation, action.digest)
        if previous["proposal"] != proposal:
            raise ValueError
        validate(linked_review(thread, proposal), lab, project.pk, project.revision, action.digest)
        return {
            **action.model_dump(mode="json"),
            "confirmation": confirmation,
            "proposal": proposal,
        }
    if latest.pk != action.proposal:
        raise ValueError
    validate(latest.plan["pipelineReview"], lab, project.pk, project.revision, action.digest)
    return action.model_dump(mode="json")


def current(turn, thread, lab):
    """Recheck membership-scoped approvals before saving a queued review under the worker lease."""
    review = turn.plan["pipelineReview"]
    try:
        proposal = review
        if review["action"] != "propose":
            if (
                review["action"] == "readiness"
                and confirmed(thread, review["confirmation"], review["digest"])
                != review["proposal"]
            ):
                return False
            proposal = linked_review(thread, review["proposal"])
        # The web role checked project revision at submission. Workers can only read
        # chat scope, never project notes. This receipt cannot authorize execution.
        validate(
            proposal, lab, thread.project_id, proposal["spec"]["projectRevision"], review["digest"]
        )
        turn._proposal_spec = proposal["spec"]
        return True
    except (KeyError, ValueError, TypeError, OSError):
        return False
