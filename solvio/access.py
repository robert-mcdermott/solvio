import hashlib
import json
import uuid
from functools import wraps
from math import isclose
from typing import Annotated, Literal

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.db import connection, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from pydantic import BaseModel, Field, model_validator

from .analysis_records import AnalysisRecord
from .chat_figures import Figure
from .db_scope import bind_workspace
from .library_contract import Fit, PipelineResult
from .library_contract import Plan as StoragePlan
from .models import Bookmark, Conversation, Lab, Membership, Project
from .replication import Contrast, Prediction, Replication, labels, predictions


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def valid_text(value):
    if isinstance(value, str):
        value.encode()
        return "\0" not in value
    if isinstance(value, list):
        return all(map(valid_text, value))
    if isinstance(value, dict):
        return all(map(valid_text, value)) and all(map(valid_text, value.values()))
    return True


def body(request):
    try:
        data = json.loads(request.body)
        # PostgreSQL JSON fields reject null characters and unpaired surrogates.
        if not valid_text(data):
            return {}
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeError, RecursionError, RequestDataTooBig):
        return {}


def limited(request, name, limit):
    key = f"attempts:{name}:{request.META.get('REMOTE_ADDR')}"
    try:
        return cache.incr(key) > limit
    except ValueError:
        cache.add(key, 1, 60)
        return False


def is_guest(user):
    return user.is_authenticated and user.username.startswith("guest-")


@transaction.atomic
def discard_guest(user_id):
    bind_workspace(user_id)
    User.objects.filter(pk=user_id, username__startswith="guest-").delete()


def allowed(user):
    return user.is_authenticated and (settings.GUESTS or not is_guest(user))


def ensure_user(request, allow_new):
    if allow_new and not request.user.is_authenticated and settings.GUESTS:
        login(request, User.objects.create_user(username=f"guest-{uuid.uuid4().hex}"))
    return allowed(request.user)


def labs_for(user):
    if not user.is_authenticated or is_guest(user) or not user.is_active:
        return Lab.objects.none()
    return (
        Lab.objects.filter(Q(owner=user) | Q(members__user=user)).distinct().order_by("name", "id")
    )


def role_for(lab, user_id):
    if lab.owner_id == user_id:
        return "owner"
    return (
        lab.members.filter(user_id=user_id, role__in=["editor", "reader"])
        .values_list("role", flat=True)
        .first()
    )


def scope(request, *, lock=False):
    # Per-request scope keeps two open lab tabs independent. Invalid scope never
    # falls back to personal access. Lock before evaluating writes and revocations.
    raw = request.headers.get("X-Solvio-Lab")
    if raw is None:
        return None
    if not lock and hasattr(request, "workspace_lab"):
        return request.workspace_lab
    try:
        key = uuid.UUID(raw)
    except ValueError as exc:
        raise Http404 from exc
    if not allowed(request.user) or is_guest(request.user):
        raise Http404
    query = Lab.objects.select_for_update() if lock else Lab.objects
    lab = query.filter(pk=key).first()
    if not lab or not (role := role_for(lab, request.user.pk)):
        raise Http404
    lab.role = role
    request.workspace_lab = lab
    return lab


