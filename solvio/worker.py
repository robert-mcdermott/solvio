"""Database-backed runner for bounded searches and model calls."""

import asyncio
import json
import logging
from contextlib import aclosing, contextmanager
from datetime import timedelta
from functools import partial
from time import monotonic

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.db.models import Exists, Q
from django.utils import timezone

from . import (
    code_chat,
    code_runs,
    dataset_copies,
    dataset_records,
    finding_evidence,
    lab_methods,
    large_files,
    paper_comparisons,
    paper_questions,
    papers,
    pdf_files,
    pictures,
    pipeline_execution,
    pipeline_proposals,
    pipeline_readiness,
    pipeline_review,
    project_measurements,
    recovered,
    reproduce,
    research_files,
    research_tasks,
    runner_events,
    study_lists,
    study_releases,
    watches,
)
from .access import role_for, visible_threads
from .accounting import record_calls
from .agent import REVIEW_WINDOW, run
from .budget import BudgetDenied, admit, settle
from .catalog import reviewer_route, routes
from .compute_backend import PolicyError
from .labs import permits, permits_reviewer
from .meter import collect_calls
from .models import (
    ArtifactRevision,
    CodeRun,
    Conversation,
    Lab,
    PipelineExecutionPolicy,
    Project,
    QueueDispatch,
    Turn,
)
from .outbound import AccessChanged, run_access
from .providers import ProviderError
from .search_policy import SearchAccess, permitted_search, search_access, signature

log = logging.getLogger(__name__)


def leased_queue():
    if connection.vendor != "postgresql":
        return False
    # A login name alone does not identify an installed policy profile.
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NOT NULL")
        installed = cursor.fetchone()[0]
    if installed and connection.settings_dict["USER"] != "solvio_worker":
        raise DatabaseError("The research profile requires an independent worker login.")
    return installed


@contextmanager
def job_scope(turn):
    if not hasattr(turn, "_lease"):
        yield
        return
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT set_config('solvio.lease', %s, true)", [str(turn._lease)])
        yield


# Keep the ranking in sync with deploy/postgres/queue.sql. Only the active
# queue participates. New arrivals wait from creation, backlogs from their
# last dispatch, so a single worker also rotates between workspaces.
CANDIDATE = """
WITH live AS (
    SELECT t.id, t.created, t.started,
           COALESCE('lab:' || c.lab_id, 'user:' || c.owner_id) AS workspace
    FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
    WHERE t.status='running'
), ranked AS (
    SELECT live.*, count(started) OVER (PARTITION BY workspace) AS active
    FROM live
)
SELECT q.id, q.workspace
FROM ranked q
LEFT JOIN solvio_queuedispatch d ON d.workspace=q.workspace
JOIN solvio_turn t ON t.id=q.id
WHERE q.started IS NULL AND t.status='running' AND t.started IS NULL
  AND (%s=0 OR q.active<%s)
ORDER BY q.active,
         CASE WHEN d.served>q.created THEN d.served ELSE q.created END,
         q.created, q.id
LIMIT 1
"""
PRUNE_DISPATCH = """
DELETE FROM solvio_queuedispatch WHERE workspace NOT IN (
    SELECT COALESCE('lab:' || c.lab_id, 'user:' || c.owner_id)
    FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
    WHERE t.status='running' AND t.started IS NULL
)
"""


def claim_standard(limit):
    waiting = Turn.objects.filter(status="running", started=None)
    # Avoid an IMMEDIATE SQLite write transaction on every idle poll.
    if not waiting.exists():
        return None
    with transaction.atomic(), connection.cursor() as cursor:
        query = CANDIDATE
        if connection.vendor == "postgresql":
            # Serialize only the allocation, never the research itself.
            cursor.execute("SELECT pg_advisory_xact_lock(1936682092, 1)")
            query += " FOR UPDATE OF t SKIP LOCKED"
        cursor.execute(query, [limit, limit])
        if not (row := cursor.fetchone()):
            return None
        candidate, workspace = row
        started = timezone.now()
        if not waiting.filter(pk=candidate).update(started=started):
            return None
        QueueDispatch.objects.update_or_create(workspace=workspace, defaults={"served": started})
        return Turn.objects.get(pk=candidate)


@sync_to_async
def claim():
    close_old_connections()
    if leased_queue():
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SELECT job, secret FROM public.solvio_claim(%s)", [settings.WORKSPACE_CONCURRENCY]
            )
            if not (row := cursor.fetchone()):
                return None
            job, secret = row
            cursor.execute("SELECT set_config('solvio.lease', %s, true)", [str(secret)])
            turn = Turn.objects.filter(pk=job, status="running").first()
            if turn is not None:
                turn._lease = secret
            return turn
    return claim_standard(settings.WORKSPACE_CONCURRENCY)


