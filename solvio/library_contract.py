"""Versioned file summary exchange. No filesystem paths or storage authority."""

import hashlib
import math
import re
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .analysis_packages import BUNDLE
from .anndata_contract import Version
from .visit_contract import Contract, Hex, Value

MAX_SIZE = 256 << 20
Name = Annotated[str, Field(pattern=r"^[\w .()+%:/-]{1,100}$")]
Count = Annotated[int, Field(ge=0, le=64_000_000)]
Family = Literal["logistic", "cox", "repeated"]
Method = Literal["groups", "correlation", "regression", "investigation", "pipeline"]
Format = Literal["xlsx", "hdf5", "parquet", "csv", "tsv", "csv.gz", "tsv.gz"]

Unit = Literal["visit", "baseline", "updated"]

ERRORS = {
    "pipeline_r": "This storage pipeline needs the R-enabled analysis image. No result saved.",
    "pipeline_rows": "Use at least 30 complete independent rows with five or more distinct values for each continuous measurement.",
    "pipeline_limit": "Use up to 500,000 rows for the R and Python pipeline. No rows were sampled.",
    "verification": "The independent numerical check failed. No interpretation was saved. Check measurement scales and model stability.",
    "updated": "Use a numeric exposure measured at zero and during follow-up, fixed adjustments, and matching elapsed time units. Only changes before the event or censoring can contribute.",
    "mapping": "Check mapped columns and units. Use distinct fields, numeric values and compatible units on every observed row.",
    "window": "Use two repeated tables with a shared day offset, one with the named exposure and one with the outcome. Check the lookback window and matching participants.",
    "duplicate_visit": "Duplicate observations share a participant and visit time after normalization. Resolve replicate draws or conflicting rows before linking. No row was chosen.",
    "duplicate_person": "A table without a visit clock has repeated participant IDs. Resolve duplicates or supply the visit time for repeated measurements.",
    "no_recent_lab": "No lab record matched on or before a visit within the requested window. Check the time origin, units and participant overlap before changing the window.",
    "panel": "Check participant IDs and the shared visit column. Use one record per participant and visit, with an explicit zero time for baseline.",
    "site_id": "Use a nonempty site code for every matched row. Check missing codes and whitespace.",
    "site_count": "Use 2 to 20 sites with complete observations in at least two sites.",
    "site_participant": "A participant ID occurs at multiple sites. Check site assignments and use globally unique participant IDs.",
    "event_code": "Use 1 for an event and 0 otherwise. Yes/no and true/false are also supported. Check the event definition.",
    "time": "Use positive follow-up durations and a separate event indicator.",
    "few_events": "Too few events or non-events to fit this model reliably. Check event coding and the adjustment set.",
    "few_clusters": "Use nonempty participant IDs, at least 12 complete participants and at least five with repeated observations.",
    "unstable_model": "The model is unstable. Check for separation, sparse outcomes or redundant predictors. No estimate was saved.",
    "investigation_limit": "Limit the investigation to 100,000 matched rows.",
    "investigation_rows": "Use at least 12 complete records and at least three distinct values for continuous outcomes.",
    "formula": "The selected worksheet has formulas or errors. Upload a values-only export.",
    "workbook": "Use a plain XLSX workbook with visible sheets and no macros, links or embedded objects.",
    "sheet": "Name a visible worksheet. Inspect the workbook to list available sheets.",
    "groups": "Choose a group column with exactly two observed groups.",
    "key": "Use a shared key with unique, nonempty identifiers in both files.",
    "ambiguous": "Each requested measurement must belong to exactly one input. Select fields from both.",
    "align": "No matching identifiers or incompatible vector lengths. Check alignment.",
    "few": "Too few complete rows. Use at least four, two per group and at least two more than the number of predictors.",
    "variation": "The model has insufficient variation or nearly dependent predictors.",
    "perfect": "The fit is effectively perfect. Check for duplicated or derived columns before inferring uncertainty.",
    "limit": "Reader limits exceeded. Choose one numeric field or use a smaller dataset.",
    "label": "Use unique column or dataset names up to 100 characters with simple punctuation.",
    "link": "External, virtual and symbolic HDF5 links are unsupported.",
    "empty": "No datasets or observed values found.",
    "field": "Choose an exact column or absolute dataset path. Ask to inspect the file to see available names.",
    "numeric": "Choose a numeric column, vector or matrix with finite values in the supported range.",
    "invalid": "The reader could not validate the complete file. Check the format and encoding.",
}


class Input(Contract):
    format: Format
    sha256: Hex
    size: int = Field(gt=0, le=MAX_SIZE)
    sheet: Name | None = None

    @model_validator(mode="after")
    def valid_sheet(self):
        if self.format == "xlsx":
            if self.size > 32 << 20:
                raise ValueError("Workbook too large")
        elif self.sheet:
            raise ValueError("Sheet on non-workbook")
        return self


class PriorModel(Contract):
    predictors: list[Name] = Field(min_length=1, max_length=5)
    categorical: list[Name] = Field(max_length=5)
    subgroup: Name | None = None


class LabWindow(Contract):
    exposure: Name
    days: int = Field(ge=1, le=365)


class FieldBinding(Contract):
    """A bounded rename and optional unit pair. Never accept expressions or scale factors."""

    source: int = Field(ge=0, le=3)
    column: Name
    field: Name
    unit: str = Field(default="", pattern=r"^[a-zA-Zµμ%/0-9 ._-]{0,24}$")
    target: str = Field(default="", pattern=r"^[a-zA-Zµμ%/0-9 ._-]{0,24}$")
    unitColumn: Name | None = None

    @model_validator(mode="after")
    def compatible(self):
        if (
            bool(self.unit or self.unitColumn) != bool(self.target)
            or self.unitColumn
            and (self.unit or self.unitColumn in (self.column, self.field))
            or re.fullmatch(r"(?:person|subject|patient|participant)[ ._-]?id", self.field, re.I)
            and self.target
        ):
            raise ValueError("Invalid unit source")
        return self


