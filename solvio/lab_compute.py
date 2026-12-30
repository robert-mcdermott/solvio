"""Create signed analysis plans from an existing chat and project library version."""

import csv
import io
import json
import re
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods

from . import compute_service as service
from . import (
    endpoint_scan,
    library_storage,
    model_forecast,
    model_trials,
    single_trials,
    storage_trials,
    stream_clinical,
    stream_jobs,
    worker_pool,
)
from .access import FileInspection, body, error, projects, visible_threads
from .analysis_records import (
    AdjustedCohorts,
    AnalysisRecord,
    Regression,
    Survival,
    Workflow,
    WorkflowComparison,
)
from .audit import record
from .catalog import routes
from .compute_backend import PolicyError, choose_backend, reviewed_backend
from .compute_checks import (
    EXPERIMENT_SHA,
    FOLLOWUP,
    FORECAST_RULE,
    ITERATION,
    MODEL_RULE,
    POLICY,
    SINGLE_RULE,
    STORAGE_RULE,
    STORAGE_TRIAL_RULE,
    replay_sources,
    seal_trials,
    verify_models,
    verify_single,
)
from .compute_checks import selection as checked_selection
from .generated_contract import MODEL_ROWS, AdjustedSettings, ExplorePlan, ExploreSettings, r_check
from .labs import permits
from .library_contract import MAX_SIZE
from .models import LabComputation, LibraryVersion, Turn
from .project_survival import prepare_survival
from .research_files import PRIVATE, authorize
from .visit_contract import digest

SALT = "solvio.lab-compute.v1"
MISSING = {"", "na", "n/a", "null"}


def number(text):
    if len(text) > 64 or not re.fullmatch(
        r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text
    ):
        raise ValueError
    value = float(text)
    digits = re.split("[eE]", text)[0].lstrip("+-").replace(".", "").strip("0")
    if len(digits) > 15 or (digits and not 1e-12 <= abs(value) <= 1e12):
        raise ValueError
    return value


class StorageLimit(ValueError):
    pass


def load_table(version, *, large=False, roles=None, counts_only=False):
    """Stream the verified copy and retain only requested columns when roles are known."""
    maximum = 64 if roles is not None else 16 if large else 1
    row_limit = MODEL_ROWS if roles is not None else 50000 if large else 10000
    cell_limit = 5_000_000 if roles is not None else 1000000 if large else 100000
    if version.size > maximum * 1024**2 or version.suffix not in (".csv", ".tsv"):
        raise ValueError
    with (
        library_storage.verified_copy(version) as data,
        io.TextIOWrapper(data, encoding="utf-8-sig") as text,
    ):
        reader = csv.reader(text, delimiter="," if version.suffix == ".csv" else "\t", strict=True)
        header = [x.strip() for x in next(reader, [])]
        if (
            not 2 <= len(header) <= 100
            or len(set(header)) != len(header)
            or any(not x or len(x) > 120 for x in header)
        ):
            raise ValueError
        columns = resolve_roles(header, roles) if roles is not None else range(len(header))
        rows = []
        total = pairs = complete = 0
        for row in reader:
            if len(row) != len(header):
                raise ValueError
            total += 1
            if total > row_limit or total * len(header) > cell_limit:
                raise StorageLimit
            values = [row[j].strip() for j in columns]
            if not counts_only:
                rows.append(values)
            elif all(v.lower() not in MISSING for v in values[:2]):
                pairs += 1
                complete += int(all(v.lower() not in MISSING for v in values[2:]))
    if counts_only:
        return dict(total=total, pairs=pairs, complete=complete)
    return header, rows


def prepare(version, workflow, *, robust=False, large=False):
    header, rows = load_table(version, large=large)
    steps = workflow.plan.steps
    if (
        steps[0].operation != "summary"
        or steps[0].missing != "common"
        or workflow.checks
        or not workflow.sharedRows
    ):
        raise ValueError
    target = steps[0].x
    stages = []
    inputs = []
    for step in steps[1:]:
        if step.operation in ("summary", "counts"):
            continue
        grouped = step.operation == "groups"
        if not (
            grouped
            and step.x == target
            or step.operation == "scatter"
            and target in (step.x, step.y)
        ):
            raise ValueError
        other = step.y if step.x == target else step.x
        y, x = int(target[1:]) - 1, int(other[1:]) - 1
        pairs = [
            (row[y], row[x])
            for row in rows
            if row[y].lower() not in MISSING and row[x].lower() not in MISSING
        ]
        levels = (
            sorted({b for _, b in pairs}, key=lambda v: v.encode("utf-16-be")) if grouped else []
        )
        if grouped and set(levels) != {row[x] for row in rows if row[x].lower() not in MISSING}:
            raise ValueError("A whole group has missing outcomes.")
        if len(levels) > 8 or any(len(v) > 70 or not v.isprintable() for v in levels):
            raise ValueError
        matrix = [[number(a), levels.index(b) if grouped else number(b)] for a, b in pairs]
        payload = json.dumps(matrix, separators=(",", ":"), allow_nan=False)
        if len(payload) > (1800000 if large else 240000):
            raise PolicyError(
                "The numeric input exceeds the per-step size limit. No records were sampled."
            )
        plan = ExplorePlan(
            robust=robust,
            method="groups" if grouped else "curve",
            verify_r=True,
            table=version.sha256,
            columns=[y, x],
            transforms=["raw", "category" if grouped else "raw"],
            included=len(matrix),
            excluded=len(rows) - len(matrix),
        )
        spec = ExploreSettings(**plan.model_dump(), script=digest(plan.program()))
        spec.rows(payload)
        if any(s["selection"] == spec.model_dump() for s in stages):
            raise ValueError
        stages.append(
            dict(
                selection=spec.model_dump(),
                sha256=digest(payload),
                levels=levels,
                labels=[header[y], header[x]],
            )
        )
        inputs.append(payload)
    if not stages:
        raise ValueError
    return stages, inputs