@sync_to_async
def expire():
    papers.purge()
    dataset_records.purge()
    if leased_queue():
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regprocedure('public.solvio_recover_pipelines()')")
            if cursor.fetchone()[0]:
                cursor.execute("SELECT public.solvio_recover_pipelines()")
            cursor.execute("SELECT public.solvio_expire_jobs()")
        return
    Turn.objects.filter(status="awaiting", started__lte=timezone.now() - REVIEW_WINDOW).update(
        status="stopped",
        notice="Search approval expired. Submit the question again to start a new search.",
    )
    now = timezone.now()
    code_runs.sweep()
    research_files.purge()
    # A question whose program is queued or running waits for that program instead.
    abandoned = Turn.objects.filter(
        status="running", started__lt=now - timedelta(minutes=4)
    ).exclude(
        pk__in=CodeRun.objects.filter(state__in=code_runs.ACTIVE)
        .exclude(turn=None)
        .values("turn_id")
    )
    # A non-null retrieval checkpoint proves that synthesis has not begun.
    # Serialize sweepers and keep the same run ID, quota and saved planning call.
    with transaction.atomic():
        resumable = (
            abandoned.select_for_update()
            .filter(retrieval__isnull=False, started__gte=now - timedelta(hours=24), answer="")
            .exclude(plan__has_key="recovered")
        )
        for job in resumable.only("id", "plan"):
            abandoned.filter(pk=job.pk).update(
                started=None, stage="Resuming saved search", plan={**job.plan, "recovered": True}
            )
        # Only recorded project dispatches are safe to reclaim. Their worker uses GET only.
        for job in (
            abandoned.select_for_update()
            .filter(
                plan__pipelineReview__action="execute",
                plan__pipelineReview__has_key="observed",
                attachment__isnull=True,
            )
            .exclude(plan__has_key="pipelineRecovered")
            .only("id", "plan")
        ):
            abandoned.filter(pk=job.pk).update(
                started=None,
                stage="Reconnecting to existing workflow",
                plan={**job.plan, "pipelineRecovered": True},
            )
        # An answer that lost only its checks is still an answer.
        for job in abandoned.select_for_update().filter(plan__generated__has_key="checking"):
            abandoned.filter(pk=job.pk).update(
                unread_since=now, **code_chat.conclude(job, "The worker was interrupted.")
            )
        # Never silently replay a billed request whose outcome is unknown.
        abandoned.update(
            status="failed",
            unread_since=now,
            notice="The worker was interrupted. Review the partial output and retry.",
        )
        Turn.objects.filter(retrieval__isnull=False).exclude(status="running").update(
            retrieval=None
        )
        with connection.cursor() as cursor:
            cursor.execute(PRUNE_DISPATCH)
    research_tasks.sweep()


class SearchChanged(Exception):
    pass


@sync_to_async
def job_services(turn, route, expected, *, verified_result=False):
    """None denies the job. An empty catalog still permits private chat."""
    with job_scope(turn):
        thread = (
            Conversation.objects.select_related("lab", "owner")
            .only(
                "id",
                "project_id",
                "owner__is_active",
                "lab__owner_id",
                "lab__policy",
                "lab__search_policy",
            )
            .filter(pk=turn.thread_id)
            .order_by("pk")
            .first()
        )
        if not thread or not thread.owner.is_active:
            return None
        lab = thread.lab
        if "publishedPoint" in turn.plan and thread.project_id != turn.project_origin:
            return None
        if "findingRef" in turn.plan and not finding_evidence.current(thread, turn):
            return None
        if not permits_reviewer(lab, turn):
            return None
        role = role_for(lab, thread.owner_id) if lab else None
        if "cohortEvidence" in turn.plan and (
            settings.PRODUCTION
            or not thread.project_id
            or thread.project_id != turn.project_origin
            or (lab and role not in ("owner", "editor"))
        ):
            return None
        if "screeningReview" in turn.plan and role not in ("owner", "editor"):
            return None
        if lab and not (
            role
            and permits(lab, route, turn.reasoning)
            and visible_threads(thread.owner, lab).filter(pk=thread.pk).exists()
        ):
            return None
        if turn.plan.get("pipelineReview", {}).get("action") in project_measurements.QUESTIONS:
            if (lab and role not in ("owner", "editor")) or not project_measurements.current(
                turn, thread, lab, verified_result
            ):
                return None
        elif turn.plan.get("pipelineReview", {}).get("action") in pipeline_proposals.QUESTIONS:
            if (
                not lab
                or not thread.project_id
                or thread.project_id != turn.project_origin
                or role not in ("owner", "editor")
                or turn.mode != "chat"
                or not turn.plan.get("savedAnalysis")
                or not pipeline_proposals.current(turn, thread, lab)
            ):
                return None
        elif "pipelineReview" in turn.plan and (
            settings.PRODUCTION
            or thread.project_id != turn.project_origin
            or (lab and (not thread.project_id or role not in ("owner", "editor")))
        ):
            return None
        if turn.plan.get("pipelineReview", {}).get("action") == "launch" and (
            lab
            or thread.project_id
            or not settings.NEXTFLOW_PILOT_USER_ID
            or str(thread.owner_id) != settings.NEXTFLOW_PILOT_USER_ID
            or (
                not verified_result
                and not pipeline_review.allowed_attempt(
                    turn.plan["pipelineReview"], PipelineExecutionPolicy.current()
                )
            )
        ):
            return None
        if "recoveredRef" in turn.plan:
            if (
                not thread.project_id
                or thread.project_id != turn.project_origin
                or turn.mode != "chat"
            ):
                return None
            if not recovered.worker_available(
                turn.plan["recoveredRef"].get("kind") == "expression"
            ):
                return None
            try:
                turn._recovered_summary = recovered.resolve(
                    thread.project_id, turn.plan["recoveredRef"], turn.plan.get("analysisFocus")
                )
            except ValueError:
                return None
        if expected is not None and signature(lab) != expected:
            raise SearchChanged
        if "reviewOf" not in turn.plan and not permitted_search(turn.mode, turn.tools, lab):
            return None
        if not Turn.objects.filter(pk=turn.pk, status="running", started=turn.started).exists():
            return None
        return (
            SearchAccess({}, frozenset())
            if turn.mode in ("chat", "collection")
            and "comparison" not in turn.plan
            or "reviewOf" in turn.plan
            else search_access(lab)
        )


