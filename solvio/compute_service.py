"""Advance durable project pipelines through the reviewed execution backend."""

import json
import uuid
from datetime import timedelta

import httpx
from asgiref.sync import async_to_sync
from django.db import transaction
from django.utils import timezone

from . import (
    analysis_plans,
    code_runs,
    compute_checks,
    experiment_rule,
    hypothesis_rule,
    library_storage,
    stream_clinical,
    stream_jobs,
    worker_pool,
)
from .access import is_guest, projects_for, role_for
from .accounting import record_calls
from .bootstrap_contract import BootstrapJob
from .budget import settle
from .catalog import routes
from .compute_backend import PolicyError, reviewed_backend
from .compute_checks import checkpoint, selection, validated_output, verify_branch, verify_round
from .db_scope import bind_workspace
from .labs import permits, reserve_request
from .meter import collect_calls
from .models import Lab, LabComputation
from .project_survival import SurvivalJob
from .providers import ProviderError, structured_route
from .tool_registry import PLANNERS, unique_object

ACTIVE = ("queued", "running", "waiting", "cancelling")
MAX_ATTEMPT = 2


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
    if bool(run.plan.get("validation")) != bool(run.discovery_run_id):
        return False
    if run.discovery_run_id:
        parent = run.discovery_run
        if (
            parent.author_id != run.author_id
            or parent.source.file.project_id != run.source.file.project_id
            or parent.discovery_run_id
            or parent.state != "complete"
            or not eligible(parent, lab)
        ):
            return False
    confirmation = run.plan.get("confirmation")
    if bool(confirmation) != bool(run.confirmation_source_id) or bool(confirmation) != bool(
        run.plan.get("stream", {}).get("confirm")
    ):
        return False
    if confirmation:
        target = run.confirmation_source
        if (
            target.file.deleted
            or target.file.project_id != run.source.file.project_id
            or target.store not in library_storage.stores()
            or str(target.pk) != confirmation.get("version")
            or target.sha256 != confirmation.get("source")
        ):
            return False
    comparison = run.plan.get("comparison")
    if bool(comparison) != bool(run.comparison_source_id):
        return False
    if comparison:
        other = run.comparison_source
        if (
            other.file.deleted
            or other.file.project_id != run.source.file.project_id
            or other.store not in library_storage.stores()
            or str(other.pk) != comparison.get("version")
            or other.sha256 != comparison.get("source")
        ):
            return False
    return (
        user.is_active
        and not is_guest(user)
        and role_for(lab, user.pk) in ("owner", "editor")
        and not run.source.file.deleted
        and run.source.store in library_storage.stores()
        and run.source.sha256 == run.plan["source"]
        and str(run.source.file.project_id) == run.plan["project"]
        and projects_for(user, lab).filter(pk=run.source.file.project_id).exists()
    )


def job_for(run, index):
    step = run.plan["steps"][index]
    kind = SurvivalJob if step["selection"]["method"] == "survival" else BootstrapJob
    return kind(
        key=uuid.uuid5(run.id, f"{index}/{run.attempt}").hex,
        profile=run.plan["environment"]["profile"],
        sha256=step["sha256"],
        selection=selection(step),
        data=run.inputs[index],
    )


def needs_decision(plan):
    if "iteration" in plan:
        rounds = plan["rounds"]
        return len(rounds) < hypothesis_rule.LIMIT and (
            not rounds or rounds[-1]["status"] == "selected"
        )
    return "experiment" in plan and "trial" not in plan


