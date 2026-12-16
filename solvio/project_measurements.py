"""Review immutable, project-scoped measurements and approve individual Nextflow runs."""

import asyncio
import json
import uuid
from datetime import datetime, timedelta
from statistics import fmean
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .access import error, is_guest
from .audit import record
from .longitudinal import Score, VisitGrid
from .measurement_contract import ENDPOINT, Measurements, Offer, Result, Submission, method
from .models import ArtifactRevision, PipelineExecutionPolicy, Project, Turn
from .pipeline_contract import fingerprint
from .runner_events import LaunchDenied
from .visit_contract import Contract, Hex, digest

OPERATION = "nf-mean"
QUESTIONS = {
    "compareVisits": "Compare longitudinal visits and complete cases",
    "compareMeans": "Compare verified project measurements",
    "measure": "Review project measurement workflow",
    "runMean": "Approve and run this project measurement",
}
HEADERS = {"Cache-Control": "no-store"}


class Input(Measurements):
    column: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=40)

    def projection(self):
        return self


Pair = Annotated[list[Score], Field(min_length=2, max_length=2)]
Visit = Annotated[str, Field(min_length=1, max_length=120)]


class PairedInput(Contract):
    baseline: Visit
    followup: Visit
    unit: str = Field(min_length=1, max_length=40)
    confirmed: bool
    pairs: list[Pair | Literal["missingBaseline", "missingFollowup", "missingBoth"]] = Field(
        min_length=2, max_length=2000
    )

    @property
    def column(self):
        return f"{self.followup} − {self.baseline}"

    def projection(self):
        # One difference per participant keeps each pair intact during resampling.
        return Measurements(
            values=[p[1] - p[0] if isinstance(p, list) else None for p in self.pairs]
        )

    @model_validator(mode="after")
    def validate_pairs(self):
        for label in (self.baseline, self.followup):
            if label.strip() != label or not label.isprintable():
                raise ValueError("Check the visit names.")
        if not self.confirmed or self.baseline.casefold() == self.followup.casefold():
            raise ValueError("Confirm two distinct visits.")
        if any(0 < abs(v) < 1e-12 for p in self.pairs if isinstance(p, list) for v in p):
            raise ValueError("Check the score range.")
        self.projection()
        return self


class LongitudinalInput(VisitGrid):
    @property
    def column(self):
        return f"{self.schedule.endpoint} · Day {self.schedule.target} − day 0"

    def contrast(self):
        target = self.schedule.days.index(self.schedule.target)
        pairs = []
        for row in self.scores():
            a, b = row[0], row[target]
            if a is None:
                pairs.append("missingBoth" if b is None else "missingBaseline")
            else:
                pairs.append("missingFollowup" if b is None else [a, b])
        return PairedInput(
            baseline="Day 0",
            followup=f"Day {self.schedule.target}",
            pairs=pairs,
            unit=self.unit,
            confirmed=self.confirmed,
        )

    def projection(self):
        return self.contrast().projection()


MeasurementInput = Input | PairedInput | LongitudinalInput
INPUT = TypeAdapter(MeasurementInput)


def pairing(data, item):
    coverage = {}
    if isinstance(data, LongitudinalInput):
        coverage = {"longitudinal": data.coverage()}
        data = data.contrast()
    if not isinstance(data, PairedInput):
        return {}
    complete = [p for p in data.pairs if isinstance(p, list)]
    return {
        "paired": {
            **coverage,
            "baseline": data.baseline,
            "followup": data.followup,
            "digest": item.report_sha256,
            "baselineMean": fmean(p[0] for p in complete),
            "followupMean": fmean(p[1] for p in complete),
            "missingBaseline": data.pairs.count("missingBaseline"),
            "missingFollowup": data.pairs.count("missingFollowup"),
            "missingBoth": data.pairs.count("missingBoth"),
        }
    }


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["measurement"]
    title: str = Field(min_length=1, max_length=100)
    parent: uuid.UUID | None = None
    data: MeasurementInput


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["measure"]
    artifact: uuid.UUID


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["runMean"]
    after: uuid.UUID
    digest: Hex


def local(request):
    return (
        not settings.PRODUCTION
        and request.user.is_authenticated
        and not is_guest(request.user)
        and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
        and urlsplit("//" + request.get_host()).hostname in ("localhost", "127.0.0.1", "::1")
    )


