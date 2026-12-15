"""Bounded operational metadata for the local Nextflow pilots."""

from time import monotonic

from django.conf import settings

from .models import PipelineExecutionPolicy, RunnerEvent
from .pipeline_contract import fingerprint

Outcome = RunnerEvent.Outcome
Runner = RunnerEvent.Runner

# Never copy free text (including notices, exceptions or prompts) into this log.
REASONS = {
    "disabled": "Account, lab or local launch setting unavailable",
    "personal-only": "Requires a personal chat outside a project",
    "paused": "Administrator paused launches",
    "limited": "Administrator attempt limit reached",
    "exhausted": "Runner startup limit reached",
    "busy": "Runner already in use",
    "offline": "Runner unavailable",
    "changed": "Runner or reviewed configuration changed",
    "expired": "Launch window expired",
    "stale": "Plan expired, changed or already used",
    "policy": "Execution policy changed after review",
    "access": "Access or approval changed",
    "readonly": "Runner allows checks only",
    "invalid": "Invalid readiness response",
    "java": "Java 21 check failed",
    "nextflow": "Nextflow runtime check failed",
    "plugin": "Plugin check failed",
    "workflow": "Workflow files did not match",
    "configuration": "Inputs or configuration did not match",
    "isolation": "Podman isolation check failed",
    "images": "Required images missing or changed",
    "cpu": "Insufficient CPU capacity",
    "memory": "Insufficient available memory",
    "architecture": "Host architecture requires review",
    "host": "No verified host information",
    "verification": "No verified output received",
    "interrupted": "Connection lost. Check the original run",
    "shutdown": "Worker shut down",
    "cancelled": "User requested cancellation",
    "stopped": "Workflow stopped before verification",
    "dispatch": "Runner rejected the dispatch",
}


class LaunchDenied(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def record(runner, outcome, reason="", *, turn=None, **metrics):
    if settings.PRODUCTION:
        return
    reference = ""
    if turn:
        review = turn.plan["pipelineReview"]
        # Reconnection and original submission share an opaque display reference.
        reference = fingerprint(review.get("run") or str(turn.pk))[:10]
        metrics["attempt"] = review.get("runner", {}).get("attempt")
    RunnerEvent.objects.create(
        runner=runner,
        outcome=outcome,
        reference=reference,
        reason=reason if reason in REASONS else "",
        **metrics,
    )


def blocked(runner, reason):
    record(runner, Outcome.BLOCKED, reason)


def requested(turn):
    review = turn.plan["pipelineReview"]
    action = review["action"]
    if action == "measure" and review["availability"] != "ready":
        record(Runner.MEASUREMENT, Outcome.REVIEW, review["availability"])
    elif action == "runMean":
        record(Runner.MEASUREMENT, Outcome.QUEUED, turn=turn)
    elif action in ("launch", "execute"):
        record(
            Runner.PERSONAL if action == "launch" else Runner.PROJECT,
            Outcome.RECONNECT if review.get("reconnect") else Outcome.QUEUED,
            turn=turn,
        )
    elif action in ("preview", "approve") and review.get("availability", "ready") != "ready":
        record(Runner.PERSONAL, Outcome.REVIEW, review["availability"])
    elif action == "propose" and not review["launchEnabled"]:
        record(Runner.PROJECT, Outcome.REVIEW, "paused" if review["launchPaused"] else "disabled")


def check_reason(result):
    status = result.get("status")
    if status in ("busy", "unavailable", "invalid"):
        return "offline" if status == "unavailable" else status
    if status == "passed":
        return ""
    if not result.get("host"):
        return "host"
    for name, passed in result.get("checks", {}).items():
        if not passed and name in REASONS:
            return name
    return "architecture" if status == "review" else "changed"


def permission_reason(personal, review):
    policy = PipelineExecutionPolicy.current()
    if not policy or (not policy.personal_limit if personal else policy.project_paused):
        return "paused"
    updated = review.get("policyUpdated") or review.get("policy")
    if updated and updated != policy.updated.isoformat():
        return "policy"
    return "access"


def finished(turn, status, plan=None, reason=""):
    review = (plan or turn.plan).get("pipelineReview", {})
    action = review.get("action")
    if action == "readiness" and status == "complete":
        result = review["readiness"]
        issue = check_reason(result)
        if issue:
            blocked(Runner.PROJECT, issue)
        elif review.get("launchUntil"):
            record(Runner.PROJECT, Outcome.CHECKED)
        else:
            record(
                Runner.PROJECT,
                Outcome.REVIEW,
                "paused"
                if review.get("launchPaused")
                else "readonly"
                if not result.get("instance")
                else "disabled",
            )
        return
    if action not in ("launch", "execute", "runMean"):
        return
    personal = action == "launch"
    runner = (
        Runner.PERSONAL
        if personal
        else Runner.MEASUREMENT
        if action == "runMean"
        else Runner.PROJECT
    )
    if status != "complete":
        if reason in ("interrupted", "shutdown"):
            outcome = Outcome.INTERRUPTED
        elif reason in ("cancelled", "stopped"):
            outcome = Outcome.STOPPED
        elif reason and reason != "verification":
            outcome = Outcome.BLOCKED
        else:
            outcome = Outcome.FAILED
        record(runner, outcome, reason or "verification", turn=turn)
        return
    recovered = review.get("reconnected", False)
    result = review.get("result", {})
    usage = result.get("usage") or {}
    start = getattr(turn, "_runner_started", None)
    elapsed = round((monotonic() - start) * 1000) if start is not None and not recovered else None
    record(
        runner,
        Outcome.RECOVERED if recovered else Outcome.VERIFIED,
        turn=turn,
        elapsed_ms=elapsed,
        tasks=len(result["jobs"])
        if personal
        else result["tasks"]
        if action == "runMean"
        else review["tasks"],
        cpu_ms=usage.get("cpu_ms"),
        peak_mib=usage.get("peak_mib"),
    )
