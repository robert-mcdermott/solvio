"""Advance durable, reviewed project pipelines via the private numeric job spool."""

import json
import uuid
from datetime import timedelta

import httpx
from asgiref.sync import async_to_sync
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import analysis_plans, bootstrap_pilot, experiment_rule, hypothesis_rule, library_storage
from .access import is_guest, projects_for, role_for
from .accounting import record_calls
from .bootstrap_contract import BootstrapJob
from .budget import settle
from .catalog import routes
from .compute_checks import checkpoint, selection, validated_output, verify_branch, verify_round
from .db_scope import bind_workspace
from .generated_contract import supports_alternatives, supports_r
from .labs import permits, reserve_request
from .meter import collect_calls
from .models import Lab, LabComputation
from .providers import ProviderError, structured_route
from .tool_registry import PLANNERS, unique_object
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
        if len(run.inputs) != before or "predictions" in run.plan or "validation" in run.plan:
            # tick holds the lab lock and commits the branch with the primary result.
            run.save(update_fields=["plan", "inputs"])
        run.dispatched = None
        run.acknowledged = False
        run.attempt = 0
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
                else "Independent R fits matched both browser analyses."
                if run.plan.get("adjusted")
                else "All steps verified in Python and R.",
            )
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
    stamp, route, level, options, holds, *prompt = pending
    calls = []
    status, choice = choose(route, level, options, calls, *prompt)
    locked_tick(pk, lab_id, (stamp, options, status, choice), (route, calls, holds))


@transaction.atomic
def locked_tick(pk, lab_id, reply=None, usage=None):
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
    if reply and run.dispatched != reply[0]:
        return
    try:
        if needs_decision(run.plan) and len(run.results) == len(run.plan["steps"]):
            return experiment(run, lab, reply)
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
