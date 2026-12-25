"""Advance durable, reviewed project pipelines via the private numeric job spool."""

import uuid
from datetime import timedelta

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import bootstrap_pilot, library_storage
from .access import is_guest, projects_for, role_for
from .bootstrap_contract import BootstrapJob
from .compute_checks import checkpoint, selection, validated_output, verify_branch
from .db_scope import bind_workspace
from .generated_contract import supports_alternatives, supports_r
from .models import Lab, LabComputation
from .visit_contract import digest
from .visit_jobs import KEEP

ACTIVE = ("queued", "running", "waiting")
MAX_ATTEMPT = 2


def rpc(path, payload=None):
    transport = httpx.HTTPTransport(uds=str(bootstrap_pilot.BOOTSTRAP_SOCKET))
    with httpx.Client(transport=transport, trust_env=False, timeout=3) as client:
        url = "http://runner/" + path
        response = client.get(url) if payload is None else client.post(url, json=payload)
        return response.raise_for_status().json()


def environment():
    profile = rpc("")
    if profile.get("mode") != "bootstrap" or not supports_r(profile):
        raise ValueError("Start the current standard analysis runner with R and Python.")
    env = {k: profile[k] for k in ("image", "profile", "r_version")}
    if supports_alternatives(profile):
        env["robust"] = profile["robust"]
    return env


def change(run, state, note):
    if (run.state, run.note) != (state, note):
        run.events.append(
            dict(
                at=timezone.now().isoformat(),
                state=state,
                note=note,
                step=min(len(run.results) + 1, len(run.plan["steps"])),
                attempt=run.attempt + 1,
            )
        )
        run.events = run.events[-100:]
    run.state, run.note = state, note
    fields = [
        "state",
        "note",
        "events",
        "updated",
        "attempt",
        "dispatched",
        "acknowledged",
        "results",
    ]
    run.save(update_fields=fields if not run._state.adding else None)


def eligible(run, lab):
    user = run.author
    comparison = run.plan.get("comparison")
    if bool(comparison) != bool(run.comparison_source_id):
        return False
    if comparison:
        other = run.comparison_source
        if (
            other.file.project_id != run.source.file.project_id
            or other.store != library_storage.store_id()
            or str(other.pk) != comparison.get("version")
            or other.sha256 != comparison.get("source")
        ):
            return False
    return (
        user.is_active
        and not is_guest(user)
        and role_for(lab, user.pk) in ("owner", "editor")
        and run.source.store == library_storage.store_id()
        and run.source.sha256 == run.plan["source"]
        and str(run.source.file.project_id) == run.plan["project"]
        and projects_for(user, lab).filter(pk=run.source.file.project_id).exists()
    )


def job_for(run, index):
    step = run.plan["steps"][index]
    return BootstrapJob(
        key=uuid.uuid5(run.id, f"{index}/{run.attempt}").hex,
        profile=run.plan["environment"]["profile"],
        sha256=step["sha256"],
        selection=selection(step),
        data=run.inputs[index],
    )


def advance(run):
    index = len(run.results)
    verify_branch(run, index)
    job = job_for(run, index)
    rows = job.rows()
    if run.dispatched is None:
        if environment() != run.plan["environment"]:
            return change(
                run,
                "blocked",
                "The reviewed image changed. Restore the original runner before resuming.",
            )
        # Commit intent before any submission. A lost reply uses this same key.
        run.dispatched = timezone.now()
        return change(run, "running", "Prepared the verified numeric input.")
    owner = digest("solvio.lab-compute.v1/" + run.plan["lab"])
    try:
        item = rpc(owner + "/" + job.key)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 404:
            raise
        if run.acknowledged or timezone.now() - run.dispatched >= timedelta(seconds=KEEP - 300):
            return change(
                run,
                "unknown",
                "The runner lost its job record. Check the runner before starting a new investigation.",
            )
        if environment() != run.plan["environment"]:
            return change(run, "blocked", "Restore the reviewed runner image before resuming.")
        item = rpc(owner, job.model_dump(exclude_none=True))
    if item["key"] != job.key or item["table"] != job.selection.table:
        raise ValueError
    run.acknowledged = True
    if item["state"] in ("queued", "running"):
        return change(run, "running", "Runner accepted the step. Waiting for verified results.")
    if item["state"] == "completed":
        if (
            item["profile"]["profile"] != job.profile
            or item["selection"] != job.selection.model_dump()
            or item["sha256"] != job.sha256
        ):
            raise ValueError
        output = validated_output(job.selection, item["output"], rows)
        before = len(run.inputs)
        checkpoint(run, dict(job=job.key, finished=item["finished"], output=output.model_dump()))
        if len(run.inputs) != before:
            # tick holds the lab lock and commits the branch with the primary result.
            run.save(update_fields=["plan", "inputs"])
        run.dispatched = None
        run.acknowledged = False
        run.attempt = 0
        if len(run.results) == len(run.plan["steps"]):
            return change(
                run,
                "complete",
                "Independent R fits matched both browser analyses."
                if run.plan.get("adjusted")
                else "All steps verified in Python and R.",
            )
        following = run.plan["steps"][index + 1].get("follow")
        if following:
            note = (
                "Comparing group ranks"
                if following == "ranks"
                else "Checking the " + following + " predictor range"
            )
            return change(
                run, "queued", f"Verified step {index + 1}. {note} after an unexpected finding."
            )
        return change(run, "queued", f"Verified step {index + 1}. Continuing from the checkpoint.")
    if (
        item["state"] in ("interrupted", "expired")
        or (item["state"] == "failed" and item.get("failure") == "runner")
    ) and run.attempt < MAX_ATTEMPT:
        run.attempt += 1
        run.dispatched = None
        run.acknowledged = False
        return change(
            run, "queued", "The runner stopped before completion. Retrying this step only."
        )
    change(
        run,
        "failed",
        "Step stopped or failed verification. Earlier verified results are preserved.",
    )


@transaction.atomic
def tick(pk, lab_id):
    # Use the same lock order as project edits and revocation. Runner requests
    # only access the short-lived spool, never wait for a container to finish.
    lab = Lab.objects.select_for_update().filter(pk=lab_id).first()
    if not lab:
        return
    run = (
        LabComputation.objects.filter(pk=pk, state__in=ACTIVE, source__file__project__lab=lab)
        .select_related("author", "source__file")
        .first()
    )
    if not run:
        return
    bind_workspace(run.author_id, lab.pk)
    if (
        str(lab.pk) not in settings.COMPUTE_LABS
        or run.plan["lab"] != str(lab.pk)
        or not eligible(run, lab)
    ):
        return change(
            run, "blocked", "Check the submitting researcher's access, storage and lab policy."
        )
    try:
        advance(run)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (429, 502, 503, 504):
            return change(run, "waiting", "Runner busy or unavailable. Retrying automatically.")
        change(run, "blocked", "Runner rejected the job. Check the image and configuration.")
    except httpx.TransportError:
        change(run, "waiting", "Runner unavailable. Reconnecting automatically.")
    except (KeyError, TypeError, IndexError, ValueError, OverflowError):
        change(
            run,
            "failed",
            "Checkpoint, program or result verification failed. Further steps stopped.",
        )


def cycle():
    pending = (
        LabComputation.objects.filter(state__in=ACTIVE)
        .order_by("updated")
        .values_list("pk", "source__file__project__lab_id")
    )
    for pk, lab_id in list(pending[:20]):
        tick(pk, lab_id)