class Plan(Input):
    bindings: list[FieldBinding] = Field(default_factory=list, max_length=20)
    window: LabWindow | None = None
    unit: Unit | None = None
    visit: Name | None = None
    additional: list[Input] = Field(default_factory=list, max_length=2)
    site: Name | None = None
    previous: PriorModel | None = None
    discover: bool = False
    field: Name | None
    method: Method | None = None
    categorical: list[Name] = Field(default_factory=list, max_length=5)
    family: Family | None = None
    event: Name | None = None
    participant: Name | None = None
    subgroup: Name | None = None
    predictors: list[Name] = Field(default_factory=list, max_length=5)
    key: Name | None = None
    other: Input | None = None

    @property
    def inputs(self):
        return [self, self.other, *self.additional] if self.other else [self]

    @property
    def total(self):
        return sum(i.size for i in self.inputs)

    @model_validator(mode="after")
    def compatible(self):
        if self.bindings and (
            not self.other
            or not (self.discover or self.unit)
            or any(f.format not in ("csv", "tsv") for f in self.inputs)
            or any(b.source >= len(self.inputs) for b in self.bindings)
            or len({(b.source, b.column) for b in self.bindings}) != len(self.bindings)
            or len({(b.source, b.field) for b in self.bindings}) != len(self.bindings)
        ):
            raise ValueError("Invalid linked table mappings")
        if self.unit == "updated" and (
            self.family != "cox"
            or self.previous
            or self.site
            or self.subgroup
            or self.visit in self.predictors
            or not self.predictors
            or self.predictors[0] in self.categorical
            or not re.fullmatch(
                r"(?:visit[ ._-]?)?(?:days?|weeks?|months?|years?)", self.visit or "", re.I
            )
            or not re.search(
                r"[ ._-]" + re.sub(r"^visit[ ._-]?", "", self.visit.lower()).rstrip("s") + r"s?$",
                self.field or "",
                re.I,
            )
        ):
            raise ValueError
        if self.window and (
            not self.other
            or not self.discover
            and (
                self.unit != "visit"
                or self.predictors[:1] != [self.window.exposure]
                or self.visit == self.window.exposure
                or not re.fullmatch(r"(?:visit[ ._-]?)?days?", self.visit or "", re.I)
            )
        ):
            raise ValueError
        if self.additional and (
            not self.other
            or not (self.unit or self.discover)
            or any(i.format == "hdf5" or i.sheet for i in self.additional)
        ):
            raise ValueError
        if (
            bool(self.visit) != bool(self.unit)
            or self.unit
            and (
                self.method != "investigation"
                or not self.key
                or not self.other
                or self.visit in (self.key, self.field, self.event)
                or any(i.sheet for i in self.inputs)
                or (self.unit == "visit" and self.participant != self.key)
                or (self.unit == "baseline" and (self.participant or self.visit in self.predictors))
            )
        ):
            raise ValueError
        if (
            bool(self.event) != (self.family == "cox")
            or bool(self.participant) != (self.family == "repeated")
            or self.family
            and self.method != "investigation"
        ):
            raise ValueError
        if self.previous:
            prior = self.previous
            shared = set(prior.predictors) & set(self.predictors)
            if (
                self.method != "investigation"
                or self.predictors[:1] != prior.predictors[:1]
                or len(set(prior.predictors)) != len(prior.predictors)
                or set(prior.predictors).intersection(
                    {self.field, self.event, self.participant, self.key, self.site}
                )
                or len(set(prior.categorical)) != len(prior.categorical)
                or not set(prior.categorical).issubset(prior.predictors)
                or shared.intersection(prior.categorical) != shared.intersection(self.categorical)
                or prior.subgroup
                and (
                    prior.subgroup != prior.predictors[-1]
                    or prior.subgroup not in prior.categorical
                )
            ):
                raise ValueError
        if self.method == "investigation":
            if (
                not self.predictors
                or self.format == "hdf5"
                or not set(self.categorical).issubset(self.predictors)
                or len(self.categorical) != len(set(self.categorical))
                or self.subgroup
                and (
                    len(self.predictors) < 2
                    or self.subgroup != self.predictors[-1]
                    or self.subgroup not in self.categorical
                )
            ):
                raise ValueError
        elif self.categorical or self.subgroup or self.site:
            raise ValueError
        if self.discover:
            if (
                self.field
                or self.sheet
                or self.method
                or self.predictors
                or self.total > MAX_SIZE
                or self.format == "hdf5"
                or (self.key and not self.other)
                or self.other
                and (self.other.format == "hdf5" or self.other.sheet)
            ):
                raise ValueError
            return self
        if self.method == "pipeline" and (self.other or self.format == "xlsx"):
            raise ValueError
        if self.method:
            if (
                not self.field
                or not self.predictors
                or self.method not in ("regression", "investigation")
                and len(self.predictors) != 1
            ):
                raise ValueError
            names = [self.field, *self.predictors]
            if self.event or self.participant:
                names.append(self.event or self.participant)
            if self.site:
                names.append(self.site)
            if (self.key in names and self.unit != "visit") or len(set(names)) != len(names):
                raise ValueError
        elif self.predictors or self.other:
            raise ValueError
        if bool(self.other) != bool(self.key) or self.total > MAX_SIZE:
            raise ValueError
        if self.other and "hdf5" in (self.format, self.other.format):
            raise ValueError
        return self


def script_hash():
    return hashlib.sha256(
        (BUNDLE / "library.py").read_bytes()
        + b"\0"
        + (BUNDLE / "stored.py").read_bytes()
        + b"\0"
        + (BUNDLE / "investigate.py").read_bytes()
        + b"\0"
        + (BUNDLE / "outcomes.py").read_bytes()
        + b"\0"
        + (BUNDLE / "longitudinal.py").read_bytes()
        + b"\0"
        + (BUNDLE / "curves.py").read_bytes()
        + b"\0"
        + (BUNDLE / "explanations.py").read_bytes()
        + b"\0"
        + (BUNDLE / "storage_pipeline.py").read_bytes()
        + b"\0"
        + (BUNDLE / "trajectory_check.R").read_bytes()
    ).hexdigest()


class Environment(Contract):
    script: Hex
    lock: Hex
    h5py: Version
    numpy: Version
    pyarrow: Version

    def verify(self):
        if (
            script_hash() != self.script
            or hashlib.sha256((BUNDLE / "uv.lock").read_bytes()).hexdigest() != self.lock
        ):
            raise ValueError("Image and source differ.")


class Column(Contract):
    name: Name
    shape: list[Annotated[int, Field(ge=0, le=2**53 - 1)]] = Field(max_length=32)
    kind: Literal["numeric", "other", "column", "sheet"]


class Statistics(Contract):
    observed: int = Field(gt=0, le=64_000_000)
    missing: Count
    zeros: Count
    mean: Value
    sd: Annotated[float, Field(ge=0, le=2e100, allow_inf_nan=False)] | None
    edges: list[Value] = Field(min_length=2, max_length=9)
    bins: list[Count] = Field(min_length=1, max_length=8)


class Term(Contract):
    label: str = Field(min_length=1, max_length=100)
    value: Value
    low: Value
    high: Value

    @model_validator(mode="after")
    def bounds(self):
        if not self.low <= self.value <= self.high:
            raise ValueError
        return self


class Group(Contract):
    label: Name
    count: int = Field(ge=2, le=1000000)
    mean: Value


class Coding(Contract):
    field: Name
    reference: Name
    comparison: Name