def workspace(request, project, write=False):
    lab = authorize(request, write=write)
    if not lab or not projects(request).filter(pk=project).exists():
        raise Http404
    return lab


def history(project):
    return (
        LabComputation.objects.filter(source__file__project_id=project)
        .select_related("source__file", "author", "discovery_run")
        .defer("inputs", "transfer", "discovery_run__inputs", "discovery_run__transfer")
    )


def describe(run, user):
    return dict(
        id=run.pk,
        created=run.created,
        updated=run.updated,
        author=run.author.username,
        own=run.author_id == user.pk,
        origin=(run.discovery_run or run).origin if run.author_id == user.pk else None,
        name=run.source.file.name,
        version=run.source.number,
        state=run.state,
        note=run.note,
        plan={k: v for k, v in run.plan.items() if k != "checkpoint"},
        events=run.events,
        results=run.results,
    )


@dataclass(frozen=True)
class StoredModel:
    roles: tuple[str, ...]


def storage_source(project, pin):
    return get_object_or_404(
        LibraryVersion.objects.select_related("file"),
        pk=pin.id,
        number=pin.number,
        sha256=pin.sha256,
        file__name=pin.name,
        file__project_id=project,
        file__deleted=None,
        store__in=library_storage.stores(),
        suffix__in=(".csv", ".tsv"),
    )


def resolve_roles(header, roles):
    if not isinstance(roles, (tuple, list)) or not 3 <= len(roles) <= 6:
        raise ValueError
    names = [label.casefold() for label in header]
    keys = []
    for role in roles:
        if (
            not isinstance(role, str)
            or not re.fullmatch(r"[\w. ()%-]{1,60}", role)
            or names.count(role.casefold()) != 1
        ):
            raise ValueError
        keys.append(names.index(role.casefold()))
    if len(set(keys)) != len(keys):
        raise ValueError
    return keys


@require_http_methods(["POST"])
def coverage(request, project):
    """Decide whether a browser fit is small enough before any browser file transfer."""
    data = body(request)
    try:
        pin = FileInspection.model_validate(data.get("inspection"))
        with transaction.atomic():
            lab = workspace(request, project, True)
            if str(lab.pk) not in worker_pool.labs():
                raise Http404
            source = storage_source(project, pin)
        try:
            counts = load_table(source, large=True, roles=data.get("roles") or (), counts_only=True)
        except StorageLimit:
            if data.get("allowStream") is not True:
                raise
            counts = dict(stream=True)
        with transaction.atomic():
            workspace(request, project, True)
            storage_source(project, pin)
            record(lab, request.user, "compute.coverage", version=str(source.pk))
        return JsonResponse(counts, headers=PRIVATE)
    except (ValueError, TypeError, csv.Error):
        return error(
            "Check the exact outcome, exposure and adjustment headings. Use a CSV or TSV up to 200,000 rows, 100 columns, five million cells and 64 MiB.",
            409,
        )
    except library_storage.ERRORS:
        return error("The saved file could not be verified. No job started.", 409)


def proposal(request, project, lab, origin):
    turn = get_object_or_404(
        Turn,
        pk=origin,
        thread__in=visible_threads(request.user, lab).filter(project_id=project),
        project_origin=project,
        status="complete",
        plan__savedAnalysis=True,
    )
    if roles := (turn.attachment or {}).get("streamRoles"):
        files = [
            storage_source(project, FileInspection.model_validate(turn.attachment[k]))
            for k in ("inspection", "joinedSource")
            if turn.attachment.get(k)
        ]
        files.extend(
            storage_source(project, FileInspection.model_validate(v))
            for v in turn.attachment.get("additionalSources", [])
        )
        if not files:
            raise ValueError
        return files, stream_jobs.Stream(
            tuple(roles), turn.attachment.get("streamKind"), turn.attachment.get("streamLock")
        )
    if roles := (turn.attachment or {}).get("storageRoles"):
        pin = FileInspection.model_validate(turn.attachment.get("inspection"))
        return [storage_source(project, pin)], StoredModel(tuple(roles))
    analysis = AnalysisRecord.model_validate((turn.attachment or {}).get("run"))
    selection = analysis.settings
    digests = [analysis.input]
    if isinstance(selection, WorkflowComparison):
        if selection.plan.investigation not in ("verify", "auto") or selection.aliases:
            raise ValueError
        digests.append(selection.plan.external)
    elif isinstance(selection, AdjustedCohorts) and selection.plan.checks:
        digests.append(selection.plan.external)
    elif isinstance(selection, Regression):
        p = selection.plan
        if p.external or p.pool or p.investigation or not p.adjust:
            raise ValueError
    elif not isinstance(selection, Workflow | Survival):
        raise ValueError
    if not analysis.files or len(analysis.files) != len(digests):
        raise ValueError
    sources = [
        get_object_or_404(
            LibraryVersion.objects.select_related("file"),
            pk=pin.id,
            number=pin.number,
            file__project_id=project,
            file__deleted=None,
            sha256=sha,
            suffix="." + pin.format,
            store__in=library_storage.stores(),
        )
        for pin, sha in zip(analysis.files, digests, strict=True)
    ]
    if len({s.file_id for s in sources}) != len(sources) or len(set(digests)) != len(sources):
        raise ValueError
    return sources, selection


