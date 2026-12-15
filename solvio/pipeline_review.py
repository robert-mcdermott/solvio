"""Record a review of the bundled synthetic Nextflow plan. No execution authority."""

import hashlib
import json
import tomllib
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from django.conf import settings
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from . import analysis_packages
from .access import is_guest

WINDOW = timedelta(minutes=30)
QUESTIONS = {
    "preview": "Review the Week 8 fatigue workflow",
    "approve": "Approve the synthetic workflow plan",
    "decline": "Decline the synthetic workflow plan",
}


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["preview"]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "decline"]
    proposal: UUID
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def available(user, lab):
    return (
        not settings.PRODUCTION
        and user.is_authenticated
        and user.is_active
        and not is_guest(user)
        and (not lab or lab.role in ("owner", "editor"))
        and (settings.ROOT / "deploy/nextflow/spec.py").is_file()
    )


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def manifest():
    # The site demo and minimal deployments can omit the developer fixtures.
    from deploy.nextflow import runtime, spec

    workflow = spec.workflow_sources()
    scheduler = spec.scheduler_sources()
    bundle = analysis_packages.BUNDLE
    analysis = {
        name: (bundle / name).read_bytes()
        for name in (
            "Containerfile",
            "pyproject.toml",
            "uv.lock",
            "entry.py",
            "bootstrap.py",
            "histogram.py",
        )
    }
    packages = {
        p["name"]: p["version"] for p in tomllib.loads(analysis["uv.lock"].decode())["package"]
    }
    sources = {
        f"{group}/{name}": spec.sha(raw)
        for group, files in (("nextflow", workflow), ("slurm", scheduler), ("analysis", analysis))
        for name, raw in files.items()
    }
    # Bind runtime pins on both supported platforms. No host inspection, downloads or builds.
    pins = {
        arch: {name: pin[1] for name, pin in runtime.artifacts(arch).items()}
        for arch in sorted(runtime.JRE)
    }
    selection = spec.selection()
    rows = spec.rows(workflow["fatigue.csv"])
    count = sum(row[0] is not None for row in rows)
    if (count, len(rows) - count) != (selection.included, selection.excluded):
        raise ValueError("Input coverage changed")
    return {
        "format": "solvio.workflow-review.v1",
        "workflow": "week8-fatigue",
        "title": "Week 8 fatigue",
        "synthetic": True,
        "execution": "review-only",
        "input": {
            "file": "fatigue.csv",
            "sha256": spec.TABLE,
            "column": "Week 8 fatigue",
            "included": count,
            "missing": selection.excluded,
        },
        "method": {
            "statistic": "Mean",
            "interval": "95% percentile bootstrap",
            "resamples": 2000,
            "seed": selection.seed,
            "unit": selection.unit,
        },
        "steps": [
            {"name": "Select Week 8 scores", "output": "rows.json"},
            {"name": "Estimate the mean and interval", "output": "estimate.json"},
            {"name": "Plot the observed scores", "output": "figure.png"},
        ],
        "target": "Single-node Slurm test in Podman",
        "outputs": ["manifest.json", "figure.png"],
        "verification": "Interrupt plotting once, reuse the first two steps and compare the summary and PNG with the reference run.",
        "software": {
            "Nextflow": runtime.VERSION,
            "Java": runtime.JAVA,
            "Slurm": spec.SLURM_VERSION,
            "Python": "3.12",
            "Matplotlib": packages["matplotlib"],
            "Seaborn": analysis_packages.SEABORN.version,
        },
        "sources": sources,
        "runtimePins": pins
        | {
            "slurm": spec.SLURM_SOURCE[1],
            "seaborn": analysis_packages.SEABORN.sha256,
            "recipe": spec.sha(analysis_packages.RECIPE.encode()),
        },
    }


def prepare(action, thread, project, lab):
    """Called under the workspace and conversation locks. Only the latest plan is actionable."""
    scope = {
        "labRevision": lab.revision if lab else None,
        "projectRevision": project.revision if project else None,
    }
    now = timezone.now()
    if isinstance(action, Preview):
        spec = manifest()
        return {
            "action": "preview",
            "spec": spec,
            "digest": fingerprint(spec),
            "scope": scope,
            "expires": (now + WINDOW).isoformat(),
        }
    latest = thread.turns.order_by("-created", "-id").first() if thread else None
    prior = latest.plan.get("pipelineReview", {}) if latest else {}
    if (
        not latest
        or latest.pk != action.proposal
        or latest.status != "complete"
        or latest.project_origin != thread.project_id
        or prior.get("action") != "preview"
        or prior.get("digest") != action.digest
        or prior.get("scope") != scope
        or fingerprint(prior.get("spec")) != action.digest
        or datetime.fromisoformat(prior["expires"]) <= now
    ):
        raise ValueError
    if action.action == "approve" and fingerprint(manifest()) != action.digest:
        raise ValueError
    return action.model_dump(mode="json")