def workspace_transaction(view):
    """Bind PostgreSQL context only for the synchronous database portion of a request."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if connection.vendor != "postgresql":
            return view(request, *args, **kwargs)
        with transaction.atomic():
            lab = scope(request)
            bind_workspace(request.user.pk, lab.pk if lab else None)
            return view(request, *args, **kwargs)

    return wrapped


def writable(request, *, owner_only=False):
    lab = scope(request, lock=True)
    if lab and lab.role not in ({"owner"} if owner_only else {"owner", "editor"}):
        raise PermissionDenied
    return lab


def bookmarks(request):
    return Bookmark.objects.filter(owner=request.user, lab=scope(request))


def denied_projects(lab, user_id):
    membership = Membership.objects.filter(lab=lab, user_id=user_id)
    return lab.restrictions.exclude(members__in=membership).values("project_id")


def visible_threads(user, lab):
    threads = Conversation.objects.filter(owner=user, lab=lab)
    if lab and lab.owner_id != user.pk:
        denied = denied_projects(lab, user.pk)
        # A moved chat may still contain notes or excerpts from its original project.
        threads = threads.exclude(project_id__in=denied).exclude(turns__project_origin__in=denied)
    return threads


def owned(request):
    if not allowed(request.user):
        return Conversation.objects.none()
    return visible_threads(request.user, scope(request))


def projects(request):
    if not allowed(request.user):
        return Project.objects.none()
    return projects_for(request.user, scope(request))


def projects_for(user, lab):
    """Filter projects after the caller has checked membership in this workspace."""
    if lab:
        shared = Project.objects.filter(lab=lab)
        if lab.owner_id != user.pk:
            shared = shared.exclude(pk__in=denied_projects(lab, user.pk))
        return shared
    return Project.objects.filter(owner=user, lab=None)


class ChartRow(BaseModel):
    model_config = {"extra": "forbid"}
    label: str = Field(min_length=1, max_length=140)
    value: float = Field(ge=-1e100, le=1e100, strict=True, allow_inf_nan=False)


class ChartSummary(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=1, max_length=120)
    axis: str = Field(min_length=1, max_length=180)
    bounds: (
        list[list[Annotated[float, Field(ge=-1e100, le=1e100, strict=True, allow_inf_nan=False)]]]
        | None
    ) = Field(default=None, min_length=2, max_length=6, exclude_if=lambda v: v is None)
    training: (
        list[Annotated[float, Field(ge=-1e100, le=1e100, strict=True, allow_inf_nan=False)]] | None
    ) = Field(default=None, min_length=2, max_length=7, exclude_if=lambda v: v is None)
    rows: list[ChartRow] = Field(min_length=1, max_length=8)
    synthetic: bool = Field(strict=True)


class FileInspection(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    id: str = Field(pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")
    name: str = Field(min_length=1, max_length=120)
    number: int = Field(ge=1, le=50)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


MAPPING_DECISIONS = ("Keep separate", "Review", "Convert", "Recode", "Aligned", "Unmatched")


class FieldMapping(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    a: str = Field(max_length=120)
    b: str = Field(max_length=120)
    unitA: str = Field(max_length=32)
    unitB: str = Field(max_length=32)
    basis: str = Field(max_length=1300)
    decision: str
    action: str = Field(min_length=1, max_length=4000)
    checks: str = Field(max_length=180)


class DictionaryReview(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    version: Literal[1]
    sources: list[FileInspection] = Field(min_length=2, max_length=4)
    rows: list[FieldMapping] = Field(min_length=1, max_length=200)
    coverage: str = Field(min_length=1, max_length=250)

    @model_validator(mode="after")
    def check_review(self):
        if (
            len(self.sources) not in (2, 4)
            or len({s.id for s in self.sources}) != len(self.sources)
            or any(not s.name.lower().endswith((".csv", ".tsv")) for s in self.sources)
        ):
            raise ValueError("Provide two dictionaries and optionally two cohort tables.")
        for row in self.rows:
            if (
                row.decision not in MAPPING_DECISIONS
                or not (row.a or row.b)
                or (row.decision == "Unmatched" and row.a and row.b)
                or (row.decision not in ("Review", "Unmatched") and not (row.a and row.b))
                or bool(row.checks) != bool(row.a and row.b and len(self.sources) == 4)
            ):
                raise ValueError("Check dictionary mappings and source coverage.")
        return self


MappedName = Annotated[str, Field(min_length=1, max_length=40)]
MappingDigest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
MetricValue = Annotated[float, Field(ge=0, le=1e100, allow_inf_nan=False)]
MappingNumber = Annotated[float, Field(ge=-1e100, le=1e100, allow_inf_nan=False)]


class MappingScore(BaseModel):
    wins: int = Field(ge=0, le=500)
    model_config = {"extra": "forbid", "strict": True}
    score: MetricValue
    supported: bool
    retained: list[MappedName] = Field(max_length=7)
    gains: list[MappingNumber] = Field(min_length=2, max_length=7)


class MappingRun(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    version: Literal[1]
    reviewId: str = Field(pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")
    reviewHash: MappingDigest
    sources: list[FileInspection] = Field(min_length=4, max_length=4)
    outcome: MappedName
    factors: list[MappedName] = Field(min_length=2, max_length=7)
    copies: list[MappingDigest] = Field(min_length=2, max_length=2)
    metric: Literal["Brier score", "RMSE"]
    complete: list[int] = Field(min_length=2, max_length=2)
    totals: list[int] = Field(min_length=2, max_length=2)
    after: MappingScore
    baseline: MetricValue
    before: MappingScore | None = None
    paired: list[MappingNumber] | None = Field(default=None, min_length=3, max_length=3)

    @model_validator(mode="after")
    def consistent(self):
        if (
            len(set([self.outcome, *self.factors])) != 1 + len(self.factors)
            or len(set(self.copies)) != 2
            or len({s.id for s in self.sources}) != 4
            or any(
                not 30 <= n <= total <= 5000
                for n, total in zip(self.complete, self.totals, strict=True)
            )
            or bool(self.before) != bool(self.paired)
        ):
            raise ValueError("Check the mapping inputs and comparison counts.")
        for score in (self.before, self.after):
            if not score:
                continue
            retained = set(score.retained)
            if (
                len(score.gains) != len(self.factors)
                or len(retained) != len(score.retained)
                or not retained <= set(self.factors)
                or (self.metric == "Brier score" and max(score.score, self.baseline) > 1)
                or score.supported != (score.score < self.baseline and score.wins >= 488)
                or (retained and not score.supported)
                or any(score.gains[self.factors.index(name)] <= 0 for name in retained)
            ):
                raise ValueError("Check validation scores and predictor decisions.")
        if self.before and self.paired:
            power = 2 if self.metric == "RMSE" else 1
            delta = self.before.score**power - self.after.score**power
            if self.paired[1] > self.paired[2] or not isclose(
                delta,
                self.paired[0],
                abs_tol=1e-10 * max(1, self.before.score**power, self.after.score**power),
            ):
                raise ValueError("Check the paired change in squared error.")
        return self

    def matches_review(self, review):
        if not review or review.get("sources") != [s.model_dump() for s in self.sources]:
            return False
        canonical = json.dumps(review, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        if hashlib.sha256(canonical.encode()).hexdigest() != self.reviewHash:
            return False
        for field in [self.outcome, *self.factors]:
            matches = [row for row in review["rows"] if row["a"] == field]
            if len(matches) != 1 or matches[0]["decision"] not in ("Aligned", "Convert", "Recode"):
                return False
            if field == self.outcome and self.before and matches[0]["decision"] != "Aligned":
                return False
        return True


TurnId = Annotated[str, Field(pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")]


class TestScore(BaseModel):
    exploration: Replication | None = None
    model_config = {"extra": "forbid", "strict": True}
    lockId: TurnId
    copyHash: MappingDigest
    complete: int = Field(ge=30)
    total: int = Field(le=5000)
    before: MetricValue
    after: MetricValue
    baseline: MetricValue
    wins: int = Field(ge=0, le=500)
    change: list[MappingNumber] = Field(min_length=3, max_length=3)
    retained: list[MappedName] = Field(max_length=7)


class ExplanationResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    planId: TurnId
    copyHash: MappingDigest
    total: int = Field(ge=30, le=5000)
    complete: int = Field(ge=30, le=5000)
    checks: list[Contrast] = Field(min_length=1, max_length=4)


class ExplanationPlan(BaseModel):
    model_config = {"extra": "forbid", "strict": True}
    version: Literal[1]
    parentId: TurnId
    fresh: FileInspection
    tests: list[Prediction] = Field(min_length=1, max_length=4)
    result: ExplanationResult | None = None


class MappingTest(BaseModel):
    followup: ExplanationPlan | None = None
    model_config = {"extra": "forbid", "strict": True}
    version: Literal[1]
    runId: TurnId
    sources: list[FileInspection] = Field(min_length=5, max_length=5)
    copies: list[MappingDigest] = Field(min_length=2, max_length=2)
    reviewHash: MappingDigest
    outcome: MappedName
    factors: list[MappedName] = Field(min_length=2, max_length=7)
    metric: Literal["RMSE", "Brier score"]
    minimum: float = Field(gt=0, le=1e50, allow_inf_nan=False)
    evaluation: TestScore | None = None

    @model_validator(mode="after")
    def consistent(self):
        limit = 1 if self.metric == "Brier score" else 1e50
        pin = self.sources[-1]
        if (
            self.minimum > limit
            or len({p.id for p in self.sources}) != 5
            or pin.sha256 in self.copies
            or any(pin.sha256 == p.sha256 for p in self.sources[:-1])
            or len({self.outcome, *self.factors}) != 1 + len(self.factors)
        ):
            raise ValueError("Use a new test version and an absolute threshold in score units.")
        if f := self.followup:
            if (
                not self.evaluation
                or not self.evaluation.exploration
                or f.tests != predictions(self.evaluation.exploration)
                or any(s.id == f.fresh.id or s.sha256 == f.fresh.sha256 for s in self.sources)
                or f.fresh.sha256 in (*self.copies, self.evaluation.copyHash)
                or not f.fresh.name.lower().endswith((".csv", ".tsv"))
            ):
                raise ValueError("Use the original predictions and a fresh cohort.")
            if (result := f.result) and (
                result.complete > result.total
                or result.copyHash in (*self.copies, self.evaluation.copyHash)
                or len(result.checks) != len(f.tests)
                or any(
                    not check.valid(h, self.metric == "Brier score")
                    for check, h in zip(result.checks, f.tests, strict=True)
                )
            ):
                raise ValueError("Account for every registered explanation.")
        if e := self.evaluation:
            gain, lo, hi = e.change
            if (r := e.exploration) and (
                (min(gain, lo) >= self.minimum and e.after < e.baseline and e.wins >= 488)
                or not r.test.matches(e.total, e.complete, e.before, e.after)
                or not r.consistent(self.metric == "Brier score", self.factors)
            ):
                raise ValueError("Exploratory checks do not match the locked comparison.")
            if (
                e.complete > e.total
                or e.copyHash in self.copies
                or max(e.before, e.after, e.baseline, abs(lo), abs(hi)) > limit
                or lo > hi
                or not isclose(gain, e.before - e.after, abs_tol=1e-12)
                or not set(e.retained) <= set(self.factors)
                or len(set(e.retained)) != len(e.retained)
                or (e.retained and (e.wins < 488 or e.baseline <= e.after))
            ):
                raise ValueError("Inconsistent held-out comparison.")
        return self

    def matches_chart(self, chart):
        if not chart or chart.synthetic or chart.training:
            return False
        if f := self.followup:
            title = (
                "Explanation tests for " if f.result else "Registered explanations for "
            ) + self.outcome
            axis = "Direction relative to prediction" if f.result else "Predicted direction"
            rows = [
                (labels[h.kind], f.result.checks[i].direction(h.sign) if f.result else h.sign)
                for i, h in enumerate(f.tests)
            ]
        elif e := self.evaluation:
            title = "Locked test of " + self.outcome
            axis = self.metric
            rows = [
                ("Training mean", e.baseline),
                ("Uncorrected", e.before),
                ("Harmonized", e.after),
            ]
        else:
            title = "Locked harmonization of " + self.outcome
            axis = self.metric + " reduction"
            rows = [("Minimum improvement", self.minimum)]
        return (
            chart.title == title
            and chart.axis == axis
            and rows == [(r.label, r.value) for r in chart.rows]
        )

    def matches_run(self, run):
        plan = self.model_dump(exclude={"runId", "minimum", "evaluation", "followup"})
        plan["sources"].pop()
        if not run or not run.get("before") or any(run.get(k) != v for k, v in plan.items()):
            return False
        if self.evaluation and (r := self.evaluation.exploration):
            return r.earlier.matches(
                run["totals"][1], run["complete"][1], run["before"]["score"], run["after"]["score"]
            )
        return True

    def matches_lock(self, lock):
        return lock == self.model_dump(exclude={"evaluation", "followup"})


class Attachment(BaseModel):
    mappingTest: MappingTest | None = None
    mappingRun: MappingRun | None = None
    dictionaryReview: DictionaryReview | None = None
    objectivePlanner: Literal[True] | None = None
    inspection: FileInspection | None = None
    streamLock: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    streamKind: (
        Literal[
            "binary",
            "survival",
            "longitudinal",
            "cox",
            "mixed",
            "outcomes",
            "trajectory",
            "trajectoryAuto",
        ]
        | None
    ) = None
    streamRoles: list[Annotated[str, Field(strict=True, min_length=1, max_length=60)]] | None = (
        Field(default=None, min_length=1, max_length=6)
    )
    storageRoles: list[Annotated[str, Field(strict=True, min_length=1, max_length=60)]] | None = (
        Field(default=None, min_length=3, max_length=6)
    )
    joinedSource: FileInspection | None = None
    additionalSources: list[FileInspection] = Field(default_factory=list, max_length=2)
    storedFit: Fit | None = None
    storedPipeline: PipelineResult | None = None
    storedPlan: StoragePlan | None = None
    librarySource: FileInspection | None = None
    model_config = {"extra": "forbid"}
    run: AnalysisRecord | None = None
    figure: Figure | None = None
    chart: ChartSummary | None = None
    name: str = Field(min_length=1, max_length=160, pattern=r"(?i)^.+\.(txt|md|csv|tsv|pdf)$")
    text: str = Field(min_length=1, max_length=40000)

    def matches_investigation(self, prior):
        """Only link a refit to the original input versions, design and estimate."""
        if not prior or not prior.get("storedPlan"):
            return False
        old = StoragePlan.model_validate(prior["storedPlan"])
        plan = self.storedPlan
        comparison = self.storedFit.investigation.comparison
        earlier = Fit.model_validate(prior["storedFit"])
        design = {"predictors", "categorical", "subgroup", "previous"}
        term = earlier.terms[0]
        return (
            self.model_dump(include={"inspection", "joinedSource"})
            == {k: prior.get(k) for k in ("inspection", "joinedSource")}
            and [p.model_dump() for p in self.additionalSources]
            == prior.get("additionalSources", [])
            and (not old.site or old.site == plan.site)
            and plan.model_dump(exclude=design | {"site"})
            == old.model_dump(exclude=design | {"site"})
            and plan.previous.model_dump() == old.model_dump(include=design - {"previous"})
            and comparison.used == earlier.used
            and earlier.used + earlier.missing == self.storedFit.used + self.storedFit.missing
            and all(
                isclose(
                    getattr(term, k), getattr(comparison.estimate, k), rel_tol=1e-8, abs_tol=1e-12
                )
                for k in ("value", "low", "high")
            )
        )

    @model_validator(mode="after")
    def validate_aggregate_figure(self):
        if self.run and self.run.uncovered:
            # A limitation recorded on the run must also reach reports and models.
            quoted = ", ".join(f"“{part}”" for part in self.run.uncovered)
            if not self.text.startswith(f"Not covered by this result · {quoted}\n"):
                raise ValueError("State what this result does not cover.")
        if self.streamLock and not (self.streamRoles and self.additionalSources):
            raise ValueError("A registered correction requires the third file.")
        if self.streamKind and not self.streamRoles:
            raise ValueError("Missing clinical columns.")
        if self.streamRoles and (
            (self.streamKind not in ("outcomes", "trajectoryAuto") and len(self.streamRoles) < 2)
            or not self.inspection
            or self.model_fields_set
            - {
                "name",
                "text",
                "chart",
                "streamRoles",
                "streamKind",
                "streamLock",
                "inspection",
                "joinedSource",
                "additionalSources",
            }
        ):
            raise ValueError("Check the pinned file versions for this investigation.")
        if self.storageRoles and (
            not self.inspection
            or self.model_fields_set - {"name", "text", "inspection", "storageRoles", "chart"}
        ):
            raise ValueError("A stored model requires one file inspection.")
        if test := self.mappingTest:
            if self.model_fields_set - {
                "name",
                "text",
                "chart",
                "mappingTest",
            } or not test.matches_chart(self.chart):
                raise ValueError("The test plan and aggregate chart must agree.")
        if mapped := self.mappingRun:
            if (
                self.run
                or self.figure
                or self.inspection
                or self.librarySource
                or self.dictionaryReview
                or not self.chart
                or self.chart.synthetic
                or self.chart.title != "Harmonized validation of " + mapped.outcome
                or self.chart.axis != "Error increase when omitted · % of external baseline MSE"
                or [(r.label, r.value) for r in self.chart.rows]
                != list(zip(mapped.factors, mapped.after.gains, strict=True))
            ):
                raise ValueError("Harmonized validation and figure disagree.")
        if review := self.dictionaryReview:
            if (
                self.run
                or self.figure
                or self.inspection
                or self.librarySource
                or not self.chart
                or self.chart.synthetic
                or self.chart.title != "Cohort harmonization"
                or self.chart.axis != "Proposed field mappings"
                or [(r.label, r.value) for r in self.chart.rows]
                != [
                    (decision, sum(row.decision == decision for row in review.rows))
                    for decision in MAPPING_DECISIONS
                ]
            ):
                raise ValueError("Dictionary summary and mappings must agree.")
        if self.storedPipeline:
            pipeline = self.storedPipeline
            if (
                not self.inspection
                or self.inspection.sha256 != pipeline.source
                or self.storedPlan
                or self.storedFit
                or not self.chart
                or self.chart.axis != "Leave-one-out RMSE"
                or [(r.label, r.value) for r in self.chart.rows]
                != [
                    (("Linear" if fit.degree == 1 else "Quadratic"), fit.rmse)
                    for fit in pipeline.fits
                ]
            ):
                raise ValueError("Pipeline and chart disagree")
        if self.objectivePlanner and not self.storedPlan:
            raise ValueError("Question planning requires a stored investigation.")
        if self.additionalSources and (
            not (
                self.storedPlan
                or (
                    self.streamRoles
                    and self.streamKind in ("trajectory", "trajectoryAuto")
                    and len(self.additionalSources) == 1
                )
            )
            or len(
                {p.id for p in (self.inspection, self.joinedSource, *self.additionalSources) if p}
            )
            != 2 + len(self.additionalSources)
        ):
            raise ValueError("Distinct input versions required.")
        if self.storedPlan:
            plan = self.storedPlan
            if (
                plan.method != "investigation"
                or not self.storedFit
                or not self.inspection
                or plan.sha256 != self.inspection.sha256
                or [i.sha256 for i in plan.additional] != [p.sha256 for p in self.additionalSources]
                or bool(plan.other) != bool(self.joinedSource)
                or plan.other
                and plan.other.sha256 != self.joinedSource.sha256
            ):
                raise ValueError("Stored settings disagree with the input versions.")
            self.storedFit.verify(plan)
        elif (
            self.storedFit
            and self.storedFit.investigation
            and self.storedFit.investigation.comparison
        ):
            raise ValueError("Missing model comparison settings.")
        if self.joinedSource and (
            not (self.storedFit or self.streamRoles)
            or not self.inspection
            or self.joinedSource.id == self.inspection.id
        ):
            raise ValueError("Two distinct sources required.")
        if self.storedFit and (
            not self.inspection
            or not self.chart
            or [(t.label, t.value) for t in self.storedFit.terms]
            != [(r.label, r.value) for r in self.chart.rows]
        ):
            raise ValueError("Analysis and figure disagree.")
        if self.librarySource and (
            not self.chart or not self.figure or self.inspection or self.run
        ):
            raise ValueError("A library program result requires a separate figure.")
        if self.inspection and (not self.chart or self.figure or self.run):
            raise ValueError("An inspection requires a separate file summary.")
        f = self.figure
        if (
            self.chart
            and self.chart.training
            and not (
                self.run and self.run.settings.kind == "factors" and self.run.settings.plan.external
            )
        ):
            raise ValueError("Training contributions require an external predictor comparison.")
        if self.run and self.run.settings.kind == "factors":
            external = bool(self.run.settings.plan.external)
            prefix = "External predictors of " if external else "Factors predicting "
            axis = (
                "Error increase when omitted · % of each baseline MSE"
                if external
                else "Extra prediction error when omitted · % of baseline error"
            )
            correction = self.run.settings.plan.transport
            if correction:
                prefix = "Correction test · "
                if (
                    not self.chart
                    or self.chart.axis
                    not in ("RMSE · lower is better", "Brier score · lower is better")
                    or [r.label for r in self.chart.rows]
                    != ["Original model", "Proposed change", "Training mean"]
                ):
                    raise ValueError("Expected an original, challenger and baseline.")
                axis = self.chart.axis
                limit = 1 if axis.startswith("Brier") else 1e100
                if any(
                    not 0 <= x <= limit
                    for x in [*(self.chart.training or []), *(r.value for r in self.chart.rows)]
                ):
                    raise ValueError("Invalid test scores.")
            if (
                f
                or not self.chart
                or not self.chart.title.startswith(prefix)
                or self.chart.axis != axis
                or (
                    external
                    and (
                        self.chart.synthetic
                        or len(self.chart.training or []) != len(self.chart.rows)
                    )
                )
                or (
                    not correction
                    and len(self.chart.rows) != len(self.run.settings.plan.predictors)
                )
                or len({r.label for r in self.chart.rows}) != len(self.chart.rows)
                or (
                    self.run.files
                    and len(self.run.files) != (3 if correction else 2 if external else 1)
                )
            ):
                raise ValueError("Expected a held-out comparison for each predictor.")
        if self.run and self.run.settings.kind == "adjustedCohorts":
            binary = self.run.settings.plan.binary
            order = [
                f"{side} · {fit}"
                for fit in ("Adjusted", "Crude · complete", "Crude · available")
                for side in ("A", "B")
            ]
            labels = [r.label for r in self.chart.rows] if self.chart else []
            if (
                f
                or not self.chart
                or self.chart.training
                or self.chart.title != "Adjusted cohort comparison"
                or self.chart.axis != ("Odds ratio" if binary else "Linear slope")
                or labels[:2] != order[:2]
                or labels != [key for key in order if key in labels]
                or not self.chart.bounds
                or len(labels) != len(self.chart.bounds)
                or any(
                    len(pair) != 2
                    or not pair[0] <= row.value <= pair[1]
                    or (binary and pair[0] <= 0)
                    for row, pair in zip(self.chart.rows, self.chart.bounds, strict=True)
                )
            ):
                raise ValueError("Expected paired adjusted estimates with confidence limits.")
            if checks := self.run.settings.plan.checks:
                for i, fits in enumerate(checks):
                    if fits[0][2:] != [self.chart.rows[i].value, *self.chart.bounds[i]]:
                        raise ValueError("The primary estimates do not match the chart.")
        elif self.chart and self.chart.bounds:
            raise ValueError("Unexpected cohort intervals.")
        if self.run and self.run.settings.kind == "workflowComparison":
            labels = [
                f"Step {i + 1} · {side}"
                for i in range(len(self.run.settings.plan.first.steps))
                for side in ("A", "B")
            ]
            if (
                f
                or not self.chart
                or self.chart.title != "Workflow comparison"
                or self.chart.axis != "Observed rows per step (%)"
                or [r.label for r in self.chart.rows] != labels
                or any(not 0 <= r.value <= 100 for r in self.chart.rows)
            ):
                raise ValueError("Expected paired percentages for each workflow step.")
        if self.run and self.run.settings.kind == "survivalValidation":
            if (
                f
                or not self.chart
                or self.chart.synthetic
                or self.chart.title != "External survival validation"
                or self.chart.axis != "Harrell C · 0.5 is chance · higher is better"
                or len(self.chart.rows) not in (2, 4, 6)
                or any(
                    left.label.removesuffix(" · training")
                    != right.label.removesuffix(" · validation")
                    for left, right in zip(self.chart.rows[::2], self.chart.rows[1::2], strict=True)
                )
                or any(
                    not 0 <= r.value <= 1
                    or not r.label.endswith(" · validation" if i % 2 else " · training")
                    for i, r in enumerate(self.chart.rows)
                )
            ):
                raise ValueError("Expected paired training and validation concordance scores.")
        mixed_plan = (
            self.run.settings.plan if self.run and self.run.settings.kind == "mixed" else None
        )
        if (f and f.kind == "trajectory") or (mixed_plan and mixed_plan.compare):
            if (
                not f
                or f.kind != "trajectory"
                or not mixed_plan
                or not mixed_plan.compare
                or bool(f.check) != bool(mixed_plan.investigate)
                or bool(f.external) != bool(mixed_plan.external)
                or bool(f.transfer) != bool(mixed_plan.site)
                or bool(f.pooled)
                != bool(
                    mixed_plan.pool
                    and f.check
                    and any(b.gaps + b.terminal for b in f.check.missing.blocks)
                )
                or (f.check and f.check.missing.shared != bool(mixed_plan.sharedSchedule))
                or not self.chart
                or len(f.groups) != (1 if mixed_plan.group == -1 else 2)
                or any(
                    unit and unit.strip() and not title.endswith(f" ({unit.strip()})")
                    for unit, title in [
                        (mixed_plan.timeUnit, f.time),
                        (mixed_plan.outcomeUnit, f.outcome),
                    ]
                )
                or len(self.chart.rows) != 1
                or self.chart.rows[0].label != f.label
                or not isclose(self.chart.rows[0].value, f.effect, abs_tol=1e-10)
                or self.chart.axis != f.outcome + " · change over common time range"
                or self.chart.title != "Longitudinal model comparison"
            ):
                raise ValueError(
                    "Trajectory comparison differs from the saved summary or settings."
                )
        elif (f and f.kind == "mixed") or mixed_plan:
            if (
                not f
                or f.kind != "mixed"
                or not self.run
                or self.run.settings.kind != "mixed"
                or not self.chart
            ):
                raise ValueError("Mixed model requires estimates, summary and settings.")
            spec = self.run.settings.plan
            title, value, _ = f.contrast()
            if (
                len(f.arms) != (1 if spec.group == -1 else 2)
                or any(
                    unit and unit.strip() and not title.endswith(f" ({unit.strip()})")
                    for unit, title in [(spec.timeUnit, f.time), (spec.outcomeUnit, f.outcome)]
                )
                or not isclose(f.delta, spec.delta if spec.delta is not None else f.noise**0.5)
                or len(self.chart.rows) != 1
                or self.chart.rows[0].label != title
                or not isclose(self.chart.rows[0].value, value, abs_tol=1e-10)
                or self.chart.axis != f.outcome + " · change over follow-up"
                or self.chart.title != "Longitudinal mixed-effects model"
            ):
                raise ValueError("Mixed results differ from the saved summary.")
        if f and f.kind == "survival" and f.hazards and not self.run:
            raise ValueError("Model summaries require saved settings.")
        if f and f.kind == "survival" and self.run:
            s = self.run.settings
            if (
                s.kind != "survival"
                or (s.plan.competing.name if s.plan.competing else None) != f.competing
            ):
                raise ValueError("Survival settings differ from chart.")
            for h in f.hazards or []:
                spec = s.plan.risks if f.competing else s.plan.comparison
                if (
                    not spec
                    or len(h.terms) != len(f.curves) - 1 + len(spec.covariates)
                    or (h.model == "cox" and not spec.cox)
                    or (h.model == "gray" and not spec.fineGray)
                    or (h.model in {"target", "other"} and not spec.causeSpecific)
                ):
                    raise ValueError("Hazard model differs from saved settings.")
            if f.adjusted and not (s.plan.risks and s.plan.risks.fineGray):
                raise ValueError("Standardized curves require Fine–Gray settings.")
            if r := s.plan.risks:
                if f.adjusted and (
                    bool(f.adjusted.checks) != bool(r.uncertainty)
                    or (
                        f.adjusted.checks and len(f.adjusted.checks.predictors) != len(r.covariates)
                    )
                ):
                    raise ValueError("Curve checks differ from the model settings.")
                names = [c.name for c in f.curves]
                if len(names) + len(r.covariates) > 7 or (
                    r.reference not in names if len(names) > 1 else bool(r.reference)
                ):
                    raise ValueError("Check the reference and coefficient count.")
            if f.competing and (
                s.time != f.initial
                or f.endpoint != s.plan.endpoint
                or f.unit != s.plan.unit
                or f.origin != s.plan.origin
            ):
                raise ValueError("Competing event settings differ from chart.")
        if f and f.kind == "survival" and f.competing:
            expected = [(c.name, 100 * point[2]) for c in f.curves if (point := c.point(f.initial))]
            if (
                not self.chart
                or len(self.chart.rows) != len(expected)
                or any(
                    row.label != label or not isclose(row.value, value, abs_tol=1e-9)
                    for row, (label, value) in zip(self.chart.rows, expected, strict=True)
                )
            ):
                raise ValueError("Cumulative incidence differs from the saved summary.")
        if f and f.kind == "exploration" and f.investigation:
            if (
                not self.run
                or self.run.settings.kind != "exploratory"
                or self.run.settings.plan.method not in ("auto", f.method)
                or not self.chart
                or len(self.chart.rows) != min(8, len(f.series))
                or any(
                    row.value != f.series[i][1 if f.method == "groups" else 2]
                    or row.label != (f.levels[i] if f.method == "groups" else f"Bin {i + 1}")
                    for i, row in enumerate(self.chart.rows)
                )
            ):
                raise ValueError("Exploratory settings differ from the chart.")
        elif self.run and self.run.settings.kind == "exploratory" and f:
            raise ValueError("Expected an investigation figure.")
        if f and f.kind == "regression":
            if (
                not self.chart
                or ((f.pool or f.external) and not self.run)
                or len(self.chart.rows) != len(f.intervals)
                or any(
                    row.label != term.label or row.value != term.estimate
                    for row, term in zip(self.chart.rows, f.intervals, strict=True)
                )
                or (
                    self.run
                    and (
                        self.run.settings.kind != "regression"
                        or f.n < len(self.run.settings.plan.adjust) + 5
                        or self.run.settings.plan.event != (f.odds.eventIndex if f.odds else None)
                        or bool(self.run.settings.plan.pool) != bool(f.pool)
                        or bool(self.run.settings.plan.external) != bool(f.external)
                        or self.run.settings.plan.site != (f.sites.column if f.sites else None)
                        or bool(self.run.settings.plan.transport) != bool(f.transport)
                        or bool(self.run.settings.plan.selectFill)
                        != bool(
                            f.transport
                            and f.transport.strategies
                            and f.transport.strategies.selection
                        )
                        or bool(self.run.settings.plan.predictive)
                        != bool(
                            f.transport and f.transport.strategies and f.transport.strategies.ridge
                        )
                        or bool(self.run.settings.plan.strategies)
                        != bool(f.transport and f.transport.strategies)
                        or (
                            f.external
                            and len(f.external.shifts) != len(self.run.settings.plan.adjust) + 1
                        )
                        or bool(self.run.settings.plan.investigation) != bool(f.comparison)
                        or bool(f.comparison and f.comparison.refinement)
                        != bool(self.run.settings.plan.refine)
                        or (f.comparison.pattern_mode() if f.comparison else None)
                        != self.run.settings.plan.patterns
                        or (
                            len(f.comparison.candidates) != len(self.run.settings.plan.adjust)
                            if f.comparison
                            else len(f.intervals)
                            != len(self.run.settings.plan.adjust)
                            + (
                                1
                                if f.odds or f.pool
                                else 3 + int(f.intervals[-1].label == "Omit highest Cook’s D")
                            )
                        )
                    )
                )
            ):
                raise ValueError("Regression estimates differ from the saved summary.")
        if self.run and self.run.settings.kind == "regression" and f and f.kind != "regression":
            raise ValueError("Expected a regression figure.")
        if f and f.kind == "coverage":
            chart = self.chart
            if (
                self.run
                or not chart
                or chart.title != "Workflow coverage"
                or chart.axis != "Observed rows (%)"
                or chart.synthetic != any(s.synthetic for s in f.series)
                or len(chart.rows) != len(f.series[0].steps) * 2
            ):
                raise ValueError("Invalid coverage summary.")
            for i, row in enumerate(chart.rows):
                s = f.series[i % 2]
                percent = 100 * s.steps[i // 2].observed / s.total
                if row.label != f.select(i)[0] or abs(row.value - percent) > 1e-10:
                    raise ValueError("Coverage counts and summary disagree.")
        if f and f.kind == "grouped" and f.welch:
            if (
                not self.run
                or self.run.settings.kind != "table"
                or self.run.settings.method != "welch"
                or not self.chart
                or tuple(r.value for r in self.chart.rows) != f.welch.means
            ):
                raise ValueError("Welch check differs from the chart or method.")
        if f and f.kind == "bootstrap":
            chart = self.chart
            if (
                self.run
                or not chart
                or chart.title != f.statistic
                or chart.axis != f.unit
                or len(chart.rows) != 1
                or chart.rows[0].label != "Estimate"
                or chart.rows[0].value != f.estimate
            ):
                raise ValueError("Bootstrap figure and summary disagree.")
        return self