def advance(run):
    index = len(run.results)
    verify_branch(run, index)
    job = job_for(run, index)
    # Signed storage checkpoints already bind the exact inputs. Avoid reparsing
    # the full matrix on every heartbeat, including while an agent is offline.
    rows = None if run.dispatched and compute_checks.uses_trials(run) else job.rows()
    reviewed = run.plan["environment"]
    backend = reviewed_backend(run.plan["lab"], reviewed)
    if backend.name != reviewed.get("backend", "local") or (
        backend.name != "local" and backend.environment() != reviewed
    ):
        raise PolicyError(
            "The execution destination or policy changed. Restore the reviewed backend."
        )
    if backend.name == "solvio" and run.dispatched is None:
        if run.plan.get("cancel_requested"):
            return change(run, "cancelled", "Remaining steps cancelled before dispatch.")
        if not backend.reserve(run, job):
            if backend.requires_parts(job):
                return change(
                    run,
                    "waiting",
                    "Waiting for an available Solvio worker with resumable transfers.",
                )
            return change(run, "waiting", "Waiting for an available Solvio worker.")
        return change(run, "running", "Reserved a worker for this step.")
    if run.dispatched is None:
        if backend.environment() != reviewed:
            return change(
                run,
                "blocked",
                "The reviewed image changed. Restore the original runner before resuming.",
            )
        # Commit intent before any submission. A lost reply uses this same key.
        run.dispatched = timezone.now()
        return change(run, "running", "Prepared the verified numeric input.")
    handle = run.plan.get("remote_run")
    if backend.name == "solvio":
        item = backend.collect(run, job)
        state = item["state"]
        if state == "unassigned":
            return change(
                run, "waiting", "Worker went offline before delivery. Selecting another worker."
            )
        if state in ("offline", "running"):
            if run.plan.get("cancel_requested"):
                return change(
                    run, "cancelling", "Waiting for the assigned worker to confirm cancellation."
                )
            if state == "offline":
                return change(run, "waiting", "Worker disconnected. Reconnecting to the same job.")
            return change(
                run, "running", "Waiting for the assigned worker to return verified results."
            )
        if state == "missing":
            return change(
                run, "unknown", "Worker status cannot be verified. No replacement was submitted."
            )
        if state == "cancelled":
            return change(
                run, "cancelled", "Worker confirmed cancellation. Earlier results are preserved."
            )
        if state == "failed":
            return change(
                run,
                "failed",
                "The worker could not complete this step. Earlier results are preserved.",
            )
    else:
        item = backend.lookup(job, handle)
    if item is None:
        if (
            handle
            or run.acknowledged
            or timezone.now() - run.dispatched >= timedelta(seconds=backend.replay_seconds)
        ):
            return change(
                run,
                "unknown",
                "The runner lost its job record. Check the runner before starting a new investigation.",
            )
        if backend.environment() != reviewed:
            return change(run, "blocked", "Restore the reviewed runner image before resuming.")
        item = backend.submit(job)
        if "handle" in item:
            run.plan["remote_run"] = item["handle"]
            run.save(update_fields=["plan"])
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
        output = validated_output(
            job.selection, item["output"], job.rows() if rows is None else rows
        )
        before = len(run.inputs)
        result = dict(job=job.key, finished=item["finished"], output=output.model_dump())
        if handle:
            result["remote_run"] = run.plan.pop("remote_run")
        if "usage" in item:
            result["usage"] = item["usage"]
            run.plan.pop("worker")
        checkpoint(run, result)
        if (
            handle
            or run.plan.get("decide")
            or len(run.inputs) != before
            or "predictions" in run.plan
            or "validation" in run.plan
        ):
            # tick holds the lab lock and commits the branch with the primary result.
            run.save(update_fields=["plan", "inputs"] if len(run.inputs) != before else ["plan"])
        run.dispatched = None
        run.acknowledged = False
        run.attempt = 0
        if run.plan.get("decide") and not run.plan.get("cancel_requested"):
            return change(
                run, "queued", f"Verified step {index + 1}. Evaluating the next analysis in Python."
            )
        if run.plan.get("cancel_requested") and (
            run.plan.get("decide")
            or len(run.results) < len(run.plan["steps"])
            or needs_decision(run.plan)
        ):
            return change(
                run,
                "cancelled",
                "The last step finished before cancellation. Remaining steps stopped.",
            )
        if len(run.results) == len(run.plan["steps"]):
            if needs_decision(run.plan):
                return change(
                    run,
                    "queued",
                    "Verified the investigation. Preparing eligible experiments."
                    if not run.plan.get("rounds")
                    else "Evaluating the verified result against competing explanations.",
                )
            return change(
                run,
                "complete",
                "R verified the registered checks in cohort C."
                if "validation" in run.plan
                else "R verified the adjusted estimate and all selected follow-ups."
                if "single" in run.plan
                else "Independent R fits matched both browser analyses."
                if run.plan.get("adjusted")
                else "All steps verified in Python and R.",
            )
        if "single" in run.plan:
            return change(run, "queued", f"Verified step {index + 1}. Saved the next model input.")
        if "sequence" in run.plan:
            following = run.plan["steps"][index + 1]
            return change(
                run,
                "queued",
                f"Verified step {index + 1}. Checking cohort {following['cohort']} in R.",
            )
        following = run.plan["steps"][index + 1].get("follow")
        if following:
            if run.plan["steps"][index + 1].get("experiment"):
                return change(run, "queued", "Checking the same experiment in the second cohort.")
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