def adjusted_steps(sources, plan, *, frozen=None):
    stages, inputs = [], []
    coding = frozen["coding"] if frozen else None
    for i, version in enumerate(sources):
        storage = isinstance(plan, StoredModel)
        header, rows = (
            load_table(
                version,
                large=storage or getattr(plan, "single", False),
                roles=plan.roles if storage else None,
            )
            if not frozen
            else plan.table
        )
        if len(rows) > 10000 and not storage:
            raise ValueError
        source_columns = (
            resolve_roles(header, plan.roles)
            if storage
            else [int(key[1:]) - 1 for key in (plan.first if not i else plan.second)]
        )
        labels = [header[j] for j in source_columns]
        columns = list(range(len(labels))) if storage else source_columns
        levels = []
        for j in columns:
            values = list(dict.fromkeys(r[j] for r in rows if r[j].lower() not in MISSING))
            if len(values) < 2 or (
                storage
                and len(values) == 2
                and any(len(v) > 40 or not v.isprintable() for v in values)
            ):
                raise ValueError
            levels.append(values if len(values) == 2 else [])
        binary = bool(levels[0]) if storage else plan.binary
        if frozen:
            if labels != frozen["labels"] or any(
                set(a) != set(b) for a, b in zip(coding, levels, strict=True)
            ):
                raise ValueError
        elif not i:
            coding = levels
            if bool(coding[0]) != binary:
                raise ValueError
            if binary:
                labels_y = [v.lower() for v in coding[0]]
                if tuple(sorted(labels_y)) not in (
                    ("0", "1"),
                    ("no", "yes"),
                    ("false", "true"),
                    ("case", "control"),
                ):
                    raise ValueError
                event = 0 if labels_y[0] in ("1", "true", "yes", "case") else 1
                if getattr(plan, "event", event) != event:
                    raise ValueError
                if event == 0:
                    coding[0].reverse()
        elif labels != stages[0]["labels"] or any(
            set(a) != set(b) for a, b in zip(coding, levels, strict=True)
        ):
            raise ValueError
        transforms = ["category" if c else "raw" for c in coding]
        matrix = []
        for row in rows:
            if any(row[j].lower() in MISSING for j in columns[:2]):
                continue
            matrix.append(
                [
                    None if row[j].lower() in MISSING else c.index(row[j]) if c else number(row[j])
                    for j, c in zip(columns, coding, strict=True)
                ]
            )
        payload = json.dumps(matrix, separators=(",", ":"), allow_nan=False)
        if len(payload) > (storage_trials.MAX_BYTES if storage else 240000):
            raise ValueError
        seed = (2417, 9767)[i]
        if storage:
            reference = [storage_trials.primary(matrix, binary)]
        else:
            reference = plan.checks[i]
        if (
            not isinstance(reference, list)
            or not 1 <= len(reference) <= 7
            or any(
                not isinstance(row, list)
                or len(row) != 5
                or any(type(v) not in (float, int) or not -1e100 < v < 1e100 for v in row)
                or row[0] not in range(7)
                or (binary and row[3] <= 0)
                for row in reference
            )
        ):
            raise ValueError
        code = r_check.adjusted_program(binary, [int(r[0]) for r in reference], seed)
        spec = AdjustedSettings(
            method="adjusted",
            verify_r=True,
            seed=seed,
            reference=reference,
            table=version.sha256,
            columns=source_columns,
            transforms=transforms,
            included=len(matrix),
            excluded=len(rows) - len(matrix),
            script=digest(code),
        )
        spec.rows(payload)
        stages.append(
            dict(
                cohort="AB"[i],
                selection=spec.model_dump(),
                sha256=digest(payload),
                labels=labels,
                levels=[],
                coding=coding,
            )
        )
        inputs.append(payload)
    return stages, inputs


def assemble(
    sources, workflow, project, lab, adaptive=False, *, preference="auto", pinned=None, single=None
):
    source = sources[0]
    backend, environment = choose_backend(
        str(lab.pk),
        sources,
        survival=isinstance(workflow, Survival),
        stored_model=isinstance(workflow, StoredModel),
        preference=preference,
        pinned=pinned,
    )
    robust = adaptive and "robust" in environment
    if isinstance(workflow, Survival):
        if adaptive:
            raise ValueError
        stages, inputs = prepare_survival(
            source,
            workflow.plan,
            load_table(source, large=backend.name == "solvio"),
            number,
            MISSING,
            workflow.time,
        )
    elif isinstance(workflow, StoredModel):
        if backend.name not in ("local", "solvio") or single is not None:
            raise ValueError
        stages, inputs = adjusted_steps(sources, workflow)
    elif isinstance(workflow, Regression):
        if backend.name not in ("local", "solvio"):
            raise PolicyError("This investigation needs a local runner or Solvio worker.")
        p = workflow.plan
        if not isinstance(single, dict) or set(single) != {"checks", "alternatives"}:
            raise ValueError
        spec = SimpleNamespace(
            first=[p.outcome, p.exposure, *p.adjust],
            binary=p.event is not None,
            checks=[single["checks"]],
            event=p.event,
            single=True,
        )
        stages, inputs = adjusted_steps(sources, spec)
    elif isinstance(workflow, AdjustedCohorts):
        stages, inputs = adjusted_steps(sources, workflow.plan)
    elif isinstance(workflow, WorkflowComparison):
        stages, inputs = [], []
        for cohort, version, steps in zip(
            ("A", "B"), sources, (workflow.plan.first, workflow.plan.second), strict=True
        ):
            selected, data = prepare(
                version,
                Workflow(kind="workflow", plan=steps, sharedRows=True, rowCoverage=True),
                robust=robust,
            )
            if len(selected) != 1:
                raise ValueError
            stages.append(dict(selected[0], cohort=cohort))
            inputs.extend(data)
        if any(stages[0][key] != stages[1][key] for key in ("labels", "levels")):
            raise ValueError("Incompatible measurements or group levels.")
    else:
        stages, inputs = prepare(
            source, workflow, robust=robust, large=backend.name in ("local", "solvio")
        )
    backend.review(stages, inputs)
    plan = dict(
        project=str(project),
        lab=str(lab.pk),
        source=source.sha256,
        version=str(source.pk),
        environment=environment,
        execution=preference,
        source_bytes=sum(item.size for item in sources),
        steps=stages,
    )
    if isinstance(workflow, (AdjustedCohorts, Regression, StoredModel)):
        plan["adjusted"] = True
    if isinstance(workflow, StoredModel):
        plan["storage"] = STORAGE_RULE
        plan["single"] = dict(
            rule=STORAGE_TRIAL_RULE,
            models=MODEL_RULE,
            candidates=storage_trials.menu(stages[0]),
            skipped={},
        )
    if isinstance(workflow, Regression):
        register_models(plan, inputs, [single["alternatives"]])
    if len(sources) == 2:
        other = sources[1]
        plan["comparison"] = dict(
            version=str(other.pk), number=other.number, name=other.file.name, source=other.sha256
        )
    return plan, inputs


