"""Opt-in refits for explicitly labelled, complete library releases."""

import csv
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import connection, transaction
from django.db.models import Max
from django.db.models.fields.json import KT
from django.http import Http404, HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from pydantic import BaseModel, ConfigDict, Field

from . import (
    anndata_pilot,
    library_pilot,
    library_storage,
    release_sensitivity,
    research_files,
    study_validation,
)
from .access import Attachment, FileInspection, body, error, limited, owned
from .library_contract import Plan, Term
from .library_preparation import pinned
from .models import LibraryVersion, StudyWatch, Turn
from .preparation_rules import InvalidRule


class Subscription(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline: uuid.UUID
    protocol: FileInspection | None = None
    schedule: study_validation.Schedule | None = None
    threshold: float | None = Field(default=None, gt=0, le=1e100, strict=True)


def supported():
    # The separate PostgreSQL queue role cannot read the library or append results.
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regprocedure('public.solvio_claim()') IS NULL")
        return cursor.fetchone()[0]


def design(turn):
    data = Attachment.model_validate(turn.attachment)
    plan = data.storedPlan
    if (
        not turn.plan.get("savedAnalysis")
        or not plan
        or not data.joinedSource
        or plan.unit == "updated"
        or not data.storedFit.investigation
        or not plan.key
    ):
        raise ValueError
    return plan, [data.inspection, data.joinedSource, *data.additionalSources]


def sources(request, lab, turn, protocol):
    plan, pins = design(turn)
    versions = [pinned(request, lab, pin) for pin in pins]
    guide = pinned(request, lab, FileInspection.model_validate(protocol)) if protocol else None
    study_validation.check_scope(versions, guide)
    if (
        turn.project_origin != turn.thread.project_id
        or versions[0].file.project_id != turn.project_origin
    ):
        raise Http404
    return plan, versions, guide


def snapshot(versions):
    return [pin(v).model_dump() for v in versions]


def assembled(versions, group, decision):
    # Later uploads under the same label cannot replace an approved baseline
    # version, including during lease recovery or a manual retry.
    reuse = {item["id"] for item in decision["originals"]}
    selected = [v if str(v.pk) in reuse else group.get(v.file_id) for v in versions]
    if None in selected or snapshot(selected) != decision["sources"]:
        raise Http404
    return selected


def releases(watch, versions):
    # Immutable labels can arrive interleaved. Order complete sets by last
    # upload or explicit completion, never by matching version numbers.
    ids = [v.file_id for v in versions]
    groups = {}
    for v in (
        LibraryVersion.objects.filter(
            file_id__in=ids,
            created__gte=watch.created,
            release__isnull=False,
            store__in=library_storage.stores(),
        )
        .exclude(release__in=watch.completed)
        .select_related("file")
        .defer("columns", "preparation")
        .order_by("created", "pk")
    ):
        groups.setdefault(v.release, {})[v.file_id] = v
    ready = []
    for label, decision in watch.reuse.items():
        if label not in watch.completed:
            selected = assembled(versions, groups.pop(label, {}), decision)
            ready.append((datetime.fromisoformat(decision["at"]), label, selected))
    partial = {}
    for label, group in groups.items():
        if len(group) == len(ids):
            ready.append((max(v.created for v in group.values()), label, [group[k] for k in ids]))
        else:
            partial[label] = group
    return {label: selected for _, label, selected in sorted(ready)}, partial


def blocked_labels(watch, versions, partial):
    # An earlier label on another input makes an ordinary replacement impossible.
    return set(
        LibraryVersion.objects.filter(
            file_id__in=[v.file_id for v in versions],
            release__in=list(partial),
            created__lt=watch.created,
        ).values_list("release", flat=True)
    )


def latest_numbers(versions):
    return dict(
        LibraryVersion.objects.filter(
            file_id__in=[v.file_id for v in versions], store__in=library_storage.stores()
        )
        .values("file_id")
        .annotate(latest=Max("number"))
        .values_list("file_id", "latest")
    )


def proposal(versions, label, group, latest):
    originals = [v for v in versions if v.file_id not in group]
    return dict(
        label=label,
        originals=snapshot(originals),
        newer={v.file.name: latest[v.file_id] for v in originals if latest[v.file_id] > v.number},
        incoming=snapshot(list(group.values())),
    )


def progress(watch, versions):
    ready, partial = releases(watch, versions)
    blocked = blocked_labels(watch, versions, partial)
    latest = latest_numbers(versions) if partial else {}
    return dict(
        completed=watch.completed,
        options=[
            proposal(versions, label, group, latest)
            for label, group in partial.items()
            if label not in blocked
        ],
        pinned=[
            dict(label=k, originals=watch.reuse[k]["originals"]) for k in ready if k in watch.reuse
        ],
        inputs=[dict(id=v.file_id, name=v.file.name, number=v.number) for v in versions],
        ready=next(iter(ready), None),
        queue=list(ready),
        pending={
            label: [v.file.name for v in versions if v.file_id not in group]
            for label, group in partial.items()
        },
        received={
            label: [dict(name=v.file.name, number=v.number, size=v.size) for v in group.values()]
            for label, group in partial.items()
        },
        blocked=sorted(blocked),
    )


class Reuse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    watch: uuid.UUID
    label: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$")
    newer: dict[str, int]
    originals: list[FileInspection] = Field(min_length=1, max_length=3)
    incoming: list[FileInspection] = Field(min_length=1, max_length=3)


def complete_with_originals(request, lab, active, payload):
    try:
        spec = Reuse.model_validate(payload)
        current = get_object_or_404(active.select_for_update(), pk=spec.watch)
        _, versions, guide = sources(request, lab, current.baseline, current.protocol)
        _, partial = releases(current, versions)
        group = partial.get(spec.label)
        if (
            not group
            or spec.label in blocked_labels(current, versions, partial)
            or proposal(versions, spec.label, group, latest_numbers(versions))
            != spec.model_dump(exclude={"watch"})
        ):
            return error(
                "The release changed. Check its files before choosing original versions.", 409
            )
        selected = [group.get(v.file_id, v) for v in versions]
        study_validation.check_scope(selected, guide)
    except InvalidRule as exc:
        return error(str(exc), 409)
    except ValueError:
        return error("Review the exact original and incoming versions for this release.")
    now = timezone.now()
    current.reuse[spec.label] = dict(
        at=now.isoformat(),
        originals=snapshot([v for v in versions if v.file_id not in group]),
        sources=snapshot(selected),
    )
    current.message = f"Release {spec.label} queued with selected original versions."
    fields = ["reuse", "message"]
    if not current.lease and not current.attempts:
        current.due = now
        fields.append("due")
    current.save(update_fields=fields)


def retryable(watch):
    """Only offer the last failed execution of each label in this subscription."""
    seen = set()
    for turn in (
        watch.thread.turns.filter(plan__studyRelease__watch=str(watch.pk))
        .order_by("-created", "-pk")
        .values(
            "id", "status", "plan__studyRelease__retryable", release=KT("plan__studyRelease__label")
        )
    ):
        label = turn["release"]
        if (
            label not in seen
            and label in watch.completed
            and turn["status"] == "failed"
            and turn["plan__studyRelease__retryable"]
        ):
            yield dict(id=str(turn["id"]), label=label)
        seen.add(label)


@require_http_methods(["GET", "POST", "PATCH", "DELETE"])
@transaction.atomic
def watch(request, pk):
    if not supported():
        return error("Background study checks are unavailable with separate database roles.", 409)
    lab = research_files.authorize(request, write=request.method in ("POST", "PATCH"))
    thread = get_object_or_404(owned(request).select_for_update(), pk=pk)
    active = StudyWatch.objects.filter(thread=thread)
    if request.method == "DELETE":
        try:
            key = uuid.UUID(request.GET.get("id", ""))
        except ValueError:
            return error("Choose a current investigation.")
        get_object_or_404(active, pk=key).delete()
        return JsonResponse({"watch": None})
    if request.method in ("POST", "PATCH"):
        if limited(request, "study-watch", 12):
            return error("Wait a minute before starting another investigation.", 429)
        if request.method == "POST" and active.exists():
            return error("Stop the existing background investigation in this chat first.", 409)
        if not (library_pilot.shared_available(lab) if lab else anndata_pilot.available(request)):
            return error("Enable the library runner for this workspace.", 409)
    payload = body(request) if request.method == "PATCH" else {}
    if "reuse" in payload:
        if set(payload) != {"reuse"}:
            return error("Choose one study release action.")
        failure = complete_with_originals(request, lab, active, payload["reuse"])
        if failure is not None:
            return failure
    elif request.method == "PATCH":
        try:
            target = uuid.UUID(str(payload["retry"]))
        except (ValueError, KeyError, TypeError):
            return error("Choose a failed study release to retry.")
        current = get_object_or_404(active.select_for_update())
        item = next((it for it in retryable(current) if it["id"] == str(target)), None)
        if not item:
            return error(
                "Only a runner or storage failure from this watch can be retried once per failure.",
                409,
            )
        label = item["label"]
        if current.lease or current.attempts:
            return error("Another release is in progress. Retry after it finishes.", 409)
        _, versions, _ = sources(request, lab, current.baseline, current.protocol)
        prior = thread.turns.get(pk=target).plan["studyRelease"]["sources"]
        actual = list(
            LibraryVersion.objects.select_related("file").filter(
                file_id__in=[v.file_id for v in versions],
                release=label,
                store__in=library_storage.stores(),
                created__gte=current.created,
            )
        )
        if label in current.reuse:
            try:
                actual = assembled(versions, {v.file_id: v for v in actual}, current.reuse[label])
            except Http404:
                return error("The selected input versions are no longer available.", 409)
        if {pin(v).id: pin(v).model_dump() for v in actual} != {s["id"]: s for s in prior}:
            return error("The failed release no longer matches its pinned inputs.", 409)
        current.completed.remove(label)
        current.due = timezone.now()
        current.message = f"Release {label} queued again. Validation will run before fitting."
        current.save(update_fields=["completed", "due", "message"])
    if request.method == "POST":
        try:
            spec = Subscription.model_validate(body(request))
            baseline = get_object_or_404(thread.turns, pk=spec.baseline, status="complete")
            protocol = spec.protocol.model_dump() if spec.protocol else None
            plan, versions, _ = sources(request, lab, baseline, protocol)
            schedule = None
            if spec.schedule:
                if protocol or len(versions) != 2:
                    raise InvalidRule(
                        "Use one roster and one visit file with either a protocol or a chat schedule."
                    )
                schedule = study_validation.bind_schedule(versions, spec.schedule)
                binding = schedule["binding"]
                if (
                    plan.bindings
                    or plan.visit != binding["clock"]
                    or plan.key != binding["rosterKey"]
                    or plan.key != binding["visitKey"]
                ):
                    raise InvalidRule(
                        "For a chat schedule use the saved model’s visit and participant headings. Supply a protocol for mapped fields."
                    )
        except (*library_storage.ERRORS, csv.Error):
            return error("Could not verify the original study files for this schedule.", 503)
        except InvalidRule as exc:
            return error(str(exc), 409)
        except ValueError:
            return error(
                "Choose a saved linked investigation and an optional positive change threshold."
            )
        StudyWatch.objects.create(
            thread=thread,
            baseline=baseline,
            protocol=protocol,
            schedule=schedule,
            threshold=spec.threshold,
            due=timezone.now(),
        )
    current = active.select_related("baseline").first()
    data = None
    if current:
        data = dict(
            id=current.pk,
            baseline=current.baseline_id,
            threshold=current.threshold,
            protocol=current.protocol,
            schedule=current.schedule,
            message=current.message,
            result=current.last_turn,
            inputs=[],
            pending={},
            retries=list(retryable(current)) if current.completed else [],
        )
        try:
            _, versions, _ = sources(request, lab, current.baseline, current.protocol)
            data.update(progress(current, versions))
        except (Http404, ValueError, InvalidRule):
            data["message"] = "The original files are unavailable. Stop and reselect the analysis."
    return JsonResponse({"watch": data}, headers=research_files.PRIVATE)


@sync_to_async
def claim():
    now = timezone.now()
    if not supported():
        return None
    due = StudyWatch.objects.filter(due__lte=now).order_by("due", "pk")
    pk = due.values_list("pk", flat=True).first()
    if pk:
        lease = uuid.uuid4()
        if due.filter(pk=pk).update(lease=lease, due=now + timedelta(minutes=10)):
            return pk, lease


@dataclass
class Release:
    watch: StudyWatch
    plan: Plan
    original: list
    latest: list
    guide: LibraryVersion | None
    label: str


def authorized(token):
    pk, lease = token
    watch = get_object_or_404(
        StudyWatch.objects.select_related("thread__owner", "baseline__thread"), pk=pk, lease=lease
    )
    request = HttpRequest()
    thread = watch.thread
    request.user = thread.owner
    if thread.lab_id:
        request.META["HTTP_X_SOLVIO_LAB"] = str(thread.lab_id)
    lab = research_files.authorize(request, write=True)
    if (
        not owned(request)
        .select_for_update()
        .filter(pk=thread.pk, project_id=thread.project_id)
        .exists()
        or watch.baseline.thread_id != thread.pk
        or watch.baseline.status != "complete"
        or not (
            research_files.can_investigate(lab)
            if lab
            else settings.ANNDATA_PILOT and not settings.PRODUCTION
        )
    ):
        raise Http404
    plan, original, guide = sources(request, lab, watch.baseline, watch.protocol)
    return watch, plan, original, guide


def defer(watch, seconds=12, **fields):
    StudyWatch.objects.filter(pk=watch.pk, lease=watch.lease).update(
        lease=None, due=timezone.now() + timedelta(seconds=seconds), **fields
    )


@sync_to_async
@transaction.atomic
def pick(token):
    watch, plan, original, guide = authorized(token)
    ready, _ = releases(watch, original)
    if not ready or watch.thread.turns.filter(status__in=("running", "awaiting")).exists():
        defer(watch)
        return None
    label, latest = next(iter(ready.items()))
    return Release(watch, plan, original, latest, guide, label)


def pin(v):
    return FileInspection(id=str(v.pk), name=v.file.name, number=v.number, sha256=v.sha256)


def checked(token, job):
    """Renew the lease at each verified stage. Six sequential fits can exceed ten minutes."""
    watch, plan, original, guide = authorized(token)
    if (
        job.plan != plan
        or watch.schedule != job.watch.schedule
        or job.guide != guide
        or job.original != original
        or not StudyWatch.objects.filter(pk=watch.pk, lease=watch.lease).update(
            due=timezone.now() + timedelta(minutes=10)
        )
    ):
        raise Http404
    decision = watch.reuse.get(job.label)
    if decision and snapshot(job.latest) != decision["sources"]:
        raise Http404
    for v, old in zip(job.latest, original, strict=True):
        if decision and v == old and pin(old).model_dump() in decision["originals"]:
            continue  # sources() rechecked the original version under the current user's access.
        if not LibraryVersion.objects.filter(
            pk=v.pk,
            file=old.file,
            sha256=v.sha256,
            store__in=library_storage.stores(),
            release=job.label,
        ).exists():
            raise Http404
    return watch


def validate(job, *, original=False):
    versions = job.original if original else job.latest
    study_validation.check_scope(versions, job.guide)
    spec = study_validation.Request(
        sources=[pin(v) for v in versions],
        protocol=pin(job.guide) if job.guide else None,
        schedule=job.watch.schedule["rule"] if job.watch.schedule else None,
    )
    report = study_validation.validate(spec, versions, job.guide)
    if job.watch.schedule and report["binding"] != job.watch.schedule["binding"]:
        raise InvalidRule(
            "The roster or visit columns changed. Review the release against the original schedule."
        )
    for i, table in enumerate(report["tables"]):
        mapping = {b.column: b.field for b in job.plan.bindings if b.source == i}
        if (
            mapping.get(table["key"], table["key"]) != job.plan.key
            or job.plan.visit
            and table["visit"]
            and mapping.get(table["visit"], table["visit"]) != job.plan.visit
        ):
            raise InvalidRule("Check that the validation keys match the saved analysis.")
    return report


def refit_plan(old, versions):
    inputs = [library_pilot.describe(pin(v), v, None) for v in versions]
    return Plan.model_validate(
        {
            **old.model_dump(),
            **inputs[0].model_dump(),
            "other": inputs[1],
            "additional": inputs[2:],
            "previous": None,
        }
    )


def change_rules(family, a, b, threshold, *, review_scale=False):
    """Apply the same deterministic rules to primary and sensitivity estimates."""
    null = 1 if family in ("cox", "logistic") else 0
    reasons = {}
    if review_scale:
        reasons["scale"] = "Check the measurement scale before interpreting the raw comparison."
    if a.value < null < b.value or b.value < null < a.value:
        reasons["direction"] = "The estimate reversed direction."
    if (a.low <= null <= a.high) != (b.low <= null <= b.high):
        reasons["interval"] = f"Whether the 95% interval includes {null} changed."
    if threshold is not None and abs(Decimal(str(a.value)) - Decimal(str(b.value))) >= Decimal(
        str(threshold)
    ):
        reasons["threshold"] = f"The absolute shift reached the selected threshold of {threshold}."
    return reasons


def timing_decision(recorded, timing, threshold):
    """Describe hypothetical alerts without changing what was sent for the recorded data."""
    if not timing.get("rows"):
        return None, "The effect of visit timing on the alert rules could not be verified."
    a, b = [Term.model_validate(row["term"]) for row in timing["rows"]]
    scheduled = change_rules("repeated", a, b, threshold)
    if not recorded and not scheduled:
        note = "Neither set of visit times triggers an alert."
    elif recorded and not scheduled:
        note = "The alert depends on visit timing. No rule would trigger at scheduled times."
    elif not recorded:
        note = "Only scheduled times would trigger an alert. Recorded times remain primary."
    elif set(scheduled) == set(recorded):
        note = "The same alert rules hold at scheduled times."
    else:
        note = "Both sets of times trigger an alert, but the reasons differ."
    if scheduled and set(scheduled) != set(recorded):
        detail = " ".join(scheduled.values())
        note += " At scheduled times, " + detail[0].lower() + detail[1:]
    return list(scheduled), note


def comparison(family, before, after, threshold, *, review_scale=False):
    a, b = before.terms[0], after.terms[0]
    if a.label != b.label or before.investigation.coding != after.investigation.coding:
        raise InvalidRule("The model contrast or category coding changed. Review both versions.")
    metric = {
        "cox": "hazard ratio",
        "logistic": "odds ratio",
        "repeated": "marginal coefficient",
    }.get(family, "coefficient")
    reasons = change_rules(family, a, b, threshold, review_scale=review_scale)

    def stats(t, fit):
        sample = f"n = {fit.used}"
        if family == "repeated":
            sample = (
                f"{fit.used} visits from {fit.investigation.diagnostics.participants} participants"
            )
        return f"{t.value:.6g} (95% CI {t.low:.6g} to {t.high:.6g}, {sample})"

    detail = " ".join(reasons.values()) or "No configured alert condition was met."
    return dict(recorded=list(reasons), detail=detail), (
        f"{a.label} ({metric}). Original {stats(a, before)}. "
        f"Release {stats(b, after)}. {detail} This comparison does not test the difference between estimates."
    )


def result(job, report, before, after, plan, sensitivity):
    if before.environment != after.environment or before.image != after.image:
        raise InvalidRule("The execution environment changed between fits.")
    fit = after.result.fit
    scale = (sensitivity or {}).get("scaleCheck", {})
    review, summary = comparison(
        plan.family,
        before.result.fit,
        fit,
        job.watch.threshold,
        review_scale=bool(scale.get("patterns")),
    )
    timing = (sensitivity or {}).get("timing")
    if timing:
        scheduled, note = timing_decision(review["recorded"], timing, job.watch.threshold)
        review["scheduled"] = scheduled
        review["timingNote"] = note
        sensitivity["explanation"] = note + " " + sensitivity["explanation"]
    if scale.get("note"):
        summary += " " + scale["note"]
    if sensitivity:
        counts = ""
        if "common" in sensitivity:
            counts = f"Complete cases shared {sensitivity['common']}, newly included {sensitivity['entered']}, no longer included {sensitivity['left']}. "
        summary += " " + counts + sensitivity["explanation"]
    if decision := job.watch.reuse.get(job.label):
        names = ", ".join(f"{v['name']} v{v['number']}" for v in decision["originals"])
        summary += f" Reused original inputs by request · {names}. Check that these measurements still apply."
    pins = report["sources"]
    text = (
        f"{plan.field} · Study release {job.label}. {summary} "
        f"{fit.missing} rows excluded for missing values. {report['shared']} participants matched across release files. "
        f"Validation SHA-256 {report['digest']}.\nImage {after.image}\nReader {after.environment.script}\nDependency lock {after.environment.lock}"
    )
    attachment = Attachment(
        name="stored-summary.txt",
        text=text,
        inspection=pins[0],
        joinedSource=pins[1],
        additionalSources=pins[2:],
        storedPlan=plan,
        storedFit=fit,
        chart=dict(
            title="Study release " + job.label,
            axis="Estimate and 95% CI",
            synthetic=False,
            rows=[dict(label=t.label, value=t.value) for t in fit.terms],
        ),
    )
    # Use the actual control fit paired with this release. The analysis saved
    # when monitoring began may have run with a different runner image.
    original = before.result.fit
    reference = dict(
        sources=[pin(v).model_dump() for v in job.original],
        used=original.used,
        term=original.terms[0].model_dump(),
        image=before.image,
        environment=before.environment.model_dump(),
    )
    if plan.family == "repeated" and original.panel:
        reference["repeated"] = dict(
            panel=original.panel.model_dump(),
            **original.investigation.diagnostics.model_dump(
                include={"participants", "singletons", "largest"}
            ),
        )
    return (
        review,
        summary,
        attachment.model_dump(mode="json", exclude_unset=True),
        sensitivity,
        reference,
    )


@sync_to_async
@transaction.atomic
def finish(token, job, report, outcome=None, problem="", retry=False):
    watch = checked(token, job)
    if watch.thread.turns.filter(status__in=("running", "awaiting")).exists():
        defer(watch)
        return
    if retry and watch.attempts < 3:
        defer(
            watch,
            30 * 2**watch.attempts,
            attempts=watch.attempts + 1,
            message=f"Release {job.label} · Storage or runner unavailable. Retrying automatically.",
        )
        return
    baseline = watch.baseline
    review, summary, attachment, sensitivity, reference = outcome or (
        None,
        problem,
        None,
        None,
        None,
    )
    alert = bool(problem or (review and review["recorded"]))
    message = "Check study data" if problem else "Study change" if alert else "Study update"
    if (sensitivity or {}).get("scaleCheck", {}).get("patterns"):
        message = "Check measurement scale"
    question = f"{message} · {job.label}"
    turn = Turn.objects.create(
        thread=watch.thread,
        project_origin=baseline.project_origin,
        question=question,
        mode="chat",
        model=baseline.model,
        provider=baseline.provider,
        route=baseline.route,
        route_fingerprint=baseline.route_fingerprint,
        status="failed" if problem else "complete",
        stage="Study release",
        notice=problem,
        attachment=attachment,
        unread_since=timezone.now() if alert else None,
        plan={
            "savedAnalysis": True,
            "studyRelease": dict(
                label=job.label,
                watch=str(watch.pk),
                retryable=retry,
                baseline=str(baseline.pk),
                threshold=watch.threshold,
                validation=report,
                **({"lockedSchedule": watch.schedule} if watch.schedule else {}),
                sensitivity=sensitivity,
                reference=reference,
                sources=snapshot(job.latest),
                reuse=watch.reuse.get(job.label),
                alert=alert,
                alertReview=review,
            ),
        },
    )
    watch.thread.save(update_fields=["updated"])
    defer(
        watch,
        0,
        completed=watch.completed + [job.label],
        attempts=0,
        last_turn=turn.pk,
        message=(question + " · " + summary)[:500],
    )


async def process(token, job):
    report = None

    async def recheck():
        await sync_to_async(transaction.atomic(checked))(token, job)

    try:
        report = await sync_to_async(validate, thread_sensitive=False)(job)
        if not report["passed"]:
            raise InvalidRule(
                "Study checks failed. Review the flagged records and submit a corrected release."
            )
        if any(t["participants"] != report["shared"] for t in report["tables"]):
            raise InvalidRule(
                "Participant coverage differs across files. Review the release before a manual refit."
            )
        fits = []
        for versions in (job.original, job.latest):
            await recheck()
            plan = refit_plan(job.plan, versions)
            fit = await library_pilot.execute(plan, versions, recheck)
            if isinstance(fit, JsonResponse):
                return await finish(
                    token,
                    job,
                    report,
                    problem=json.loads(fit.content)["error"],
                    retry=fit.status_code in (429, 502, 503),
                )
            fits.append(fit)
        if plan.family == "repeated":
            sensitivity = await release_sensitivity.investigate_timing(
                job, fits, report, lambda: validate(job, original=True), recheck
            )
        else:
            sensitivity = await release_sensitivity.investigate(job, fits, recheck)
        outcome = result(job, report, *fits, plan, sensitivity)
    except InvalidRule as exc:
        return await finish(token, job, report, problem=str(exc))
    except (ValueError, csv.Error):
        return await finish(
            token,
            job,
            report,
            problem="Check release columns, formats and model settings. No verified fit was saved.",
        )
    except library_storage.ERRORS:
        return await finish(
            token,
            job,
            report,
            problem="Study storage unavailable. Check the files and retry.",
            retry=True,
        )
    await finish(token, job, report, outcome)


async def poll():
    token = await claim()
    if not token:
        return
    try:
        job = await pick(token)
        if job:
            await process(token, job)
    except (Http404, PermissionDenied):
        # Revocation, deletion, a move or a superseded lease cannot publish.
        await StudyWatch.objects.filter(pk=token[0], lease=token[1]).adelete()
