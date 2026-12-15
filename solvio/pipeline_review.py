"""Review a fixed synthetic workflow and authorize a separate one-time pilot launch."""

import asyncio
import json
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

import httpx
from django.conf import settings
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field

from .access import is_guest
from .models import PipelineExecutionPolicy
from .pipeline_contract import ENDPOINT, Profile, Result, Ticket, fingerprint, manifest
from .runner_events import LaunchDenied
from .visit_contract import Hex
from .visit_pilot import local_access

WINDOW = timedelta(minutes=30)
QUESTIONS = {
    "launch": "Run the synthetic Week 8 workflow",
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


class Launch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["launch"]
    approval: UUID
    digest: Hex
    profile: Hex


def pilot(request):
    return bool(
        settings.NEXTFLOW_PILOT_USER_ID
        and str(request.user.pk) == settings.NEXTFLOW_PILOT_USER_ID
        and local_access(request)
    )


def offer():
    # Probe outside the conversation lock. No chat or account data leaves Django.
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=str(ENDPOINT)), timeout=2, trust_env=False
        ) as client:
            response = client.get("http://runner/")
            if response.status_code == 423:
                return "busy"
            if response.status_code == 409:
                return "exhausted"
            response.raise_for_status()
            return Profile.model_validate_json(response.content)
    except (httpx.HTTPError, ValueError):
        return None


def availability(digest, runner, enabled, in_project, policy):
    """An advisory snapshot for the review card, never a launch credential."""
    if in_project:
        return "personal-only"
    if not enabled:
        return "disabled"
    if not policy or not policy.personal_limit:
        return "paused"
    if runner is None:
        return "offline"
    if isinstance(runner, str):
        return runner
    if runner.attempt > policy.personal_limit:
        return "limited"
    try:
        runner.verify(digest)
    except ValueError:
        return "changed"
    return "ready"


def allowed_attempt(review, policy):
    """Compare the saved offer with the current admin policy before dispatch."""
    return bool(
        policy
        and policy.personal_limit
        and review.get("policyUpdated") == policy.updated.isoformat()
        and 1 <= review.get("runner", {}).get("attempt", 0) <= policy.personal_limit
    )


def prepare(action, thread, project, lab, runner=None, *, enabled=False):
    """Called under the workspace and conversation locks. Only the latest plan is actionable."""
    scope = {
        "labRevision": lab.revision if lab else None,
        "projectRevision": project.revision if project else None,
    }
    now = timezone.now()
    policy = PipelineExecutionPolicy.current() if enabled else None
    if isinstance(action, Preview):
        spec = manifest()
        digest = fingerprint(spec)
        status = availability(digest, runner, enabled, bool(lab or project), policy)
        preview = {
            "action": "preview",
            "spec": spec,
            "digest": digest,
            "scope": scope,
            "availability": status,
            "expires": (
                now + (timedelta(minutes=policy.personal_minutes) if policy else WINDOW)
            ).isoformat(),
        }
        if policy:
            preview["policyUpdated"] = policy.updated.isoformat()
        if status == "ready":
            preview.update(
                attempt=runner.attempt,
                limit=min(runner.capacity, policy.personal_limit),
                offer=runner.verify(digest),
            )
        return preview
    latest = thread.turns.order_by("-created", "-id").first() if thread else None
    prior = latest.plan.get("pipelineReview", {}) if latest else {}
    if isinstance(action, Launch):
        if (
            not latest
            or latest.pk != action.approval
            or latest.status != "complete"
            or lab
            or project
            or latest.project_origin
            or prior.get("action") != "approve"
            or prior.get("digest") != action.digest
        ):
            raise LaunchDenied("stale")
        state = availability(action.digest, runner, enabled, False, policy)
        if state != "ready":
            raise LaunchDenied(state)
        if not allowed_attempt(prior, policy):
            raise LaunchDenied("policy")
        if datetime.fromisoformat(prior["expires"]) <= now:
            raise LaunchDenied("expired")
        if (
            prior.get("runner") != runner.model_dump()
            or runner.verify(action.digest) != action.profile
            or fingerprint(manifest()) != action.digest
        ):
            raise LaunchDenied("changed")
        return {
            **action.model_dump(mode="json"),
            "expires": prior["expires"],
            "runner": prior["runner"],
            "limit": prior["limit"],
            "policyUpdated": prior["policyUpdated"],
            "proposal": prior["proposal"],
        }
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
    saved = action.model_dump(mode="json")
    if action.action == "approve" and enabled:
        status = availability(action.digest, runner, enabled, bool(lab or project), policy)
        if status == "ready":
            if (
                prior.get("offer") != runner.verify(action.digest)
                or prior.get("policyUpdated") != policy.updated.isoformat()
            ):
                raise ValueError
            saved.update(
                runner=runner.model_dump(),
                profile=prior["offer"],
                limit=min(policy.personal_limit, runner.capacity),
                policyUpdated=prior["policyUpdated"],
                expires=prior["expires"],
            )
        else:
            saved["availability"] = status
    return saved


STAGES = {
    "checking": "Checking the pinned Podman environment",
    "workflow": "Running Nextflow on the disposable Slurm node and resuming the plot",
    "reference": "Comparing the estimate and histogram with the reference run",
}


async def dispatch(review, update):
    profile = Profile.model_validate(review["runner"])
    ticket = Ticket(digest=review["digest"], profile=review["profile"])
    if datetime.fromisoformat(review["expires"]) <= timezone.now():
        raise LaunchDenied("expired")
    if (
        settings.PRODUCTION
        or not settings.NEXTFLOW_PILOT_USER_ID
        or profile.verify(ticket.digest) != ticket.profile
        or fingerprint(manifest()) != ticket.digest
        or not await update(stage="Requesting the local workflow runner")
    ):
        raise LaunchDenied("changed")
    result = None
    stages = iter(STAGES)
    async with (
        asyncio.timeout(210),
        httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(ENDPOINT)), timeout=155, trust_env=False
        ) as client,
        client.stream("POST", "http://runner/", json=ticket.model_dump()) as response,
    ):
        response.raise_for_status()
        async for line in response.aiter_lines():
            if result or len(line) > 190000:
                raise ValueError
            if stage := next(stages, None):
                if json.loads(line) != {"stage": stage} or not await update(stage=STAGES[stage]):
                    raise ValueError
            else:
                result = Result.model_validate_json(line).checked(ticket.profile)
    if not result:
        raise ValueError
    return result.model_dump(mode="json", exclude_none=True)