@require_http_methods(["GET", "POST"])
def collection(request, project):
    if request.method == "GET":
        with transaction.atomic():
            workspace(request, project)
            runs = history(project).order_by("-created")[:50]
            return JsonResponse(
                {"runs": [describe(r, request.user) for r in runs]}, headers=PRIVATE
            )
    data = body(request)
    if (
        set(data)
        - {
            "origin",
            "approval",
            "adaptive",
            "investigate",
            "experiment",
            "alternatives",
            "single",
            "execution",
        }
        or data.get("execution", "auto") not in ("auto", "local", "remote")
        or not isinstance(data.get("investigate", False), bool)
        or (data.get("investigate") and not data.get("adaptive"))
        or not isinstance(data.get("adaptive", False), bool)
        or not isinstance(data.get("origin"), str)
    ):
        return error("Select a saved workflow in your project.")

    try:
        workflow = None
        origin = UUID(data["origin"])
    except ValueError:
        raise Http404 from None
    try:
        with transaction.atomic():
            lab = workspace(request, project, True)
            if str(lab.pk) not in worker_pool.labs():
                return error("This lab has no shared analysis runner enabled.", 403)
            prior = history(project).filter(origin=origin, author=request.user).first()
            if prior:
                return JsonResponse({"run": describe(prior, request.user)}, headers=PRIVATE)
            sources, workflow = proposal(request, project, lab, origin)
        # Never hold project or database locks across a storage transfer.
        pinned = None
        if "approval" in data:
            try:
                if not isinstance(data["approval"], str):
                    raise signing.BadSignature
                pinned = signing.loads(data["approval"], salt=SALT, max_age=600)[-1]
                if pinned not in ("local", "solvio", "compufab", "stream"):
                    raise signing.BadSignature
            except signing.BadSignature:
                return error(
                    "Review this workflow again. The approval expired or the inputs changed.", 409
                )
        if isinstance(workflow, stream_jobs.Stream):
            if (
                pinned not in ((None, "stream", "solvio") if workflow.kind else (None, "stream"))
                or data.get("execution", "auto") != "auto"
                or data.get("adaptive")
                or set(data) - {"origin", "approval", "execution", "adaptive", "investigate"}
            ):
                raise PolicyError(
                    "Streaming runs on the project coordinator. No other destination was approved."
                )
            if any(s.size > MAX_SIZE for s in sources):
                raise PolicyError("This analysis reads files of up to 256 MiB.")
            source = sources[0]
            plan = dict(
                project=str(project),
                lab=str(lab.pk),
                source=source.sha256,
                version=str(source.pk),
                environment=stream_clinical.destination(lab, sources, pinned, kind=workflow.kind)
                if workflow.kind
                else {"backend": "stream"},
                steps=[],
                stream=stream_jobs.plan_for(sources, workflow),
            )
            if len(sources) >= 2:
                other = sources[1]
                plan["comparison"] = dict(
                    version=str(other.pk),
                    number=other.number,
                    name=other.file.name,
                    source=other.sha256,
                )
            if len(sources) == 3:
                c = sources[2]
                plan["confirmation"] = dict(
                    version=str(c.pk), number=c.number, name=c.file.name, source=c.sha256
                )
            return publish(
                request, project, origin, sources, workflow, plan, [[] for _ in sources], data
            )
        if isinstance(workflow, (Regression, StoredModel)):
            if data.get("adaptive") or set(data) - {
                "execution",
                "origin",
                "single",
                "approval",
                "adaptive",
                "investigate",
            }:
                raise ValueError
        elif "single" in data:
            raise ValueError
        plan, inputs = assemble(
            sources,
            workflow,
            project,
            lab,
            data.get("adaptive", False),
            preference=data.get("execution", "auto"),
            pinned=pinned,
            single=data.get("single"),
        )
        if "alternatives" in data:
            if (
                not isinstance(workflow, AdjustedCohorts)
                or workflow.plan.transport
                or "experiment" in data
            ):
                raise ValueError
            register_models(plan, inputs, data["alternatives"])
        if isinstance(workflow, WorkflowComparison) and not data.get("adaptive"):
            raise ValueError
        if data.get("adaptive") and not isinstance(workflow, AdjustedCohorts):
            plan["adaptive"] = POLICY
            if data.get("investigate") and "robust" in plan["environment"]:
                plan["planner"] = FOLLOWUP
        return publish(request, project, origin, sources, workflow, plan, inputs, data)
    except PolicyError as exc:
        return error(str(exc), 409)
    except (ValueError, TypeError, csv.Error, IndexError, ArithmeticError, StopIteration):
        if isinstance(workflow, stream_jobs.Stream):
            return error(
                "Check the UTF-8 CSV or TSV headers and numeric columns in both files.", 409
            )
        if isinstance(workflow, StoredModel):
            return error(
                "Cannot verify the stored model. Check coding, variation, complete observations and event counts. Each numeric step must fit 12 MB. No job started.",
                409,
            )
        if isinstance(workflow, Regression):
            return error(
                "Check the project table, numeric columns and event coding. Use up to 10,000 rows and 240,000 characters per numeric step. No job started.",
                409,
            )
        if isinstance(workflow, Survival):
            return error(
                "Use simple Kaplan–Meier curves with one row per participant, observed times, event and censor codes and up to four groups. Competing risks and model comparisons need separate analysis.",
                409,
            )
        if isinstance(workflow, AdjustedCohorts):
            return error(
                "Cannot verify these adjusted models. Check the current R image, both pinned files, binary labels and the 240,000 character limit per numeric input. No job started.",
                409,
            )
        return error(
            "Check the R-enabled image and saved workflow. Start with a numeric outcome, then compare groups or plot a second measurement on complete rows.",
            409,
        )
    except (httpx.HTTPError, *library_storage.ERRORS):
        return error(
            "The runner or original library version is unavailable. No job was started.", 503
        )