class Scenario(Contract):
    kind: Literal["low_covariates", "high_covariates", "low_outcome", "high_outcome", "influence"]
    rows: int = Field(ge=11, le=100000)
    slope: Value | None


class Interaction(Contract):
    counts: list[Annotated[int, Field(ge=5)]] = Field(min_length=2, max_length=2)
    first: Term
    second: Term
    difference: Term


class BinaryDiagnostics(Contract):
    family: Literal["logistic"]
    events: Count
    brier: float = Field(ge=0, le=1)


class SurvivalDiagnostics(Contract):
    family: Literal["cox"]
    events: Count
    field: Name
    ph: Annotated[float, Field(ge=0, le=1)] | None


class RepeatedDiagnostics(Contract):
    family: Literal["repeated"]
    participants: int = Field(ge=12)
    field: Name
    singletons: Count
    largest: int = Field(ge=2)


class ModelComparison(Contract):
    previous: PriorModel
    used: int = Field(ge=12, le=100000)
    estimate: Term
    shared: Count
    before: Term | None
    after: Term | None

    def verify(self, plan, used, available):
        if (
            self.previous != plan.previous
            or self.used > available
            or not max(0, self.used + used - available) <= self.shared <= min(used, self.used)
            or bool(self.before) != bool(self.after)
            or self.shared < 12
            and self.before
        ):
            raise ValueError
        for term in (self.estimate, self.before, self.after):
            if term and (
                term.label != plan.predictors[0]
                or plan.family in ("cox", "logistic")
                and term.low <= 0
            ):
                raise ValueError
        old, new = set(self.previous.predictors), set(plan.predictors)
        if (old <= new and self.shared != used) or (new <= old and self.shared != self.used):
            raise ValueError


class ExposureShape(Contract):
    quartiles: list[Value] = Field(min_length=3, max_length=3)
    lower: Term
    upper: Term
    difference: Term


class Refinement(Contract):
    kind: Literal["hc3", "score", "balanced"]
    alternative: Term | None
    controls: list[Name] = Field(max_length=4)
    adjusted: Term | None
    shape: ExposureShape | None
    skipped: Literal["binary", "support", "unstable"] | None

    def verify(self, plan, main):
        x = plan.predictors[0]
        ratio = plan.family in ("logistic", "cox")
        expected = "score" if ratio else ("balanced" if plan.participant else "hc3")
        eligible = [n for n in plan.predictors[1:] if n not in plan.categorical]
        if (
            self.kind != expected
            or (self.skipped == "binary") != (x in plan.categorical)
            or bool(self.shape) == bool(self.skipped)
            or self.controls != [n for n in eligible if n in self.controls]
            or self.adjusted
            and not self.controls
            or self.alternative
            and self.kind != "balanced"
            and not math.isclose(self.alternative.value, main.value)
        ):
            raise ValueError
        for t in (self.alternative, self.adjusted):
            if t and (t.label != x or ratio and t.low <= 0):
                raise ValueError
        if self.shape:
            q1, median, q3 = self.shape.quartiles
            a, b, c = self.shape.lower, self.shape.upper, self.shape.difference
            if (
                not q1 < median < q3
                or [a.label, b.label, c.label]
                != ["Q1 to median", "Median to Q3", "Change in slope"]
                or ratio
                and min(a.low, b.low, c.low) <= 0
                or not math.isclose(
                    b.value / a.value if ratio else b.value - a.value,
                    c.value,
                    abs_tol=0 if ratio else 1e-12 * max(1, abs(a.value), abs(b.value)),
                )
            ):
                raise ValueError


class SiteTerm(Term):
    se: float = Field(gt=1e-90, lt=1e90)


SiteFit = SiteTerm | Literal["few", "few_events", "few_clusters", "unstable", "variation", "empty"]


class SiteRow(Contract):
    total: int = Field(ge=1, le=100000)
    used: Count
    local: SiteFit
    omitted: SiteFit


def chi_square_tail(q, df):
    """Upper tail for 1–19 integer df via the incomplete gamma recurrence."""
    x = q / 2
    if x == 0:
        return 1.0
    shape = 0.5 if df % 2 else 1.0
    tail = math.erfc(math.sqrt(x)) if df % 2 else math.exp(-x)
    while shape < df / 2:
        tail += math.exp(shape * math.log(x) - x - math.lgamma(shape + 1))
        shape += 1
    return tail


class Heterogeneity(Contract):
    q: float = Field(ge=0, allow_inf_nan=False)
    df: int = Field(ge=1, le=19)
    p: float = Field(ge=0, le=1)
    i2: float = Field(ge=0, le=100)


class SiteProfile(Contract):
    missing: list[Count] = Field(min_length=2, max_length=7)
    available: Count
    crude: SiteFit
    inclusive: SiteFit
    summaries: list[Value | list[Value]] = Field(max_length=6)

    def verify(self, plan, row):
        fields = [plan.field, *plan.predictors]
        extra = bool(plan.event or plan.participant)
        base = self.missing[:2] + (self.missing[-1:] if extra else [])
        if (
            len(self.missing) != len(fields) + extra
            or not row.used <= self.available <= row.total
            or not max(base) <= row.total - self.available <= sum(base)
            or max(self.missing) > row.total - row.used
            or self.available - row.used > sum(self.missing[2 : len(fields)])
            or self.crude == "empty"
            or self.inclusive == "empty"
            or self.available == row.used
            and self.inclusive != self.crude
            or len(fields) == 2
            and self.crude != row.local
            or len(self.summaries) != (len(fields) if row.used >= 12 else 0)
        ):
            raise ValueError
        for i, v in enumerate(self.summaries):
            if (i == 0 and plan.family == "logistic") or fields[i] in plan.categorical:
                if (
                    isinstance(v, list)
                    or not 0 <= v <= 1
                    or not math.isclose(v * row.used, round(v * row.used), abs_tol=1e-8)
                ):
                    raise ValueError
            elif (
                not isinstance(v, list)
                or len(v) != 3
                or not v[0] <= v[1] <= v[2]
                or (plan.event and i == 0 and v[0] <= 0)
            ):
                raise ValueError