@sync_to_async
def reserve_call(turn, route):
    with job_scope(turn), transaction.atomic():
        try:
            lab_id = Turn.objects.values_list("thread__lab_id", flat=True).get(
                pk=turn.pk, status="running", started=turn.started
            )
        except Turn.DoesNotExist as exc:
            raise AccessChanged from exc
        return admit(lab_id, route, reserve=True)


@sync_to_async
def update_job(turn, *, pending=None, holds=None, runner_reason="", **fields):
    with job_scope(turn):
        active = Turn.objects.filter(pk=turn.pk, status="running", started=turn.started)
        if fields.get("status", "running") != "running":
            fields["retrieval"] = None
            if fields["status"] in Turn.NOTIFIABLE:
                fields["unread_since"] = timezone.now()
        handoff = fields.get("status") == "running" and fields.get("plan", {}).get("resumeAt")
        if not pending and not handoff:
            if "pipelineReview" in turn.plan and fields.get("status") in (
                "complete",
                "failed",
                "stopped",
            ):
                with transaction.atomic():
                    review = turn.plan["pipelineReview"]
                    if review["action"] == "runMean" and fields["status"] == "complete":
                        # Make deletion of the selected input effective up to publication.
                        spec = review["spec"]
                        saved = ArtifactRevision.objects.filter(
                            pk=spec["artifact"],
                            project_id=turn.project_origin,
                            operation=project_measurements.OPERATION,
                            sha256=spec["input"],
                        )
                        written = active.filter(Exists(saved)).update(**fields)
                        if not written:
                            fields = {
                                "status": "stopped",
                                "notice": "Measurement input is no longer available.",
                            }
                            runner_reason = "stopped"
                            written = active.update(**fields)
                    else:
                        written = active.update(**fields)
                    if written:
                        runner_events.finished(
                            turn, fields["status"], fields.get("plan"), runner_reason
                        )
                    return written
            return active.update(**fields)
        # Commit results, accounting and the next claim together. The previous
        # worker must lose write access before another worker can pick up the run.
        with transaction.atomic():
            if not active.select_for_update().only("id").first():
                return 0
            if pending:
                lab_id = Conversation.objects.values_list("lab_id", flat=True).get(
                    pk=turn.thread_id
                )
                for call in pending:
                    record_calls(
                        lab_id,
                        call_route(turn, routes()[turn.route], call["stage"]),
                        [call],
                        turn.pk,
                    )
                settle(lab_id, pending, holds or {})
            leased = hasattr(turn, "_lease")
            if handoff and not leased:
                fields["started"] = None
            written = active.update(**fields)
            if handoff and leased:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT public.solvio_yield_investigation(%s)", [turn.pk])
                    if not cursor.fetchone()[0]:
                        raise DatabaseError("Investigation handoff rejected.")
            return written