def full(lab):
    return (
        LabComputation.objects.filter(
            source__file__project__lab=lab, state__in=service.ACTIVE
        ).count()
        >= 4
    )


@transaction.atomic
def publish(request, project, origin, sources, workflow, plan, inputs, data):
    lab = workspace(request, project, True)
    prior = history(project).filter(origin=origin, author=request.user).first()
    if prior:
        return JsonResponse({"run": describe(prior, request.user)}, headers=PRIVATE)
    current, selection = proposal(request, project, lab, origin)
    source = sources[0]
    if (
        [(v.pk, v.file.name) for v in current] != [(v.pk, v.file.name) for v in sources]
        or selection != workflow
        or str(lab.pk) not in worker_pool.labs()
    ):
        raise Http404
    if plan.get("confirmation"):
        # Check under the lab lock again on approval, before any held-out read.
        c = sources[2]
        used = Q()
        for field in ("source", "comparison_source", "confirmation_source"):
            used |= Q(**{field + "__sha256": c.sha256}) | Q(**{field + "__file_id": c.file_id})
        if history(project).filter(used).exists():
            return error(
                "Use a fresh third file. This file or its contents already appear in project computation history.",
                409,
            )
    if "experiment" in data:
        choice = data["experiment"]
        if not isinstance(choice, dict) or not isinstance(choice.get("route"), str):
            return error("Select a model for the experiment.")
        if "iterate" in choice:
            if choice["iterate"] is not True:
                return error("Review the investigation scope.")
            plan.update(iteration=ITERATION, rounds=[])
            choice = {k: v for k, v in choice.items() if k != "iterate"}
        route = routes().get(choice["route"])
        if (
            "planner" not in plan
            or not route
            or set(choice) != {"route", "version", "reasoning"}
            or route.fingerprint != choice["version"]
            or not isinstance(choice["reasoning"], str)
            or not route.accepts(choice["reasoning"])
            or not permits(lab, route, choice["reasoning"])
        ):
            return error(
                "Check the selected lab model and R-enabled runner before planning experiments.",
                409,
            )
        plan["experiment"] = dict(
            choice, model=route.model, provider=route.provider, sha256=EXPERIMENT_SHA
        )
    ticket = [
        request.user.pk,
        str(origin),
        source.file.name,
        digest(json.dumps(plan, sort_keys=True)),
        plan["environment"].get("backend", "local"),
    ]
    if "approval" not in data:
        codes = [checked_selection(s).program() for s in plan["steps"]]
        return JsonResponse(
            dict(
                approval=signing.dumps(ticket, salt=SALT),
                plan=plan,
                codes=codes,
                name=source.file.name,
                version=source.number,
            ),
            headers=PRIVATE,
        )
    try:
        if (
            not isinstance(data["approval"], str)
            or signing.loads(data["approval"], salt=SALT, max_age=600) != ticket
        ):
            raise signing.BadSignature
    except signing.BadSignature:
        return error("Review this workflow again. The approval expired or the inputs changed.", 409)
    if history(project).count() >= 50 or full(lab):
        return error("The project history or lab queue is full. Check the project runs.", 429)
    run = LabComputation(
        origin=origin,
        source=source,
        comparison_source=sources[1] if len(sources) >= 2 else None,
        confirmation_source=sources[2] if plan.get("confirmation") else None,
        author=request.user,
        plan=plan,
        inputs=inputs,
    )
    if plan.get("stream"):
        stream_jobs.seal(run)
    if plan.get("storage"):
        seal_trials(run)
    service.change(run, "queued", "Approved and queued for the lab worker.")
    record(lab, request.user, "compute.approved", run=str(run.pk), project=str(project))
    return JsonResponse({"run": describe(run, request.user)}, status=202, headers=PRIVATE)


@require_http_methods(["POST", "DELETE"])
@transaction.atomic
def detail(request, project, pk):
    lab = workspace(request, project, True)
    run = get_object_or_404(history(project), pk=pk)
    if request.method == "DELETE":
        if run.discovery_run_id:
            return error("Remove the original investigation to delete both linked runs.", 409)
        if LabComputation.objects.filter(discovery_run=run, state__in=service.ACTIVE).exists():
            return error("Pause the linked validation before removing both runs.", 409)
        if lab.role != "owner" or run.state not in ("complete", "failed", "unknown", "cancelled"):
            return error("Only the lab owner can remove finished runs.", 403)
        run.delete()
        record(lab, request.user, "compute.removed", run=str(pk))
        return JsonResponse({"removed": True}, headers=PRIVATE)
    if run.author_id != request.user.pk and lab.role != "owner":
        raise Http404
    action = body(request).get("action")
    if (
        action == "cancel"
        and run.plan["environment"].get("backend") in ("solvio", "stream")
        and run.state in (*service.ACTIVE, "paused", "blocked")
        and not run.plan.get("cancel_requested")
    ):
        if run.plan.get("worker"):
            run.plan["cancel_requested"] = True
            run.save(update_fields=["plan"])
            service.change(
                run, "cancelling", "Cancellation requested. Waiting for worker confirmation."
            )
        else:
            service.change(run, "cancelled", "Remaining steps cancelled before dispatch.")
    elif action == "pause" and run.state in service.ACTIVE and run.state != "cancelling":
        service.change(run, "paused", "Paused. An accepted step may finish on the runner.")
    elif action == "resume" and run.state in ("paused", "blocked"):
        if str(lab.pk) not in worker_pool.labs() or not service.eligible(run, lab):
            return error("Restore access to the original project and runner before resuming.", 409)
        if full(lab):
            return error("The lab queue is full. Try again after a run finishes.", 429)
        service.change(run, "queued", "Resuming from the last verified step.")
    else:
        return error("The run changed. Refresh the history.", 409)
    record(lab, request.user, "compute." + action, run=str(pk))
    return JsonResponse({"run": describe(run, request.user)}, headers=PRIVATE)