def enabled(owner, lab):
    return (
        not settings.PRODUCTION
        and str(owner) == settings.MEASUREMENT_USER_ID
        and (str(lab.pk) if lab else "") == settings.MEASUREMENT_LAB_ID
    )


def read(item, *, for_run=True):
    if item.operation != OPERATION or item.report_sha256 != digest(item.report):
        raise ValueError
    raw = json.loads(item.report)
    data = INPUT.validate_python(raw["data"])
    projected = data.projection()
    if (
        (for_run and raw["method"] != method())
        or item.rows != len(projected.values)
        or digest(projected.data()) != item.sha256
    ):
        raise ValueError
    return data


def save(request, lab, project, payload):
    if not local(request):
        return error("Use a local development project.", 403)
    try:
        spec = Save.model_validate(payload)
        for text in (spec.title, spec.data.unit, spec.data.column):
            if text != text.strip() or not text.isprintable():
                raise ValueError
        key = series = uuid.uuid4()
        version = 1
        if spec.parent:
            parent = project.artifacts.get(pk=spec.parent, operation=OPERATION)
            prior = read(parent)
            if (
                project.artifacts.filter(series=parent.series, version__gt=parent.version).exists()
                or parent.title != spec.title
                or prior.unit != spec.data.unit
                or type(prior) is not type(spec.data)
                or (isinstance(prior, LongitudinalInput) and prior.schedule != spec.data.schedule)
                or (
                    isinstance(prior, PairedInput)
                    and (prior.baseline, prior.followup) != (spec.data.baseline, spec.data.followup)
                )
            ):
                return error(
                    "The workflow, visits, unit or latest version changed. Reopen it.", 409
                )
            series = parent.series
            version = parent.version + 1
        elif lab and lab.role != "owner":
            return error("Ask the lab owner to save the first workflow version.", 403)
        projected = spec.data.projection()
        raw = json.dumps({"method": method(), "data": spec.data.model_dump()}, allow_nan=False)
    except (ValueError, KeyError, TypeError, ArtifactRevision.DoesNotExist):
        return error(
            "Check the name, columns and units. Use 2–2,000 rows with at least two complete observations."
        )
    item = ArtifactRevision.objects.create(
        id=key,
        series=series,
        version=version,
        project=project,
        operation=OPERATION,
        title=spec.title,
        rows=len(projected.values),
        sha256=digest(projected.data()),
        report=raw,
        report_sha256=digest(raw),
    )
    record(
        lab,
        request.user,
        "Measurement workflow saved",
        project=str(project.pk),
        artifact=str(key),
        version=version,
    )
    return JsonResponse({"id": item.pk, "version": version}, status=201, headers=HEADERS)


def offer():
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
            return Offer.model_validate_json(response.content)
    except httpx.HTTPError:
        return "offline"
    except ValueError:
        return "changed"


def source(project_id, revision, lab, key):
    item = ArtifactRevision.objects.defer("table", "created").get(
        pk=key, project_id=project_id, operation=OPERATION
    )
    data = read(item)
    projected = data.projection()
    return projected, {
        **pairing(data, item),
        "project": str(project_id),
        "revision": revision,
        "labRevision": lab.revision if lab else None,
        "artifact": str(item.pk),
        "series": str(item.series),
        "version": item.version,
        "title": item.title,
        "column": data.column,
        "unit": data.unit,
        "input": item.sha256,
        "method": method(),
        "included": projected.included,
        "excluded": item.rows - projected.included,
    }


def verify(review, project_id, revision, lab, *, completed=False):
    spec = review["spec"]
    data, expected = source(project_id, revision, lab, spec["artifact"])
    if spec != expected or review["digest"] != fingerprint(
        {k: review[k] for k in ("spec", "runner", "policy", "expires")}
    ):
        raise LaunchDenied("changed")
    if not completed:
        policy = PipelineExecutionPolicy.current()
        if not policy or policy.project_paused:
            raise LaunchDenied("paused")
        if policy.updated.isoformat() != review["policy"]:
            raise LaunchDenied("policy")
        if datetime.fromisoformat(review["expires"]) <= timezone.now():
            raise LaunchDenied("expired")
    return data


def database_ready():
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute("""SELECT to_regprocedure('public.solvio_claim(integer)') IS NULL
                        OR to_regprocedure('public.solvio_measurement_revision()') IS NOT NULL""")
        return cursor.fetchone()[0]