@sync_to_async
def pipeline_tick(turn, stage, attachment=None, receipt=None, checkpoint=None):
    # Use started as the existing queue heartbeat. Never extend a different lease.
    revision = turn._proposal_spec["projectRevision"]
    with job_scope(turn), transaction.atomic():
        active = Turn.objects.filter(pk=turn.pk, status="running", started=turn.started)
        fields = {"stage": stage}
        if checkpoint:
            review = turn.plan["pipelineReview"]
            if "observed" in review:
                return False
            fields["plan"] = {**turn.plan, "pipelineReview": {**review, "observed": checkpoint}}
        if attachment:
            fields.update(
                status="complete",
                plan={**turn.plan, "pipelineReview": receipt},
                unread_since=timezone.now(),
            )
        if hasattr(turn, "_lease"):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT to_regprocedure('public.solvio_pipeline_tick(integer,jsonb)')"
                )
                if not cursor.fetchone()[0]:
                    raise pipeline_execution.ExecutionStopped(
                        "The PostgreSQL pipeline extension is not installed."
                    )
                if not active.select_for_update().exists():
                    return False
                cursor.execute(
                    "SELECT public.solvio_pipeline_tick(%s,%s::jsonb)",
                    [revision, json.dumps(attachment) if attachment else None],
                )
                started = cursor.fetchone()[0]
                if not started:
                    return False
                active = Turn.objects.filter(pk=turn.pk, status="running", started=started)
        else:
            if not Project.objects.filter(
                pk=turn.project_origin, lab_id=turn._proposal_spec["lab"], revision=revision
            ).exists():
                return False
            started = timezone.now()
            fields.update(started=started, attachment=attachment)
        if not active.update(**fields):
            return False
        if attachment:
            runner_events.finished(turn, "complete", fields["plan"])
        turn.started = started
        if checkpoint:
            turn.plan = fields["plan"]
        return True


@sync_to_async
def active_jobs(jobs):
    if not any(hasattr(job, "_lease") for job in jobs.values()):
        live = dict(
            Turn.objects.filter(
                pk__in=[job.pk for job in jobs.values()], status="running"
            ).values_list("pk", "started")
        )
        return {key for key, job in jobs.items() if job.pk in live and live[job.pk] == job.started}
    active = set()
    for key, turn in jobs.items():
        with job_scope(turn):
            if Turn.objects.filter(pk=turn.pk, status="running", started=turn.started).exists():
                active.add(key)
    return active


@sync_to_async
def previous_turns(turn):
    with job_scope(turn):
        # Question attachments intentionally omit plotting data. Resolve just the
        # authorized statistical result for local verification, outside model history.
        if turn.mode == "chat" and (ref := turn.plan.get("analysisRef")):
            saved_analysis = (
                Turn.objects.filter(
                    pk=ref,
                    thread_id=turn.thread_id,
                    project_origin=turn.project_origin,
                    status="complete",
                    plan__savedAnalysis=True,
                )
                .values_list("attachment", flat=True)
                .first()
            )
            figure = (saved_analysis or {}).get("figure") or {}
            if figure.get("kind") in {
                "regression",
                "forest",
                "bootstrap",
                "exploration",
                "mixed",
                "trajectory",
                "grouped",
                "survival",
                "cohort",
                "followup",
                "coverage",
            }:
                turn._statistic_figure = figure
        if (
            turn.plan.get("brief")
            or turn.plan.get("fresh")
            or turn.plan.get("claimRef")
            or "cohortEvidence" in turn.plan
        ):
            return []
        if ref := turn.plan.get("briefRef"):
            saved = Turn.objects.get(
                pk=ref,
                thread_id=turn.thread_id,
                status="complete",
                project_origin=turn.project_origin,
                route_fingerprint=turn.route_fingerprint,
                mode="chat",
            )
            turn._brief_text = saved.plan["brief"]["text"]
        return list(
            Turn.objects.filter(
                thread_id=turn.thread_id,
                status="complete",
                route=turn.route,
                route_fingerprint=turn.route_fingerprint,
            )
            .exclude(plan__has_key="reviewOf")
            .exclude(plan__has_key="savedAnalysis")
            .order_by("-created")[:5]
        )


@sync_to_async
def review_subject(turn):
    with job_scope(turn):
        return Turn.objects.filter(
            pk=turn.plan["reviewOf"],
            thread_id=turn.thread_id,
            project_origin=turn.project_origin,
            thread__project_id=turn.project_origin,
            status="complete",
            plan__policy=turn.plan.get("policy"),
        ).first()


def call_route(turn, answer, stage):
    if stage.startswith("codeCheck") and turn.reviewer is not None:
        if not (chosen := reviewer_route(turn.reviewer)):
            raise AccessChanged
        return chosen
    claim_check = stage == "answerCheck" and (turn.plan.get("queries") or [{}])[0].get(
        "claimChecks"
    )
    if (
        stage in ("review", "reviewRetry", "revisionReview", "revisionCheck") or claim_check
    ) and turn.reviewer is not None:
        reviewer = reviewer_route(turn.reviewer)
        if not reviewer:
            raise AccessChanged
        return reviewer
    return answer