@require_GET
@transaction.atomic
def intermediate(request, project, pk, index):
    lab = workspace(request, project)
    run = get_object_or_404(LabComputation, pk=pk, source__file__project_id=project)
    if index >= len(run.plan["steps"]):
        raise Http404
    if "single" in run.plan:
        try:
            verify_single(
                run, complete=not run.plan.get("decide") and len(run.inputs) == len(run.results)
            )
        except (ValueError, TypeError, KeyError, IndexError):
            return error("Cannot reconstruct the saved analysis steps.", 409)
    payload = run.inputs[index]
    if digest(payload) != run.plan["steps"][index]["sha256"]:
        return error("Intermediate input failed verification.", 409)
    record(lab, request.user, "compute.input", run=str(pk), step=index + 1)
    return HttpResponse(
        payload,
        content_type="application/json",
        headers={**PRIVATE, "Content-Disposition": f'attachment; filename="step-{index + 1}.json"'},
    )


@require_GET
@transaction.atomic
def programs(request, project, pk):
    lab = workspace(request, project)
    run = get_object_or_404(LabComputation, pk=pk, source__file__project_id=project)
    try:
        if "stream" in run.plan:
            if run.state != "complete":
                raise ValueError
            stream_jobs.verify(run)
            info = run.plan["stream"]
            record(lab, request.user, "compute.input", run=str(pk))
            return JsonResponse(
                dict(
                    support=stream_clinical.PROGRAM if info.get("endpoints") else None,
                    trajectory=endpoint_scan.TRAJECTORY_PROGRAM if info.get("study") else None,
                    study=endpoint_scan.STUDY_PROGRAM if info.get("calibrate") else None,
                    program=endpoint_scan.TRANSFER_PROGRAM
                    if info.get("calibrate")
                    else endpoint_scan.STUDY_PROGRAM
                    if info.get("study")
                    else endpoint_scan.TRAJECTORY_PROGRAM
                    if info.get("kind") in endpoint_scan.TRAJECTORIES
                    else endpoint_scan.PROGRAM
                    if info.get("endpoints")
                    else stream_clinical.PROGRAM
                    if info.get("kind")
                    else stream_jobs.PROGRAM,
                    moments=dict(
                        endpoints=info.get("endpoints"),
                        roles=info["roles"],
                        groups=stream_jobs.groups(run),
                        kind=info.get("kind"),
                        stages=info.get("verified", []),
                        scanner=info.get("scanner"),
                        report=info["report"],
                        sources=[run.plan["source"]]
                        + ([run.plan["comparison"]["source"]] if run.comparison_source_id else [])
                        + (
                            [run.plan["confirmation"]["source"]]
                            if run.confirmation_source_id
                            else []
                        ),
                        rule=info["rule"],
                    ),
                ),
                headers=PRIVATE,
            )
        sources = replay_sources(run)
        # A requested ZIP can use the already verified, bounded snapshot. Never
        # include observations when the researcher only wants to inspect code.
        if request.GET.get("inputs") == "1" and "single" in run.plan:
            sources["inputs"] = run.inputs
            for index in range(len(run.inputs)):
                record(lab, request.user, "compute.input", run=str(pk), step=index + 1)
        return JsonResponse(sources, headers=PRIVATE)
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        return error(
            "Cannot reproduce this run with the current programs and saved checkpoints.", 409
        )