class SiteChecks(Contract):
    profiles: list[SiteProfile] | None = Field(default=None, min_length=2, max_length=20)
    rows: list[SiteRow] = Field(min_length=2, max_length=20)
    heterogeneity: Heterogeneity | None

    def verify(self, plan, used, missing, investigation):
        if self.profiles and (
            len(self.profiles) != len(self.rows)
            or sum(p.available for p in self.profiles) != investigation.available
            or [sum(col) for col in zip(*(p.missing for p in self.profiles), strict=True)]
            != investigation.missing
        ):
            raise ValueError
        if (
            sum(r.used for r in self.rows) != used
            or sum(r.total for r in self.rows) != used + missing
            or sum(r.used > 0 for r in self.rows) < 2
        ):
            raise ValueError
        ratio = plan.family in ("logistic", "cox")
        effects = []
        for i, r in enumerate(self.rows):
            if r.used > r.total or (r.omitted == "empty") != (r.used == 0) or r.local == "empty":
                raise ValueError
            fits = [(r.local, r.used), (r.omitted, used - r.used)]
            if self.profiles:
                profile = self.profiles[i]
                profile.verify(plan, r)
                fits.extend([(profile.crude, r.used), (profile.inclusive, profile.available)])
            for term, count in fits:
                if term == "empty":
                    continue
                if (count < 12) != (term == "few"):
                    raise ValueError
                if isinstance(term, SiteTerm):
                    if (
                        term.label != plan.predictors[0]
                        or not term.low < term.value < term.high
                        or ratio
                        and term.low <= 0
                    ):
                        raise ValueError
                    center = math.log(term.value) if ratio else term.value
                    bounds = (
                        (math.log(term.low), math.log(term.high))
                        if ratio
                        else (term.low, term.high)
                    )
                    if not math.isclose(sum(bounds) / 2, center, abs_tol=1e-10 * term.se):
                        raise ValueError
                    if not ratio and not 1.95 < (term.high - term.low) / (2 * term.se) < 2.5:
                        raise ValueError
                    if ratio and not math.isclose(
                        math.log(term.high) - math.log(term.low),
                        3.919927969080108 * term.se,
                        abs_tol=1e-12,
                    ):
                        raise ValueError
                elif (
                    term == "few_clusters"
                    and not plan.participant
                    or term == "few_events"
                    and not ratio
                ):
                    raise ValueError
            if isinstance(r.local, SiteTerm):
                effects.append(
                    (math.log(r.local.value) if ratio else r.local.value, 1 / r.local.se**2)
                )
        h = self.heterogeneity
        if bool(h) != (len(effects) >= 2):
            raise ValueError
        if h:
            mean = math.fsum(y * w for y, w in effects) / math.fsum(w for _, w in effects)
            q = math.fsum(w * (y - mean) ** 2 for y, w in effects)
            df = len(effects) - 1
            if (
                h.df != df
                or not math.isclose(h.q, q, abs_tol=1e-9)
                or not math.isclose(h.p, chi_square_tail(h.q, df), abs_tol=1e-12)
                or not math.isclose(h.i2, 100 * (1 - df / q) if q > df else 0, abs_tol=1e-8)
            ):
                raise ValueError


class MixedEffect(Contract):
    value: Value
    low: Value
    high: Value

    @model_validator(mode="after")
    def ordered(self):
        if not self.low <= self.value <= self.high or not math.isclose(
            self.value - self.low, self.high - self.value, rel_tol=1e-6, abs_tol=1e-12
        ):
            raise ValueError
        return self


class Candidate(Contract):
    curved: bool
    slope: bool
    aic: Value


class Pooled(Contract):
    draws: Literal[20]
    seed: Literal[312]
    within: Value
    between: Value
    effect: MixedEffect


class Trajectory(Contract):
    candidates: list[Candidate] = Field(min_length=1, max_length=4)
    selected: int = Field(ge=0, le=3)
    start: Value
    end: Value
    effect: MixedEffect
    slopeSD: Value
    curve: list[MixedEffect] = Field(min_length=21, max_length=21)
    pooled: Pooled | None = None

    @model_validator(mode="after")
    def coherent(self):
        if (
            self.end <= self.start
            or self.selected >= len(self.candidates)
            or len({(c.slope, c.curved) for c in self.candidates}) != len(self.candidates)
            or self.slopeSD < 0
            or bool(self.slopeSD) != self.candidates[self.selected].slope
            or self.pooled
            and (self.pooled.within <= 0 or self.pooled.between < 0)
        ):
            raise ValueError
        return self


class UpdatedCox(Contract):
    effect: Term
    intervals: Count
    updated: Count
    ignored: Count
    missing: Count


class SensitivityFit(Contract):
    used: Count | None = None
    participants: Count | None = None
    effect: MixedEffect | None = None

    def check(self, limit):
        if (
            self.used is None
            or self.participants is None
            or not 0 <= self.participants <= self.used <= limit
            or bool(self.participants) != bool(self.used)
            or self.effect
            and (self.participants < 12 or self.used < self.participants + 5)
        ):
            raise ValueError


class WindowFit(SensitivityFit):
    days: int = Field(ge=1, le=365)
    matched: Count
    invalid: bool = False


class LabQuality(Contract):
    noPrior: Count
    stale: Count
    missing: Count
    windows: list[WindowFit] = Field(min_length=1, max_length=2)


class MeasureQuality(Contract):
    field: Name
    negative: Count
    extreme: Count