async def execute(turn):
    route = routes().get(turn.route)
    if (
        not route
        or (turn.provider, turn.model) != (route.provider, route.model)
        or (turn.route_fingerprint and turn.route_fingerprint != route.fingerprint)
        or not route.accepts(turn.reasoning)
        or (turn.reviewer is not None and not reviewer_route(turn.reviewer))
    ):
        await update_job(
            turn, status="failed", notice="The configured model changed. Please submit again."
        )
        return
    expected = turn.plan.get("policy")
    try:
        access = await job_services(turn, route, expected)
    except SearchChanged:
        await update_job(
            turn, status="failed", notice="Search settings changed. Refresh and submit again."
        )
        return
    if access is None:
        notice = (
            "The linked figure or project access changed. Check project Artifacts."
            if "recoveredRef" in turn.plan
            else "Workspace access changed."
        )
        if turn.plan.get("pipelineReview", {}).get("action") in pipeline_proposals.QUESTIONS:
            notice = "The proposal expired or project access, execution policy or lab approval changed. Reopen /nfcore to review."
        elif turn.plan.get("pipelineReview", {}).get("action") == "runMean":
            notice = "Input, access or approval changed. Use /workflow for a new review."
        elif turn.plan.get("pipelineReview", {}).get("action") == "launch":
            notice = (
                "Access or execution policy changed before launch. Request a fresh workflow plan."
            )
        review = turn.plan.get("pipelineReview", {})
        reason = "access"
        if review.get("action") in ("launch", "execute", "runMean") and not review.get("observed"):
            reason = await sync_to_async(runner_events.permission_reason)(
                review["action"] == "launch", review
            )
        await update_job(turn, status="stopped", notice=notice, runner_reason=reason)
        return

    review = turn.plan.get("pipelineReview", {})
    if review.get("action") in ("launch", "execute", "runMean"):
        turn._runner_started = monotonic()
    if review.get("action") == "execute":

        async def refresh(stage, attachment=None, receipt=None, checkpoint=None):
            if await job_services(turn, route, expected) is None or not await pipeline_tick(
                turn, stage, attachment, receipt, checkpoint
            ):
                raise pipeline_execution.ExecutionStopped(
                    "Access, project or approval changed. Run stopped."
                )

        try:
            snapshot, receipt = await pipeline_execution.execute(turn, refresh)
            await refresh("Synthetic pipeline verified", snapshot, receipt)
        except pipeline_execution.ExecutionStopped as exc:
            if await update_job(
                turn, status="stopped", notice=str(exc), runner_reason=exc.reason
            ) and getattr(turn, "_dispatched", False):
                await asyncio.to_thread(pipeline_execution.cancel, review)
        except (pipeline_execution.Interrupted, TimeoutError):
            await update_job(
                turn,
                status="failed",
                runner_reason="interrupted",
                notice="Connection lost. Reconnect to check this run and retrieve its verified result without starting another job.",
            )
        except (ValueError, KeyError, TypeError, OSError, httpx.HTTPError):
            await update_job(
                turn,
                status="failed",
                notice="No verified result received. Check the runner before proposing another run. This authorization cannot be reused.",
            )
        return
    if review.get("action") == "readiness":
        if not await update_job(turn, stage="Inspecting the local runner"):
            return
        result = await pipeline_readiness.inspect(turn._proposal_spec)
        if await job_services(turn, route, expected) is None:
            await update_job(
                turn, status="stopped", notice="Access or approval changed. Check discarded."
            )
            return
        spec = turn._proposal_spec
        if result.get("instance") and pipeline_proposals.enabled(spec["lab"], turn._pipeline_owner):
            revision = await sync_to_async(pipeline_proposals.launch_policy)()
            if revision:
                review = {
                    **review,
                    "policyUpdated": revision,
                    "launchUntil": pipeline_proposals.launch_window(result, spec).isoformat(),
                }
            else:
                review = {**review, "launchPaused": True}
        await update_job(
            turn,
            status="complete",
            stage="Runner check saved",
            plan={**turn.plan, "pipelineReview": {**review, "readiness": result}},
        )
        return
    if review.get("action") in ("launch", "runMean"):
        measurement = review["action"] == "runMean"
        try:
            if measurement:
                result = await project_measurements.dispatch(
                    review, turn._measurements, partial(update_job, turn)
                )
            else:
                result = await pipeline_review.dispatch(review, partial(update_job, turn))
        except (httpx.HTTPError, ValueError, KeyError, OSError, ImportError, TimeoutError) as exc:
            log.warning("Nextflow workflow unavailable (%s)", type(exc).__name__)
            reason = "verification"
            if isinstance(exc, runner_events.LaunchDenied):
                reason = exc.reason
            elif isinstance(exc, httpx.HTTPStatusError):
                reason = "dispatch"
            elif isinstance(exc, httpx.ConnectError):
                reason = "offline"
            await update_job(
                turn,
                status="failed",
                runner_reason=reason,
                notice="Could not verify the workflow. Check the local runner before reviewing a new plan. No automatic retry.",
            )
            return
        # A pause blocks new jobs. Recheck ownership and access on return
        # without discarding a verified result from an already accepted attempt.
        if await job_services(turn, route, expected, verified_result=True) is None:
            await update_job(
                turn, status="stopped", notice="Workspace access changed.", runner_reason="stopped"
            )
            return
        await update_job(
            turn,
            status="complete",
            stage="Measurement result verified" if measurement else "Synthetic result verified",
            plan={**turn.plan, "pipelineReview": {**review, "result": result}},
        )
        return

    if turn.plan.get("savedAnalysis"):
        # Saving a result or a workflow review never invokes inference or a runner.
        await update_job(turn, status="complete", stage="Saved in chat")
        return

    async def recheck():
        try:
            return await job_services(turn, route, expected) == access
        except SearchChanged:
            return False

    # Kept on the turn so that a shutdown can still account for an interrupted call.
    holds = turn._holds = {}

    async def reserve(stage):
        holds[stage] = await reserve_call(turn, call_route(turn, route, stage))

    with run_access(access.services, access.review, recheck, reserve), collect_calls(turn.usage):
        if "comparison" in turn.plan:
            await fill_table(turn, route, holds)
        else:
            await (write_code if "generated" in turn.plan else stream_job)(turn, route, holds)