def register_models(plan, inputs, alternatives):
    """Sign the finite set of checks, never browser-supplied code or column mappings."""
    primaries = plan["steps"]
    width = len(primaries[0]["labels"])
    if not isinstance(alternatives, list) or len(alternatives) != len(primaries):
        raise ValueError
    checks = [s["selection"]["reference"] for s in primaries]
    candidates = {}
    for k, (step, extra) in enumerate(zip(primaries, alternatives, strict=True)):
        if (
            not isinstance(extra, dict)
            or set(extra) != {"crude", "available", "omissions", "joint"}
            or not isinstance(extra["omissions"], list)
            or len(extra["omissions"]) != width - 2
        ):
            raise ValueError
        spec = step["selection"]
        binary = spec["transforms"][0] == "category"
        initial = checks[k][:1]

        def configure(ref, spec=spec, binary=binary):
            return dict(
                reference=ref,
                script=digest(
                    r_check.adjusted_program(binary, [int(r[0]) for r in ref], spec["seed"])
                ),
            )

        spec.update(configure(initial))
        checks_by_id = {int(r[0]): r for r in checks[k]}
        missing = spec["included"] > initial[0][1]
        interactions = [row for t, row in checks_by_id.items() if 2 <= t < 6]
        fits = {"crude": extra["crude"]}
        if missing:
            fits["available"] = extra["available"]
            if 6 in checks_by_id:
                fits["impute"] = initial + [checks_by_id[6]]
        if width > 3:
            for j, row in enumerate(extra["omissions"], 2):
                fits["omit" + str(j)] = row
        if interactions:
            fits["interaction"] = initial + interactions
        if 1 in checks_by_id:
            fits["curve"] = initial + [checks_by_id[1]]
        if interactions and 1 in checks_by_id and width < 6:
            fits["joint"] = extra["joint"]
        for key, ref in fits.items():
            if ref is None:
                continue
            terms = [0, *[r[0] for r in interactions]] if key == "joint" else [0]
            if key == "joint" or key in ("crude", "available") or key.startswith("omit"):
                if (
                    not isinstance(ref, list)
                    or len(ref) != len(terms)
                    or any(
                        not isinstance(r, list)
                        or len(r) != 5
                        or r[0] != t
                        or any(type(v) not in (float, int) for v in r)
                        or (binary and r[3] <= 0)
                        for r, t in zip(ref, terms, strict=True)
                    )
                ):
                    raise ValueError
            fit = configure(ref)
            child, payload = model_trials.projection(step, inputs[k], key, fit, 1)
            if len(payload) > 240000:
                continue
            checked_selection(child).rows(payload)
            candidates.setdefault(key, [None] * len(primaries))[k] = fit
    # Require the same estimable specification in both files for paired checks.
    # Missingness checks only run where records were actually lost.
    candidates = {
        key: pair for key, pair in candidates.items() if all(pair) or key in ("available", "impute")
    }
    if not candidates:
        raise ValueError
    if len(primaries) == 1:
        if "crude" not in candidates:
            raise ValueError
        fits = {k: pair[0] for k, pair in candidates.items() if pair[0]}
        plan["single"] = dict(
            rule=SINGLE_RULE,
            models=MODEL_RULE,
            primary=single_trials.fingerprint(primaries[0], fits),
            candidates=fits,
        )
    else:
        plan["sequence"] = dict(sha256=MODEL_RULE, candidates=candidates, checks=checks)


def independent_rows(parent, table, payload):
    """Refuse common participant IDs and copied complete projections even after reordering."""

    def identifiers(data):
        header, rows = data
        out = {}
        for i, label in enumerate(header):
            name = re.sub(r"[ _-]", "", label.lower())
            if re.fullmatch(
                r"id|identifier|(?:participant|subject|patient|person|donor|animal|sample)(?:id|identifier|number|code|key)?",
                name,
            ):
                out.setdefault(name, set()).update(
                    r[i].casefold() for r in rows if r[i].casefold() not in MISSING
                )
        return out

    target = identifiers(table)
    rows = [tuple(r) for r in json.loads(payload) if None not in r]
    if len(rows) < 20:
        raise ValueError
    for version, prior in zip(
        (parent.source, parent.comparison_source), parent.inputs[:2], strict=True
    ):
        existing = identifiers(load_table(version))
        if any(values & existing.get(key, set()) for key, values in target.items()):
            raise ValueError
        original = [tuple(r) for r in json.loads(prior) if None not in r]
        if sorted(rows) == sorted(original) or (
            len(set(rows)) == len(rows) and set(rows) <= set(original)
        ):
            raise ValueError


def validation_steps(parent, version, refs):
    protocol = parent.plan["predictions"]
    terms = model_forecast.terms(protocol)
    follow = model_forecast.followups(protocol)
    if not isinstance(refs, dict) or set(refs) != {"model", "crude", *follow}:
        raise ValueError

    def reference(name, ids):
        rows = refs[name]
        if (
            not isinstance(rows, list)
            or any(
                not isinstance(r, list)
                or len(r) != 5
                or any(type(v) not in (float, int) for v in r)
                for r in rows
            )
            or [r[0] for r in rows] != ids
        ):
            raise ValueError
        return rows

    model = reference("model", terms)
    if "crude" not in follow and refs["crude"] is not None:
        raise ValueError
    table = load_table(version)
    columns = ["c" + str(table[0].index(label) + 1) for label in protocol["labels"]]
    plan = SimpleNamespace(
        first=columns, second=[], binary=protocol["binary"], table=table, checks=[model]
    )
    steps, inputs = adjusted_steps([version], plan, frozen=protocol)
    base = steps[0]
    del base["cohort"]
    independent_rows(parent, table, inputs[0])
    for name in follow:
        ids = [0] if name == "crude" else terms
        fit = dict(
            reference=reference(name, ids),
            script=digest(r_check.adjusted_program(protocol["binary"], ids, 2417)),
        )
        child, data = model_trials.projection(dict(base, cohort="A"), inputs[0], name, fit, 1)
        del child["cohort"], child["parent"]
        checked_selection(child).rows(data)
        steps.append(child)
        inputs.append(data)
    return steps, inputs


@transaction.atomic
def register_validation(request, project, origin, version):
    lab = workspace(request, project, True)
    parent = get_object_or_404(
        history(project), origin=origin, author=request.user, state="complete"
    )
    proposal(request, project, lab, origin)
    if (
        str(lab.pk) not in worker_pool.labs()
        or not service.eligible(parent, lab)
        or not parent.plan.get("predictions", {}).get("hypotheses")
    ):
        raise ValueError
    verify_models(parent)
    protocol = model_forecast.protocol(parent.plan, parent.results)
    if protocol != parent.plan["predictions"]:
        raise ValueError
    target = get_object_or_404(
        LibraryVersion,
        pk=version,
        file__project_id=project,
        file__deleted=None,
        store__in=library_storage.stores(),
        suffix__in=[".csv", ".tsv"],
        size__lte=1024**2,
    )
    if parent.plan.get("heldout") and parent.plan["heldout"] != str(version):
        raise ValueError
    prior = history(project).filter(discovery_run=parent).first()
    if prior:
        return prior
    if (
        parent.plan.get("heldout")
        or history(project).count() >= 50
        or target.file_id in (parent.source.file_id, parent.comparison_source.file_id)
        or target.sha256 in protocol["sources"]
        or history(project).filter(source__sha256=target.sha256).exists()
        or history(project).filter(comparison_source__sha256=target.sha256).exists()
        or history(project).filter(confirmation_source__sha256=target.sha256).exists()
    ):
        raise ValueError
    # Pin once, before either the browser or the coordinator reads C for this task.
    parent.plan["heldout"] = str(version)
    parent.save(update_fields=["plan"])
    child = LabComputation.objects.create(
        source=target,
        discovery_run=parent,
        author=request.user,
        origin=uuid4(),
        state="registered",
        inputs=[],
        note="Predictions locked. Ask to test the same file to resume.",
        plan=dict(
            project=str(project),
            lab=str(lab.pk),
            source=target.sha256,
            version=str(version),
            adjusted=True,
            steps=[],
            environment=parent.plan["environment"],
            validation=dict(
                protocol=protocol, digest=model_forecast.fingerprint(protocol), rule=FORECAST_RULE
            ),
        ),
    )
    record(lab, request.user, "compute.registered", run=str(child.pk), project=str(project))
    return child