def choose(route, effort, options, calls, prompt=experiment_rule.PROMPT):
    kwargs = {}
    if structured_route(route):
        kwargs["response_schema"] = {
            "type": "object",
            "properties": {"choice": {"type": "integer"}},
            "required": ["choice"],
            "additionalProperties": False,
        }
    with collect_calls(calls):
        try:
            raw = async_to_sync(analysis_plans.request_plan)(
                prompt, {"options": options}, PLANNERS["refinement"], route, effort, **kwargs
            )
        except (ProviderError, httpx.HTTPError, TimeoutError):
            return "unavailable", 0
        except ValueError:
            return "invalid", 0
    try:
        response = json.loads(raw, object_pairs_hook=unique_object)
        choice = response["choice"]
        if len(response) != 1 or type(choice) is not int or not 0 <= choice <= len(options):
            raise ValueError
    except (TypeError, KeyError, ValueError, RecursionError):
        return "invalid", 0
    return ("selected" if choice else "stop"), choice


def experiment(run, lab, reply):
    # No container is outstanding here. The dispatch timestamp is a durable claim
    # for one model request. Do not repeat a potentially billed call after a crash.
    spec = run.plan["experiment"]
    if reply is None and run.dispatched and timezone.now() - run.dispatched < timedelta(seconds=60):
        return
    verify_round(run)
    iterative = "iteration" in run.plan
    rule = hypothesis_rule if iterative else experiment_rule
    options, jobs = rule.menu(run.plan["steps"], run.inputs, run.results)
    route = routes().get(spec["route"])
    level = spec["reasoning"]
    choice = 0
    if not options:
        status = "ineligible"
    elif not route or route.fingerprint != spec["version"] or not permits(lab, route, level):
        status = "policy"
    elif reply:
        stamp, approved, status, choice = reply
        if run.dispatched != stamp or approved != options:
            raise ValueError("Experiment changed")
    elif run.dispatched:
        status = "interrupted"
    else:
        holds = {}
        if reserve_request(lab, route, holds=holds, stage=analysis_plans.STAGE) is None:
            run.dispatched = timezone.now()
            change(run, "running", "Selecting one additional check from verified diagnostics.")
            pending = run.dispatched, route, level, options, holds
            return (*pending, rule.PROMPT) if iterative else pending
        status = "policy"
    decision = dict(options=options, status=status, choice=choice)
    if iterative:
        rounds = run.plan["rounds"]
        selected = hypothesis_rule.select(options, jobs, decision, len(rounds) + 1)
        rounds.append(decision)
    else:
        run.plan["trial"] = decision
        selected = jobs[choice - 1] if choice else []
    run.dispatched = None
    if not choice:
        run.save(update_fields=["plan"])
        return change(run, "complete", "All steps verified in Python and R. Investigation stopped.")
    for step, payload in selected:
        selection(step).rows(payload)
        run.plan["steps"].append(step)
        run.inputs.append(payload)
    run.save(update_fields=["plan", "inputs"])
    return change(
        run, "queued", "Model selected a sensitivity analysis. Checking the approved inputs."
    )