async def fill_table(turn, route, holds):
    """Compare papers and save the table with the use of the model after each one."""
    saved = len(turn.usage)

    async def save(**fields):
        nonlocal saved
        pending = turn.usage[saved:]
        kept = await update_job(turn, pending=pending, holds=holds, usage=turn.usage, **fields)
        saved += len(pending)
        return kept

    try:
        await paper_comparisons.run(turn, route, save)
    except AccessChanged:
        await save(status="stopped", notice="Workspace access changed.")


@sync_to_async
def beat(turn, stage):
    """Extend this worker's claim while the model writes. Never extend another's."""
    now = timezone.now()
    active = Turn.objects.filter(pk=turn.pk, status="running", started=turn.started)
    if not active.update(started=now, stage=stage, plan=turn.plan):
        raise AccessChanged
    turn.started = now


@sync_to_async
def queue_programs(turn, jobs, pending, holds):
    """Queue the programs and let go of the question in one step."""
    with transaction.atomic():
        for job in jobs:
            run = code_runs.submit_chat(turn, job.language, job.program, job.purpose, job.extra)
            if not job.purpose:
                turn.plan["generated"]["attempts"].append(str(run.pk))
        if not update_job.func(
            turn,
            pending=pending,
            holds=holds,
            plan=turn.plan,
            usage=turn.usage,
            stage="Checking the answer · waiting for a worker"
            if "checking" in turn.plan["generated"]
            else "Waiting for a worker",
        ):
            raise AccessChanged


@sync_to_async
def hand_on(turn, become, pending, holds):
    """Queue this turn again as something else, together with its accounting."""
    with transaction.atomic():
        lab_id = Conversation.objects.values_list("lab_id", flat=True).get(pk=turn.thread_id)
        if lab_id:
            Lab.objects.select_for_update().get(pk=lab_id)
        fields = become()
        if not update_job.func(turn, pending=pending, holds=holds, usage=turn.usage, **fields):
            raise AccessChanged


async def write_code(turn, route, holds):
    saved = len(turn.usage)
    ask = partial(code_chat.ask, route, turn.reasoning, partial(beat, turn))
    second = ask
    if turn.reviewer is not None:
        chosen = reviewer_route(turn.reviewer)
        second = partial(code_chat.ask, chosen, turn.reviewer["reasoning"], partial(beat, turn))
    kept = turn.plan["generated"]
    try:
        # A worker reads a large file once before the first question about it.
        reading = await sync_to_async(large_files.prepare)(turn)
        if reading is True:
            return
        if reading:
            job = code_chat.Job("python", reading[0], large_files.PURPOSE, reading[1])
            await queue_programs(turn, [job], [], holds)
            return
        if kept.get("kind") == "method":
            outcome = await lab_methods.prepare(turn, partial(ask, system=lab_methods.PROMPT))
        elif kind := research_tasks.PROMPTS.get(kept.get("kind")):
            outcome = await research_tasks.advance(turn, partial(ask, system=kind))
        elif kept.get("kind") == reproduce.KIND:
            outcome = await reproduce.advance(turn)
        elif "method" in kept:
            outcome = await lab_methods.advance(turn)
        else:
            outcome = await code_chat.advance(turn, ask, second)
        if outcome is None:
            return
        if outcome.jobs:
            await queue_programs(turn, outcome.jobs, turn.usage[saved:], holds)
            return
        if outcome.become:
            await hand_on(turn, outcome.become, turn.usage[saved:], holds)
            return
        fields = outcome.fields
    except (PolicyError, large_files.CannotRead) as exc:
        fields = dict(status="failed", notice=str(exc))
    except (ProviderError, BudgetDenied) as exc:
        fields = dict(status="failed", notice=str(exc))
    except AccessChanged:
        fields = dict(status="stopped", notice="Workspace access changed.")
    except TimeoutError:
        fields = dict(status="failed", notice="The model took too long. Try again.")
    if fields["status"] == "failed" and "checking" in turn.plan["generated"]:
        # The answer is already there. Keep it and say that the checks didn't finish.
        fields = await sync_to_async(code_chat.conclude)(turn, fields["notice"])
    await update_job(
        turn,
        pending=turn.usage[saved:],
        holds=holds,
        usage=turn.usage,
        **{"plan": turn.plan, **fields},
    )


