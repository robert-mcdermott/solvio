"""Read-only status snapshots and deployment-wide operational history."""

from datetime import timedelta

import httpx
from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from . import pipeline_readiness, pipeline_review, project_measurements
from .models import PipelineExecutionPolicy, RunnerEvent
from .pipeline_contract import Profile, fingerprint, manifest
from .runner_events import REASONS, Outcome, Runner
from .visit_contract import Contract


class ProjectStatus(Contract):
    busy: bool
    launch: bool


def project_status():
    # Do not request readiness. It stages inputs and inspects Podman images.
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=str(pipeline_readiness.ENDPOINT)),
            timeout=1,
            trust_env=False,
        ) as client:
            response = client.get("http://runner/status")
            if response.status_code != 200:
                return "Unknown"
            status = ProjectStatus.model_validate_json(response.content)
            if status.busy:
                return "Busy"
            return "Idle" if status.launch else "Checks only"
    except (httpx.HTTPError, OSError):
        return "Offline"
    except ValueError:
        return "Unknown"


def personal_status():
    offer = pipeline_review.offer()
    if isinstance(offer, Profile):
        try:
            offer.verify(fingerprint(manifest()))
            return "Idle", offer
        except (OSError, ValueError, ImportError, KeyError):
            return "Changed", None
    return {"busy": "Busy", "exhausted": "Exhausted"}.get(offer, "Offline"), None


def measurement_status(policy):
    offer = project_measurements.offer()
    if isinstance(offer, str):
        state = offer.capitalize()
    else:
        try:
            offer.verify(project_measurements.method())
            state = "Idle"
        except (ValueError, ImportError, OSError, KeyError):
            state = "Changed"
    if not policy or policy.project_paused:
        detail = "Project launches paused."
    elif not settings.MEASUREMENT_USER_ID:
        detail = "Review only. No measurement account configured."
    elif not project_measurements.database_ready():
        detail = "Review only. Apply measurement_inputs.sql."
    elif state == "Idle":
        workspace = "One lab" if settings.MEASUREMENT_LAB_ID else "Personal projects"
        detail = f"{workspace} · Next attempt {offer.attempt} of {offer.capacity} · 30 min review"
    else:
        detail = {
            "Busy": "An approved measurement is running.",
            "Exhausted": "Runner attempt limit reached.",
            "Changed": "Check workflow version.",
        }.get(state, "Check the private measurement runner.")
    return {
        "name": Runner.MEASUREMENT.label,
        "state": state,
        "limits": "Nextflow · 1 CPU · 512 MiB · 120 s",
        "detail": detail,
    }


def runners():
    policy = PipelineExecutionPolicy.current()
    state, offer = personal_status()
    personal = {
        "name": Runner.PERSONAL.label,
        "state": state,
        "limits": "Slurm node · 1 CPU · 512 MiB · 120 s",
    }
    project = {
        "name": Runner.PROJECT.label,
        "state": project_status(),
        "limits": "Per task · 1 CPU · 2 GiB · 15 min",
    }
    if not policy:
        for card in (personal, project):
            card["detail"] = "Policy unavailable. Launches are paused."
        return personal, project, measurement_status(policy)

    if not policy.personal_limit:
        personal["detail"] = "Personal launches paused by administrator."
    elif not settings.NEXTFLOW_PILOT_USER_ID:
        personal["detail"] = "No personal account designated on the web service."
    elif offer:
        limit = min(policy.personal_limit, offer.capacity)
        personal["detail"] = (
            f"Next attempt {offer.attempt} of {limit} · {policy.personal_minutes} min review window"
            if offer.attempt <= limit
            else "Administrator attempt limit reached."
        )
    else:
        personal["detail"] = {
            "Exhausted": "Restart the runner to reset its attempt count.",
            "Changed": "Check the installed workflow and restart the runner.",
            "Busy": "Wait for the active attempt to finish.",
        }.get(state, "Check the private runner process and its socket.")

    if policy.project_paused:
        project["detail"] = "Project launches paused. Existing jobs can finish."
    elif not (settings.PROJECT_PIPELINE_USER_ID and settings.PROJECT_PIPELINE_LAB_ID):
        project["detail"] = "Project account or lab unset on the web service."
    else:
        project["detail"] = {
            "Offline": "Check the private runner process and its socket.",
            "Unknown": "Check the status endpoint and runner version.",
            "Checks only": "The runner allows readiness checks only.",
            "Busy": "An inspection, reservation or workflow is active.",
        }.get(project["state"], "Requires lab approval and a fresh readiness check.")
    return personal, project, measurement_status(policy)


def seconds(ms):
    if ms is None:
        return "—"
    return f"{ms / 1000:,.2f} s" if ms >= 10 else "<0.01 s"


def dashboard(params):
    cards = runners()
    now = timezone.now()
    recent = RunnerEvent.objects.filter(created__gte=now - timedelta(hours=24))
    totals = recent.aggregate(
        verified=Count("id", filter=Q(outcome__in=[Outcome.VERIFIED, Outcome.RECOVERED])),
        blocked=Count("id", filter=Q(outcome=Outcome.BLOCKED)),
        measured=Count("cpu_ms"),
        cpu=Sum("cpu_ms"),
        peak=Max("peak_mib"),
    )
    events = RunnerEvent.objects.all()
    runner, outcome = params.get("runner"), params.get("outcome")
    if runner in Runner.values:
        events = events.filter(runner=runner)
    if outcome in Outcome.values:
        events = events.filter(outcome=outcome)
    history = Paginator(events, 25).get_page(params.get("page"))
    for row in history:
        row.detail = REASONS.get(row.reason, "")
        row.elapsed = seconds(row.elapsed_ms)
        row.cpu = seconds(row.cpu_ms)
    return {
        "checked": now,
        "cards": cards,
        "totals": totals,
        "cpu": seconds(totals["cpu"]),
        "history": history,
        "runner": runner,
        "outcome": outcome,
        "workflows": Runner.choices,
        "outcomes": Outcome.choices,
    }