def prepare(action, thread, project, lab, runner):
    if not database_ready():
        runner = "disabled"
    if isinstance(action, Preview):
        _, spec = source(project.pk, project.revision, lab, action.artifact)
        policy = PipelineExecutionPolicy.current()
        state = "ready"
        if not policy or policy.project_paused:
            state = "paused"
        elif isinstance(runner, str):
            state = runner
        elif runner.digest != spec["method"] or runner.attempt > runner.capacity:
            state = "changed"
        plan = {
            "spec": spec,
            "runner": runner.model_dump() if state == "ready" else None,
            "policy": policy.updated.isoformat() if policy else None,
            "expires": (timezone.now() + timedelta(minutes=30)).isoformat(),
        }
        return {**plan, "action": "measure", "digest": fingerprint(plan), "availability": state}
    latest = thread.turns.order_by("-created", "-id").first() if thread else None
    if (
        not latest
        or latest.pk != action.after
        or latest.project_origin != project.pk
        or latest.status != "complete"
    ):
        raise LaunchDenied("stale")
    prior = latest.plan["pipelineReview"]
    if prior["action"] != "measure" or prior["digest"] != action.digest or not prior["runner"]:
        raise LaunchDenied("stale")
    verify(prior, project.pk, project.revision, lab)
    if isinstance(runner, str):
        raise LaunchDenied(runner)
    if runner.model_dump() != prior["runner"]:
        raise LaunchDenied("changed")
    return {**prior, **action.model_dump(mode="json")}


def current(turn, thread, lab, completed=False):
    review = turn.plan["pipelineReview"]
    if (
        thread.project_id != turn.project_origin
        or not thread.project_id
        or turn.mode != "chat"
        or not turn.plan.get("savedAnalysis")
        or settings.PRODUCTION
    ):
        return False
    if review["action"] in ("measure", "compareMeans", "compareVisits"):
        return True
    if not enabled(thread.owner_id, lab):
        return False
    try:
        if hasattr(turn, "_lease"):
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regprocedure('public.solvio_measurement_revision()')")
                if not cursor.fetchone()[0]:
                    return False
                cursor.execute("SELECT public.solvio_measurement_revision()")
                revision = cursor.fetchone()[0]
        else:
            allowed = Project.objects.filter(pk=thread.project_id, lab=lab)
            if not lab:
                allowed = allowed.filter(owner_id=thread.owner_id)
            revision = allowed.values_list("revision", flat=True).get()
        if revision is None:
            return False
        original = thread.turns.get(
            pk=review["after"], status="complete", project_origin=thread.project_id
        )
        prior = original.plan["pipelineReview"]
        if (
            prior["action"] != "measure"
            or {**prior, "action": "runMean", "after": str(original.pk)} != review
        ):
            return False
        turn._measurements = verify(review, thread.project_id, revision, lab, completed=completed)
        return True
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        Project.DoesNotExist,
        ArtifactRevision.DoesNotExist,
        Turn.DoesNotExist,
    ):
        return False


async def dispatch(review, data, update):
    runner = Offer.model_validate(review["runner"])
    ticket = Submission(
        values=data.values,
        input=review["spec"]["input"],
        digest=runner.digest,
        profile=runner.verify(method()),
    )
    if not await update(stage="Starting the reviewed Nextflow workflow"):
        raise ValueError
    if datetime.fromisoformat(review["expires"]) <= timezone.now():
        raise LaunchDenied("expired")
    stages = iter(
        (
            ("workflow", "Running Nextflow · Estimate and histogram"),
            ("reference", "Checking the estimate and figure against a separate run"),
        )
    )
    result = None
    async with (
        asyncio.timeout(205),
        httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(uds=str(ENDPOINT)), timeout=145, trust_env=False
        ) as client,
        client.stream("POST", "http://runner/", json=ticket.model_dump()) as response,
    ):
        response.raise_for_status()
        async for line in response.aiter_lines():
            if result or len(line) > 190000:
                raise ValueError
            if stage := next(stages, None):
                if json.loads(line) != {"stage": stage[0]} or not await update(stage=stage[1]):
                    raise ValueError
            else:
                result = Result.model_validate_json(line).checked(ticket, runner)
    if not result:
        raise ValueError
    return result.model_dump(mode="json")