@require_http_methods(["POST"])
def validate_cohort(request, project):
    data = body(request)
    if (
        not isinstance(data, dict)
        or set(data) - {"origin", "version", "references", "approval"}
        or not all(isinstance(data.get(k), str) for k in ("origin", "version"))
    ):
        return error("Select an adjusted investigation and one fresh project file.")
    try:
        origin, version = UUID(data["origin"]), UUID(data["version"])
        if "references" not in data:
            if "approval" in data:
                raise ValueError
            run = register_validation(request, project, origin, version)
            return JsonResponse({"run": describe(run, request.user)}, headers=PRIVATE)
        with transaction.atomic():
            lab = workspace(request, project, True)
            run = get_object_or_404(
                history(project),
                discovery_run__origin=origin,
                source_id=version,
                author=request.user,
            )
            if run.state != "registered":
                return JsonResponse({"run": describe(run, request.user)}, headers=PRIVATE)
            if str(lab.pk) not in worker_pool.labs() or not service.eligible(run, lab):
                raise ValueError
        parent = run.discovery_run
        backend = reviewed_backend(str(lab.pk), run.plan["environment"])
        if (
            run.plan["validation"]["rule"] != FORECAST_RULE
            or backend.environment() != run.plan["environment"]
        ):
            raise ValueError
        steps, inputs = validation_steps(parent, run.source, data["references"])
        backend.review(steps, inputs)
        plan = dict(run.plan, steps=steps)
        ticket = [
            request.user.pk,
            str(run.pk),
            run.source.file.name,
            model_forecast.fingerprint(plan),
        ]
        if "approval" not in data:
            return JsonResponse(
                dict(
                    plan=plan,
                    name=run.source.file.name,
                    version=run.source.number,
                    codes=[checked_selection(s).program() for s in steps],
                    approval=signing.dumps(ticket, salt=SALT + ".validation"),
                ),
                headers=PRIVATE,
            )
        if (
            not isinstance(data["approval"], str)
            or signing.loads(data["approval"], salt=SALT + ".validation", max_age=600) != ticket
        ):
            raise ValueError
        with transaction.atomic():
            lab = workspace(request, project, True)
            current = get_object_or_404(
                history(project), pk=run.pk, author=request.user, source_id=version
            )
            if current.state != "registered":
                return JsonResponse({"run": describe(current, request.user)}, headers=PRIVATE)
            if (
                str(lab.pk) not in worker_pool.labs()
                or current.plan != run.plan
                or not service.eligible(current, lab)
                or current.source.file.name != ticket[2]
                or full(lab)
            ):
                raise ValueError
            current.plan, current.inputs = plan, inputs
            current.save(update_fields=["plan", "inputs"])
            service.change(current, "queued", "Approved and queued for independent verification.")
            record(lab, request.user, "compute.approved", run=str(run.pk), project=str(project))
            return JsonResponse(
                {"run": describe(current, request.user)}, status=202, headers=PRIVATE
            )
    except PolicyError as exc:
        return error(str(exc), 409)
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        csv.Error,
        signing.BadSignature,
        OverflowError,
    ):
        return error(
            "Check the registered cohort, common columns, independent observations, verified discovery run and available R runner. No new test started.",
            409,
        )
    except (httpx.HTTPError, *library_storage.ERRORS):
        return error("The original files or runner are unavailable. Retry the same cohort.", 503)


@require_http_methods(["POST"])
def save_dataset(request, project, pk, index):
    """Rebuild only complete analysis columns, with project and quota checks on publish."""
    from tempfile import TemporaryFile

    from . import research_files

    def current():
        lab = workspace(request, project, True)
        if str(lab.pk) not in worker_pool.labs():
            raise Http404
        run = get_object_or_404(
            history(project), pk=pk, state="complete", plan__stream__isnull=False
        )
        if index not in range(2 if run.comparison_source_id else 1):
            raise Http404
        return run

    try:
        with transaction.atomic():
            run = current()
            if index:
                _ = run.comparison_source
            _ = run.inputs
        with TemporaryFile() as out:
            fingerprint = stream_jobs.project_rows(run, index, out)
            size = out.seek(0, 2)
            if size > MAX_SIZE:
                return error("The complete rows exceed the project file size limit.", 413)
            out.seek(0)
            name = f"analysis-{str(pk)[:12]}-{index + 1}.csv"
            version = LibraryVersion(
                uploader=request.user.pk,
                size=size,
                sha256=fingerprint,
                suffix=".csv",
                store=library_storage.store_id(),
            )
            return research_files.publish_file(
                request, project, name, None, version, out, validate=current
            )
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        PolicyError,
        csv.Error,
        *library_storage.ERRORS,
    ):
        return error("The source or saved model could not be verified. No dataset saved.", 409)