def tick(pk, lab_id):
    pending = locked_tick(pk, lab_id)
    if not pending:
        return
    if isinstance(pending, LabComputation) and "stream" in pending.plan:
        stream_jobs.advance(pending, lambda update: locked_tick(pk, lab_id, stream=update))
        return
    if isinstance(pending, LabComputation):
        # Expensive numerical work happens outside the lab lock. A competing
        # planner, pause, cancellation or access change invalidates publication.
        try:
            proposed = compute_checks.prepare_trial(pending)
        except (ArithmeticError, ValueError, IndexError, TypeError, KeyError):
            proposed = (pending.plan.get("checkpoint"), False, {})
        locked_tick(pk, lab_id, trial=proposed)
        return
    stamp, route, level, options, holds, *prompt = pending
    calls = []
    status, choice = choose(route, level, options, calls, *prompt)
    locked_tick(pk, lab_id, (stamp, options, status, choice), (route, calls, holds))


@transaction.atomic
def locked_tick(pk, lab_id, reply=None, usage=None, trial=None, stream=None):
    # Use the same lock order as project edits and revocation. Runner requests
    # only access the short-lived spool, never wait for a container to finish.
    lab = Lab.objects.select_for_update().filter(pk=lab_id).first()
    if not lab:
        return
    if usage:
        route, calls, holds = usage
        record_calls(lab.pk, route, calls)
        settle(lab.pk, calls, holds)
    run = (
        LabComputation.objects.defer("transfer")
        .filter(pk=pk, state__in=ACTIVE, source__file__project__lab=lab)
        .select_related("author", "source__file")
        .first()
    )
    if not run:
        return
    bind_workspace(run.author_id, lab.pk)
    if (
        str(lab.pk) not in worker_pool.labs()
        or run.plan["lab"] != str(lab.pk)
        or not eligible(run, lab)
    ):
        return change(
            run, "blocked", "Check the submitting researcher's access, storage and lab policy."
        )
    if reply and run.dispatched != reply[0]:
        return
    try:
        if "stream" in run.plan:
            if stream is not None:
                return stream_jobs.commit(run, stream, change)
            info = run.plan["stream"]
            if info.get("kind") and (
                info["index"] == len(run.inputs)
                or (info.get("confirm") and info["index"] == 2 and "protocol" not in info)
            ):
                stream_jobs.verify(run)
                return stream_clinical.advance(run, change, stream_jobs.seal)
            if run.state != "running":
                change(run, "running", "Reading the verified project file in batches.")
            return run
        if trial is not None:
            stamp, child, skipped = trial
            if not run.plan.get("decide") or stamp != run.plan.get("checkpoint"):
                return
            if child is False or not compute_checks.uses_trials(run):
                raise ValueError
            compute_checks.verify_single(run, complete=False)
            run.plan.pop("decide")
            run.plan["single"]["skipped"] = skipped
            if child:
                step, data = child
                run.plan["steps"].append(step)
                run.inputs.append(data)
            compute_checks.seal_trials(run)
            run.save(update_fields=["plan", "inputs"] if child else ["plan"])
            if child:
                return change(
                    run,
                    "queued",
                    "Python prepared the next numeric input for independent R verification.",
                )
            return change(
                run, "complete", "R verified the adjusted estimate and all selected follow-ups."
            )
        if run.plan.get("decide"):
            return run
        if needs_decision(run.plan) and len(run.results) == len(run.plan["steps"]):
            return experiment(run, lab, reply)
        advance(run)
    except PolicyError as exc:
        change(run, "blocked", str(exc))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (429, 502, 503, 504):
            return change(run, "waiting", "Runner busy or unavailable. Retrying automatically.")
        change(run, "blocked", "Runner rejected the job. Check the image and configuration.")
    except httpx.TransportError:
        change(run, "waiting", "Runner unavailable. Reconnecting automatically.")
    except (KeyError, TypeError, IndexError, ValueError, OverflowError, RecursionError):
        change(
            run,
            "failed",
            "Checkpoint, program or result verification failed. Further steps stopped.",
        )


def cycle():
    code_runs.sweep()
    pending = (
        LabComputation.objects.filter(state__in=ACTIVE)
        .order_by("updated")
        .values_list("pk", "source__file__project__lab_id")
    )
    for pk, lab_id in list(pending[:20]):
        tick(pk, lab_id)