class VisitQuality(Contract):
    fields: list[MeasureQuality] = Field(min_length=1, max_length=6)
    flagged: Count
    screened: SensitivityFit | None = None
    lab: LabQuality | None = None

    def verify(self, plan, panel, fit):
        names = [
            c
            for c in [plan.field, *plan.predictors]
            if c != plan.visit and c not in plan.categorical
        ]
        concentrations = {b.field for b in plan.bindings if "/" in b.target}
        if (
            [f.field for f in self.fields] != names
            or any(f.negative and f.field not in concentrations for f in self.fields)
            or any(max(f.negative, f.extreme) > self.flagged for f in self.fields)
            or self.flagged > min(panel.matched, sum(f.negative + f.extreme for f in self.fields))
            or bool(self.lab) != bool(panel.timing)
        ):
            raise ValueError
        if self.screened:
            self.screened.check(min(fit.used - 1, panel.matched - self.flagged))
            if self.screened.used < fit.used - self.flagged:
                raise ValueError
        elif self.flagged > fit.missing:
            raise ValueError
        lab = self.lab
        if not lab:
            return
        t = panel.timing
        days = [d for d in [t.days // 2, min(365, t.days * 2)] if d and d != t.days]
        if (
            lab.noPrior + lab.stale + panel.matched > panel.rows[t.anchor]
            or lab.missing != fit.investigation.missing[1]
            or [w.days for w in lab.windows] != days
        ):
            raise ValueError
        for w in lab.windows:
            shorter = w.days < t.days
            if not (
                panel.matched - t.prior <= w.matched <= panel.matched
                if shorter
                else panel.matched <= w.matched <= panel.matched + lab.stale
            ):
                raise ValueError
            if w.invalid:
                if (
                    shorter
                    or w.matched == panel.matched
                    or w.used is not None
                    or w.participants is not None
                    or w.effect
                ):
                    raise ValueError
                continue
            w.check(w.matched)
            delta = w.matched - panel.matched
            if (
                not min(0, delta) <= w.used - fit.used <= max(0, delta)
                or w.participants > panel.common
                or w.used < fit.investigation.longitudinal.sameDay
            ):
                raise ValueError


class Longitudinal(Contract):
    quality: VisitQuality | None = None
    trajectory: Trajectory | None = None
    time: Name
    minGap: Value
    maxGap: Value
    intact: Count
    sameDay: Count
    gaps: Count
    trailing: Count
    changing: Count
    effect: MixedEffect | None = None
    within: MixedEffect | None = None
    between: MixedEffect | None = None
    complete: MixedEffect | None = None
    exact: MixedEffect | None = None
    lower: Value | None = None
    higher: Value | None = None
    icc: float | None = Field(default=None, ge=0, lt=1)
    residual: Value | None = None

    def verify(self, plan, used, missing, diagnostics):
        if (
            plan.unit != "visit"
            or self.trajectory
            and (not self.effect or self.trajectory.pooled and not self.gaps)
            or plan.visit != self.time
            or not isinstance(diagnostics, RepeatedDiagnostics)
            or not 0 < self.minGap <= self.maxGap
            or self.intact > used
            or self.sameDay > used
            or self.gaps > missing
            or self.trailing > self.gaps
            or self.changing > diagnostics.participants - diagnostics.singletons
            or bool(self.within) != bool(self.between)
            or self.within
            and self.changing < 5
            or self.complete
            and not 12 <= self.intact < used
            or self.exact
            and not 12 <= self.sameDay < used
            or not plan.window
            and self.sameDay != used
            or (self.lower is not None or self.higher is not None)
            and not self.gaps
            or bool(self.effect) != (self.icc is not None)
            or bool(self.effect) != (self.residual is not None)
            or self.residual is not None
            and self.residual <= 0
            or not self.effect
            and (
                self.complete
                or self.within
                or self.exact
                or self.lower is not None
                or self.higher is not None
            )
        ):
            raise ValueError


Triple = Annotated[list[Value], Field(min_length=3, max_length=3)]


def verify_estimate(term, reference, ratio):
    if (
        not reference
        or (ratio and term.low <= 0)
        or any(
            not math.isclose(a, b, rel_tol=2e-6, abs_tol=0 if ratio else 1e-9)
            for a, b in zip([term.value, term.low, term.high], reference, strict=True)
        )
    ):
        raise ValueError("Inconsistent independent estimate")


class CheckFit(Contract):
    label: str
    rows: Count
    term: Term | None
    reference: Triple | None


class Challenge(Contract):
    kind: Literal["bend", "periods", "participants"]
    primary: Triple
    estimates: list[CheckFit] = Field(max_length=2)
    field: Name | None = None
    pivot: Value | None = None
    changing: Count | None = None
    events: list[Count] | None = Field(default=None, min_length=2, max_length=2)

    def verify(self, plan, fit):
        details = fit.investigation
        ratio = plan.family in ("logistic", "cox")
        main = fit.terms[0]
        verify_estimate(main, self.primary, ratio)
        labels = [t.label for t in self.estimates]
        counts = [t.rows for t in self.estimates]
        if plan.family == "cox":
            if (
                self.kind != "periods"
                or self.field
                or self.changing is not None
                or not self.pivot
                or self.pivot <= 0
                or labels != ["Early hazard", "Later hazard"]
                or not self.events
                or sum(self.events) != details.diagnostics.events
                or self.events[0] < self.events[1]
                or counts[0] != fit.used
                or not self.events[1] <= counts[1] <= fit.used - self.events[0]
                or any(
                    t.term and n < max(10, 2 * len(plan.predictors))
                    for t, n in zip(self.estimates, self.events, strict=True)
                )
            ):
                raise ValueError
        elif plan.family == "repeated":
            d = details.diagnostics
            if (
                self.kind != "participants"
                or self.events
                or self.field
                or self.pivot is not None
                or labels != ["Within participants", "Between participants"]
                or counts != [fit.used - d.singletons, d.participants]
                or self.changing is None
                or self.changing > d.participants - d.singletons
                or self.changing < 12
                and self.estimates[0].term
            ):
                raise ValueError
        else:
            if self.kind != "bend" or self.events or self.changing is not None:
                raise ValueError
            controls = details.refinement.controls
            if not controls:
                if self.field or self.pivot is not None or labels:
                    raise ValueError
                return
            link = math.log if ratio else float
            chosen = max(
                (t for t in details.omitted if t.label in controls),
                key=lambda t: abs(link(t.value) - link(main.value)),
            )
            if (
                self.field != chosen.label
                or self.pivot is None
                or labels != ["Flexible adjustment"]
                or counts != [fit.used]
            ):
                raise ValueError
        for t in self.estimates:
            if t.term:
                if t.rows < 12 or t.term.label != t.label:
                    raise ValueError
                verify_estimate(t.term, t.reference, ratio)
            elif t.reference is not None:
                raise ValueError


class Investigation(Contract):
    challenge: Challenge | None = Field(default=None, exclude_if=lambda v: v is None)
    updated: UpdatedCox | None = None
    longitudinal: Longitudinal | None = None
    individual: list[Term | None] | None = Field(default=None, min_length=2, max_length=4)
    sites: SiteChecks | None = None
    refinement: Refinement | None = None
    comparison: ModelComparison | None = None
    diagnostics: BinaryDiagnostics | SurvivalDiagnostics | RepeatedDiagnostics | None = None
    available: int = Field(ge=12, le=100000)
    pair: Term
    common: Term
    missing: list[Count] = Field(min_length=2, max_length=7)
    coding: list[Coding] = Field(max_length=5)
    omitted: list[Term] = Field(max_length=4)
    scenarios: list[Scenario] = Field(min_length=1, max_length=5)
    interaction: Interaction | None
    withheld: Literal["sparse", "variation", "unstable"] | None

    def verify(self, plan, used, missing):
        if bool(self.updated) != (plan.unit == "updated"):
            raise ValueError
        if self.longitudinal:
            self.longitudinal.verify(plan, used, missing, self.diagnostics)
        if bool(self.sites) != bool(plan.site):
            raise ValueError
        if self.sites:
            self.sites.verify(plan, used, missing, self)
        if bool(self.comparison) != bool(plan.previous):
            raise ValueError
        if self.comparison:
            self.comparison.verify(plan, used, self.available)
        total = used + missing
        d = self.diagnostics
        if (d.family if d else None) != plan.family:
            raise ValueError
        ratio = plan.family in ("logistic", "cox")
        if ratio:
            minimum = max(5, len(plan.predictors) + 1)
            if not minimum <= d.events <= used or (
                plan.family == "logistic" and used - d.events < minimum
            ):
                raise ValueError
            terms = [self.pair, self.common, *self.omitted]
            if self.interaction:
                terms.extend(
                    [self.interaction.first, self.interaction.second, self.interaction.difference]
                )
            if any(t.low <= 0 for t in terms) or any(
                s.slope is not None and s.slope <= 0 for s in self.scenarios
            ):
                raise ValueError
        extra = bool(plan.event or plan.participant)
        if extra and d.field != (plan.event or plan.participant):
            raise ValueError
        if self.comparison and self.comparison.before:
            c = self.comparison
            if c.shared == c.used and c.before != c.estimate:
                raise ValueError
        if plan.participant and (
            self.missing[-1]
            or d.singletons > d.participants - 5
            or d.largest + 2 * (d.participants - d.singletons - 1) + d.singletons > used
            or d.singletons + d.largest * (d.participants - d.singletons) < used
        ):
            raise ValueError
        base = self.missing[:2] + (self.missing[-1:] if extra else [])
        if (
            not 12 <= used <= self.available <= total <= 100000
            or self.pair.label != plan.predictors[0]
            or self.common.label != self.pair.label
            or len(self.missing) != len(plan.predictors) + 1 + extra
            or max(self.missing) > missing
            or not max(base) <= total - self.available <= sum(base)
            or self.available - used > sum(self.missing[2 : 1 + len(plan.predictors)])
            or [term.label for term in self.omitted] != plan.predictors[1:]
            or [c.field for c in self.coding] != plan.categorical
            or any(c.reference >= c.comparison for c in self.coding)
            or bool(plan.subgroup) != bool(self.interaction or self.withheld)
            or self.interaction
            and self.withheld
        ):
            raise ValueError
        if self.interaction:
            group = self.interaction
            coding = self.coding[-1]
            if (
                sum(group.counts) != used
                or group.first.label != coding.reference
                or group.second.label != coding.comparison
                or group.difference.label != "Interaction"
                or not math.isclose(
                    group.second.value / group.first.value
                    if ratio
                    else group.second.value - group.first.value,
                    group.difference.value,
                    abs_tol=0
                    if ratio
                    else 1e-12 * max(1, abs(group.first.value), abs(group.second.value)),
                )
            ):
                raise ValueError
        scenarios = {s.kind: s.rows for s in self.scenarios}
        removed = used - scenarios.get("influence", used)
        if (
            len(scenarios) != len(self.scenarios)
            or not 1 <= removed <= (d.largest if plan.participant else 1)
            or plan.event
            and "low_outcome" in scenarios
        ):
            raise ValueError
        for kind, limit in (
            ("outcome", total - self.available),
            ("covariates", self.available - used),
        ):
            low = scenarios.get("low_" + kind)
            if (
                low != scenarios.get("high_" + kind)
                or low is not None
                and not used < low <= used + limit
            ):
                raise ValueError


class Coverage(Contract):
    n: Count
    mean: Value | None
    sd: Annotated[float, Field(ge=0, le=2e16, allow_inf_nan=False)] | None

    def verify(self, total, categorical):
        if (
            self.n > total
            or (self.mean is None) != (self.sd is None)
            or self.mean is not None
            and (self.n < 10 or categorical or abs(self.mean) > 2**53)
        ):
            raise ValueError


class LinkedMeasure(Contract):
    field: Name
    source: Literal[0, 1]
    matched: Coverage
    unmatched: Coverage


SourceIndex = Literal[0, 1, 2, 3]
PanelCount = Annotated[int, Field(ge=1, le=100000)]


class LabTiming(Contract):
    lab: SourceIndex
    anchor: SourceIndex
    days: int = Field(ge=1, le=365)
    prior: Count
    distinct: PanelCount
    oldest: Value


class Panel(Contract):
    timing: LabTiming | None = None
    key: Name
    visit: Name
    many: list[SourceIndex] = Field(min_length=1, max_length=3)
    rows: list[PanelCount] = Field(min_length=2, max_length=4)
    people: list[PanelCount] = Field(min_length=2, max_length=4)
    common: PanelCount
    matched: PanelCount
    participants: PanelCount
    baseline: int = Field(ge=0, le=100000)

    def check(self, plan):
        if bool(self.timing) != bool(plan.window):
            raise ValueError
        if (
            len(self.rows) != len(plan.inputs)
            or len(self.people) != len(self.rows)
            or self.key == self.visit
            or self.many != [i for i, n in enumerate(self.people) if n < self.rows[i]]
            or not self.baseline <= self.participants <= self.common <= min(self.people)
            or self.participants > self.matched
            or any(
                n > self.rows[i]
                or (
                    i in self.many
                    and (not self.timing or i != self.timing.lab)
                    and self.matched - self.participants > self.rows[i] - n
                )
                for i, n in enumerate(self.people)
            )
        ):
            raise ValueError

        t = self.timing
        if t and (
            sorted([t.lab, t.anchor]) != self.many
            or t.days != plan.window.days
            or not 0 <= t.oldest <= t.days
            or bool(t.prior) != bool(t.oldest)
            or t.prior > self.matched
            or not self.participants <= t.distinct <= min(self.rows[t.lab], self.matched)
            or self.matched - t.prior > t.distinct
            or t.distinct - self.participants > self.rows[t.lab] - self.people[t.lab]
        ):
            raise ValueError


class AlignedPanel(Panel):
    origins: list[SourceIndex] = Field(min_length=2, max_length=7)

    def verify(self, plan, fit):
        self.check(plan)
        repeated = plan.unit == "visit"
        if (
            self.key != plan.key
            or self.visit != plan.visit
            or fit.linkage
            or fit.left_only
            or fit.right_only
            or len(self.origins) != 1 + len(plan.predictors) + bool(plan.event)
            or max(self.origins) >= len(self.rows)
            or not plan.previous
            and len(set(self.origins)) != len(self.rows)
            or (self.origins[0] in self.many) != repeated
            or plan.event
            and self.origins[-1] in self.many
            or fit.used + fit.missing != (self.matched if repeated else self.baseline)
        ):
            raise ValueError
        if plan.unit == "updated":
            u = fit.investigation.updated if fit.investigation else None
            if (
                not u
                or len(self.many) != 1
                or self.origins[1] not in self.many
                or any(i in self.many for i in self.origins[2:])
                or u.effect.label != plan.predictors[0]
                or u.effect.low <= 0
                or not 1 <= u.updated <= min(fit.used, u.intervals - fit.used)
                or u.intervals + u.ignored + u.missing + fit.missing > self.matched
            ):
                raise ValueError
        stats = fit.investigation.longitudinal if fit.investigation else None
        if stats and stats.quality:
            stats.quality.verify(plan, self, fit)
        if self.timing:
            if (
                not stats
                or self.origins[:2] != [self.timing.anchor, self.timing.lab]
                or not self.timing.prior - fit.missing
                <= fit.used - stats.sameDay
                <= self.timing.prior
            ):
                raise ValueError
        if repeated:
            diag = fit.investigation.diagnostics if fit.investigation else None
            if (
                not isinstance(diag, RepeatedDiagnostics)
                or not self.participants - fit.missing <= diag.participants <= self.participants
            ):
                raise ValueError


class Fit(Contract):
    panel: AlignedPanel | None = None
    linkage: list[LinkedMeasure] | None = Field(default=None, min_length=2, max_length=7)
    investigation: Investigation | None = None
    used: int = Field(ge=4, le=1000000)
    missing: Count
    left_only: Count
    right_only: Count
    terms: list[Term] = Field(min_length=1, max_length=5)
    groups: list[Group] = Field(max_length=2)
    r2: float | None = Field(ge=0, le=1)
    intercept: Value | None = None

    def verify(self, plan):
        if bool(self.panel) != bool(plan.unit):
            raise ValueError
        if self.panel:
            self.panel.verify(plan, self)
        if self.linkage:
            if not plan.other or not self.investigation:
                raise ValueError
            fields = [plan.field, *plan.predictors, *([plan.event] if plan.event else [])]
            if [m.field for m in self.linkage] != fields:
                raise ValueError
            if (
                not (plan.previous or plan.site or plan.participant)
                and len({m.source for m in self.linkage}) != 2
            ):
                raise ValueError
            total = self.used + self.missing
            if len(self.investigation.missing) < len(fields):
                raise ValueError
            for index, m in enumerate(self.linkage):
                categorical = m.field in plan.categorical
                m.matched.verify(total, categorical)
                m.unmatched.verify(self.right_only if m.source else self.left_only, categorical)
                if m.matched.n != total - self.investigation.missing[index]:
                    raise ValueError
        if not plan.other and (self.left_only or self.right_only):
            raise ValueError
        if plan.other and self.used + self.missing + max(self.left_only, self.right_only) > 100000:
            raise ValueError
        if len(self.terms) != len(plan.predictors):
            raise ValueError
        term = self.terms[0]
        if (plan.method == "investigation") != bool(self.investigation):
            raise ValueError
        if self.investigation:
            self.investigation.verify(plan, self.used, self.missing)
            individual = self.investigation.individual
            null = 1 if plan.family in ("cox", "logistic") else 0
            reversal = (term.value - null) * (self.investigation.common.value - null) < 0
            if bool(individual) != bool(
                (self.linkage or self.panel) and len(plan.predictors) >= 3 and reversal
            ):
                raise ValueError
            if individual:
                for field, estimate in zip(plan.predictors[1:], individual, strict=True):
                    if estimate and (estimate.label != field or null and estimate.low <= 0):
                        raise ValueError
            if self.investigation.refinement:
                self.investigation.refinement.verify(plan, term)
            if self.investigation.challenge:
                if not self.investigation.refinement:
                    raise ValueError
                self.investigation.challenge.verify(plan, self)
            c = self.investigation.comparison
            if c and c.shared == self.used and c.after and c.after != term:
                raise ValueError
        if plan.method in ("regression", "investigation"):
            if (
                (self.r2 is None) != (plan.family in ("logistic", "cox"))
                or (self.intercept is None) != (plan.family == "cox")
                or plan.family in ("logistic", "cox")
                and any(t.low <= 0 for t in self.terms)
                or self.groups
                or self.used <= len(self.terms) + 1
                or [t.label for t in self.terms] != plan.predictors
            ):
                raise ValueError
        elif self.intercept is not None or self.r2 is not None:
            raise ValueError
        elif plan.method == "groups":
            a, b = self.groups
            if (
                a.count + b.count != self.used
                or a.label >= b.label
                or term.label != f"{b.label} − {a.label}"
                or not math.isclose(b.mean - a.mean, term.value)
            ):
                raise ValueError
        elif self.groups or term.label != "Pearson r" or term.low < -1 or term.high > 1:
            raise ValueError


class ProfileColumn(Contract):
    extreme: Count = 0
    issue: Literal["mixed_codes", "label_variants", "mixed_type"] | None = None
    repeated: bool = False
    name: Name
    missing: Count
    kind: Literal[
        "numeric", "binary", "binary_numeric", "identifier", "blocked_id", "constant", "other"
    ]


class TableProfile(Contract):
    source: SourceIndex
    sheet: Name | None
    rows: int = Field(ge=0, le=1000000)
    columns: list[ProfileColumn] = Field(max_length=128)
    skipped: Literal["label", "formula"] | None = None


class Relationship(Contract):
    left: int = Field(ge=0)
    right: int = Field(ge=0)
    key: Name
    matched: int = Field(gt=0, le=100000)


class Discovery(Contract):
    panel: Panel | None = None
    tables: list[TableProfile] = Field(min_length=1, max_length=32)
    links: list[Relationship] = Field(max_length=128)

    def verify(self, plan):
        inputs = plan.inputs
        if self.links and (len(inputs) != 2 or self.panel):
            raise ValueError
        if self.panel:
            panel = self.panel
            panel.check(plan)
            if [t.rows for t in self.tables] != panel.rows:
                raise ValueError
            for i, t in enumerate(self.tables):
                columns = {c.name: c for c in t.columns}
                key = columns.get(panel.key)
                if (
                    t.source != i
                    or not key
                    or key.missing
                    or key.kind != ("blocked_id" if i in panel.many else "identifier")
                    or i in panel.many
                    and (panel.visit not in columns or columns[panel.visit].missing)
                ):
                    raise ValueError
        if {t.source for t in self.tables} != set(range(len(inputs))) or sum(
            len(t.columns) for t in self.tables
        ) > 128:
            raise ValueError
        for i, spec in enumerate(inputs):
            group = [t for t in self.tables if t.source == i]
            if len(group) > 8 or len({t.sheet for t in group}) != len(group):
                raise ValueError
            for t in group:
                if (
                    bool(t.sheet) != (spec.format == "xlsx")
                    or bool(t.skipped) == bool(t.columns)
                    or t.skipped
                    and (t.rows or not t.sheet)
                    or plan.other
                    and t.rows > 100000
                    or len({c.name for c in t.columns}) != len(t.columns)
                    or any(
                        c.missing + c.extreme > t.rows
                        or c.extreme
                        and (c.kind != "numeric" or t.rows - c.missing < 12)
                        for c in t.columns
                    )
                ):
                    raise ValueError
        seen = set()
        for link in self.links:
            pair = (link.left, link.right, link.key)
            if pair in seen or max(link.left, link.right) >= len(self.tables):
                raise ValueError
            seen.add(pair)
            for source, index in enumerate((link.left, link.right)):
                t = self.tables[index]
                if (
                    t.source != source
                    or t.rows < link.matched
                    or not any(
                        c.name == link.key and c.kind == "identifier" and not c.missing
                        for c in t.columns
                    )
                ):
                    raise ValueError


class PipelineFit(Contract):
    degree: Literal[1, 2]
    coefficients: list[Value] = Field(min_length=2, max_length=3)
    rmse: Value = Field(gt=0)
    diagnostics: Hex
    r: Version


class PipelineResult(Contract):
    source: Hex
    program: Hex
    pairs: Hex
    outcome: Name
    predictor: Name
    used: int = Field(ge=30, le=500000)
    missing: Count
    minimum: Value
    maximum: Value
    center: Value
    scale: Value = Field(gt=0)
    signal: Value = Field(ge=0, le=1)
    fits: list[PipelineFit] = Field(min_length=1, max_length=2)
    selected: Literal[1, 2]
    lower_x: Value
    upper_x: Value
    change: Value
    se: Value = Field(gt=0)
    points: list[Annotated[list[Value], Field(min_length=4, max_length=4)]] = Field(
        min_length=1, max_length=32
    )

    @model_validator(mode="after")
    def coherent(self):
        if (
            self.outcome == self.predictor
            or self.used + self.missing > 500000
            or not self.minimum <= self.lower_x < self.upper_x <= self.maximum
            or not self.minimum < self.center < self.maximum
            or len(self.fits) != 1 + int(self.signal >= 0.05)
            or any(
                f.degree != i or len(f.coefficients) != i + 1 or f.r != self.fits[0].r
                for i, f in enumerate(self.fits, 1)
            )
            or self.selected
            != (2 if len(self.fits) == 2 and self.fits[1].rmse <= 0.95 * self.fits[0].rmse else 1)
        ):
            raise ValueError("Inconsistent analysis path")
        total = 0
        tolerance = max(abs(self.minimum), abs(self.maximum)) * 1e-9
        for index, (i, n, x, _) in enumerate(self.points):
            if not (
                i == index
                and (index == 0 or self.points[index - 1][2] < x)
                and self.minimum - tolerance <= x <= self.maximum + tolerance
                and n.is_integer()
                and n >= 5
            ):
                raise ValueError("Inconsistent chart")
            total += n
        mean = math.fsum(row[1] * row[2] for row in self.points) / total
        if not math.isclose(mean, self.center, abs_tol=tolerance):
            raise ValueError("Inconsistent predictor mean")
        a = (self.lower_x - self.center) / self.scale
        b = (self.upper_x - self.center) / self.scale
        fit = self.fits[self.selected - 1]
        delta = sum(v * (b**k - a**k) for k, v in enumerate(fit.coefficients))
        if total != self.used or not math.isclose(delta, self.change, abs_tol=1e-8, rel_tol=1e-6):
            raise ValueError("Inconsistent estimate")
        return self


class Result(Contract):
    pipeline: PipelineResult | None = None
    plan: Plan
    discovery: Discovery | None = None
    fields: list[Column] = Field(max_length=64)
    stats: Statistics | None
    fit: Fit | None = None

    def verify(self, plan):
        if plan != self.plan or len({c.name for c in self.fields}) != len(self.fields):
            raise ValueError
        if plan.method == "pipeline":
            p = self.pipeline
            if (
                not p
                or self.discovery
                or self.fit
                or self.stats
                or p.source != plan.sha256
                or p.outcome != plan.field
                or [p.predictor] != plan.predictors
                or [c.name for c in self.fields] != [p.outcome, p.predictor]
                or any(c.kind != "numeric" or c.shape != [p.used + p.missing] for c in self.fields)
                or p.program
                != hashlib.sha256(
                    b"\0".join(
                        (BUNDLE / name).read_bytes()
                        for name in (
                            "library.py",
                            "stored.py",
                            "storage_pipeline.py",
                            "trajectory_check.R",
                        )
                    )
                ).hexdigest()
            ):
                raise ValueError("Unexpected pipeline output")
            return
        if self.pipeline:
            raise ValueError
        if plan.discover:
            if not self.discovery or self.fields or self.stats or self.fit:
                raise ValueError
            if plan.window and not self.discovery.panel:
                raise ValueError
            self.discovery.verify(plan)
            return
        if self.discovery or not self.fields:
            raise ValueError
        if (
            plan.format == "xlsx"
            and not plan.field
            and not plan.sheet
            and all(c.kind == "sheet" and not c.shape for c in self.fields)
            and not self.stats
            and not self.fit
        ):
            return
        if plan.format != "hdf5" and any(
            len(c.shape) != 1 or c.shape != self.fields[0].shape for c in self.fields
        ):
            raise ValueError
        if plan.method:
            names = [plan.field, *plan.predictors]
            if plan.event or plan.participant:
                names.append(plan.event or plan.participant)
            if plan.site:
                names.append(plan.site)
            if (
                not self.fit
                or self.stats
                or [c.name for c in self.fields] != names
                or any(c.shape != [self.fit.used + self.fit.missing] for c in self.fields)
            ):
                raise ValueError
            self.fit.verify(plan)
            # Earlier saved chats can lack these checks. New runner responses must include them.
            if self.fit.investigation and (
                not self.fit.investigation.challenge
                or not self.fit.investigation.refinement
                or plan.other
                and not (self.fit.linkage or self.fit.panel)
                or plan.site
                and not self.fit.investigation.sites.profiles
            ):
                raise ValueError
            return
        if self.fit:
            raise ValueError
        s = self.stats
        if plan.field is None:
            if s is not None:
                raise ValueError
            return
        col = self.fields[0]
        if (
            len(self.fields) != 1
            or col.name != plan.field
            or col.kind != "numeric"
            or len(col.shape) not in (1, 2)
            or s is None
        ):
            raise ValueError
        n = s.observed
        low, high = s.edges[0], s.edges[-1]
        if (
            n + s.missing != math.prod(col.shape)
            or n + s.missing > 64_000_000
            or sum(s.bins) != n
            or s.zeros > n
            or (n == 1) != (s.sd is None)
            or not low <= s.mean <= high
            or (s.zeros and not low <= 0 <= high)
            or not s.bins[0]
            or not s.bins[-1]
            or len(s.edges) != len(s.bins) + 1
        ):
            raise ValueError
        if low == high:
            if len(s.bins) != 1 or s.sd not in (None, 0) or s.zeros != (n if low == 0 else 0):
                raise ValueError
        elif (
            len(s.bins) != 8
            or any(a >= b for a, b in zip(s.edges[:-1], s.edges[1:], strict=True))
            or any(
                not math.isclose(x, low + (high - low) * (i / 8), abs_tol=(high - low) * 1e-12)
                for i, x in enumerate(s.edges)
            )
        ):
            raise ValueError


class Report(Contract):
    result: Result
    image: Hex
    environment: Environment

    def verify(self, plan):
        self.environment.verify()
        self.result.verify(plan)