async def stream_job(turn, route, holds):
    # A one-turn selection is a boundary. Skipping across it could make a reference
    # to "study 2" silently resolve to an older, unrelated public search.
    history = []
    rechecking = "reviewOf" in turn.plan
    if not rechecking and turn.mode != "collection" and not turn.project_context:
        for item in await previous_turns(turn):
            if (
                (
                    turn.mode != "chat"
                    and ("cohortEvidence" in item.plan or "findingRef" in item.plan)
                )
                or item.plan.get("recoveredRef") != turn.plan.get("recoveredRef")
                or (
                    turn.plan.get("recoveredRef")
                    and item.plan.get("analysisFocus") != turn.plan.get("analysisFocus")
                )
                or (turn.mode != "chat" and item.plan.get("analysisRef"))
                or item.project_origin != turn.project_origin
                or item.project_context
                or item.mode == "collection"
            ):
                break
            history.append(item)
            if item.plan.get("brief") or item.plan.get("fresh"):
                break
    last_write = 0
    last_stage = None
    saved = len(turn.usage)
    turn._papers = papers.limit(turn)
    if turn.plan.get("pictures"):
        if not await update_job(turn, stage="Opening the picture"):
            return
        try:
            turn._pictures = await pictures.load(turn)
        except ProviderError as exc:
            await update_job(turn, status="failed", stage="Stopped", notice=str(exc))
            return

    if turn.plan.get("pdfs"):
        if not await update_job(turn, stage="Opening the PDF"):
            return
        try:
            await paper_questions.load(turn)
            # A long PDF can take minutes. The answer gets its full time after that.
            await beat(turn, "Opening the PDF")
        except ProviderError as exc:
            await update_job(turn, status="failed", stage="Stopped", notice=str(exc))
            return
        except AccessChanged:
            # The question was stopped in the meantime.
            return
        if "updateOf" not in turn.plan:
            turn._earlier_reading = paper_questions.noted(turn, history)
    if "more" in turn.plan:
        if not await update_job(turn, stage="Finding the next papers"):
            return
        try:
            await paper_questions.continue_search(turn)
        except (ProviderError, httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            notice = str(exc) if isinstance(exc, ProviderError) else paper_questions.NO_MORE
            await update_job(turn, status="failed", stage="Stopped", notice=notice)
            return
        except AccessChanged:
            await update_job(turn, status="stopped", notice="Workspace access changed.")
            return
    if "updateOf" in turn.plan:
        history = paper_questions.before(turn, history)

    await sync_to_async(paper_comparisons.carry)(turn, history)

    async def save_batch(batch):
        # Keep partial records in the worker-only retrieval field. The UI gets counts.
        stage = f"Checking PubMed · {len(batch['rows']):,} of {len(batch['ids']):,} records"
        if not await update_job(turn, retrieval={"pubmedBatch": batch}, stage=stage):
            raise AccessChanged

    steps = (
        run(turn, history, route, subject=await review_subject(turn))
        if rechecking
        else run(turn, history, route, save_batch=save_batch)
    )
    async with aclosing(steps) as steps:
        async for snapshot in steps:
            now = monotonic()
            # A paper that was read changes the plan, sometimes without a new stage.
            stage = (
                snapshot.stage,
                snapshot.plan.get("reading", {}).get("step"),
                snapshot.plan.get("datasets", {}).get("step"),
            )
            if snapshot.status == "running" and last_stage == stage and now - last_write < 0.12:
                continue
            update = dict(
                status=snapshot.status,
                stage=snapshot.stage[:100],
                answer=snapshot.answer,
                notice=snapshot.notice,
            )
            pending = []
            if last_stage != stage or snapshot.status != "running":
                pending = turn.usage[saved:]
                update.update(
                    retrieval=snapshot.retrieval,
                    searches=snapshot.searches,
                    sources=snapshot.sources,
                    plan=snapshot.plan,
                    review=snapshot.review,
                    usage=turn.usage,
                )
            if not await update_job(turn, pending=pending, holds=holds, **update):
                return
            saved += len(pending)
            last_write, last_stage = now, stage


# Each restart repeats the interrupted model call, which may already have been billed.
RESTARTS = 3
SHUT_DOWN = "The worker shut down. Please retry."


def release(job):
    """Let another worker continue a generated question or a table from its last saved step."""
    saved = (
        Turn.objects.select_for_update()
        .filter(pk=job.pk, started=job.started, status="running")
        .filter(Q(plan__has_key="generated") | Q(plan__has_key="comparison"))
        .first()
    )
    if not saved:
        return False
    if "comparison" in saved.plan:
        if hasattr(job, "_lease"):
            # Only the sweep may queue it again on this profile.
            return True
        fields = paper_comparisons.requeued(saved) or dict(status="stopped", notice=SHUT_DOWN)
        update_job.func(
            job,
            pending=job.usage[len(saved.usage) :],
            holds=getattr(job, "_holds", {}),
            usage=job.usage,
            **fields,
        )
        return True
    if saved.code_runs.filter(state__in=code_runs.ACTIVE).exists():
        # It waits for its program, which hands the question back when it ends.
        return True
    kept = saved.plan["generated"]
    kept["restarts"] = kept.get("restarts", 0) + 1
    if kept["restarts"] <= RESTARTS:
        fields = dict(started=None, stage="Resuming after a restart", plan=saved.plan)
    elif "checking" in kept:
        fields = code_chat.conclude(saved, "The worker was interrupted.")
    else:
        fields = dict(status="stopped", notice=SHUT_DOWN)
    update_job.func(
        job,
        pending=job.usage[len(saved.usage) :],
        holds=getattr(job, "_holds", {}),
        usage=job.usage,
        **fields,
    )
    return True


@sync_to_async
def shutdown_job(job):
    # Use committed state, since cancellation may interrupt a checkpoint write.
    with job_scope(job), transaction.atomic():
        if release(job):
            return
        active = Turn.objects.filter(
            pk=job.pk, started=job.started, status="running", retrieval__isnull=True
        )
        if active.filter(
            plan__pipelineReview__action="execute", plan__pipelineReview__has_key="observed"
        ).update(
            status="failed",
            unread_since=timezone.now(),
            notice="The worker shut down. Reconnect to the existing run.",
        ):
            runner_events.finished(job, "failed", reason="shutdown")
            return
        if active.update(status="stopped", notice=SHUT_DOWN):
            runner_events.finished(job, "stopped", reason="shutdown")


async def work(turn):
    """Do one job, then let a research task it belongs to continue."""
    in_task = "task" in turn.plan
    await execute(turn)
    if in_task:
        await research_tasks.proceed(turn.thread_id)


class Repeated:
    """Work that is started again and again in the background, one at a time."""

    def __init__(self, start, pause, trouble):
        self.start, self.pause, self.trouble = start, pause, trouble
        self.task, self.due = None, 0

    def tick(self):
        if self.task is not None and self.task.done():
            if not self.task.cancelled() and (failure := self.task.exception()):
                log.error("%s (%s)", self.trouble, type(failure).__name__)
            self.task = None
        if self.task is None and monotonic() >= self.due:
            self.task = asyncio.create_task(self.start())
            self.due = monotonic() + self.pause

    def stop(self):
        """Tell the work to end. What it returns waits until it has."""
        if self.task is not None:
            self.task.cancel()
        return asyncio.gather(*filter(None, [self.task]), return_exceptions=True)


async def serve():
    """Run outside request lifetimes, with atomic claims across worker processes."""
    workers = {}
    last_sweep = 0
    chores = [
        Repeated(lambda: pdf_files.poll(), 1.5, "Reading a PDF failed"),
        Repeated(lambda: dataset_records.poll(), 1, "Reading a public study failed"),
        Repeated(lambda: dataset_copies.poll(), 1.5, "Saving a public study failed"),
        Repeated(lambda: study_lists.poll(), 60, "Renewing the list of a collection failed"),
        Repeated(lambda: study_releases.poll(), 3, "Study watch failed"),
        Repeated(lambda: watches.poll(), 15, "PubMed watch failed"),
    ]
    try:
        while True:
            try:
                for chore in chores:
                    chore.tick()
                if monotonic() - last_sweep > 15:
                    await expire()
                    last_sweep = monotonic()
                if workers:
                    active = await active_jobs({key: job for key, (job, _) in workers.items()})
                    for key, (_, task) in list(workers.items()):
                        if task.done() or key not in active:
                            if not task.done():
                                task.cancel()
                            (result,) = await asyncio.gather(task, return_exceptions=True)
                            if isinstance(result, Exception):
                                log.error("Worker task failed (%s)", type(result).__name__)
                            del workers[key]
                while len(workers) < settings.CONCURRENCY and (turn := await claim()):
                    # The same run can be reclaimed before its old task exits.
                    workers[turn.pk, turn.started] = (turn, asyncio.create_task(work(turn)))
            except DatabaseError as exc:
                log.error("Queue unavailable (%s)", type(exc).__name__)
                await asyncio.sleep(2)
            await asyncio.sleep(0.4)
    finally:
        # Questions are saved first, because ending the transfer of a large file can take a while.
        ending = [chore.stop() for chore in chores]
        for _, task in workers.values():
            task.cancel()
        await asyncio.gather(*(task for _, task in workers.values()), return_exceptions=True)
        for job, _ in workers.values():
            try:
                await shutdown_job(job)
            except Exception as exc:
                # One question must not keep the others from being saved.
                log.error("Shutdown failed (%s)", type(exc).__name__)
        await asyncio.gather(*ending)
