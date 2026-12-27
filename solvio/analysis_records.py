"""Declarative browser replay settings. Never accept executable expressions or file contents."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .tool_registry import CheckSignal, ComputationSignal

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Column = Annotated[int, Field(ge=0, le=99)]
OptionalColumn = Annotated[int, Field(ge=-1, le=99)]
ColumnId = Annotated[str, Field(pattern=r"^c(?:[1-9][0-9]?|100)$")]
Label = Annotated[str, Field(max_length=80)]
Unit = Annotated[str, Field(max_length=40)]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ExpressionPlan(Settings):
    method: Literal["import", "welch", "moderated"]
    gene: Column
    effect: OptionalColumn
    p: OptionalColumn
    reference: list[Column] = Field(max_length=100)
    comparison: list[Column] = Field(max_length=100)
    baseline: Label
    contrast: Label
    correction: Literal["BH", "Bonferroni"]


class Filters(Settings):
    alpha: float = Field(gt=0, le=1)
    minimum: float = Field(ge=0)


class Expression(Settings):
    kind: Literal["expression"]
    plan: ExpressionPlan
    filters: Filters
    selected: int = Field(ge=0, lt=100000)


class SurvivalColumns(Settings):
    id: Column
    time: Column
    status: Column
    group: OptionalColumn


class Comparison(Settings):
    logRank: bool
    cox: bool
    reference: Label
    covariates: list[Column] = Field(max_length=100)
    kmCheck: bool | None = None


class RiskSettings(Settings):
    uncertainty: Literal[True] | None = None
    fineGray: bool
    causeSpecific: bool
    reference: Label
    covariates: list[Column] = Field(max_length=6)


class CompetingEvent(Settings):
    code: Annotated[str, Field(min_length=1, max_length=32)]
    name: Annotated[str, Field(min_length=1, max_length=64)]


class SurvivalPlan(Settings):
    columns: SurvivalColumns
    event: Label
    censored: Label
    unit: Literal["hours", "days", "weeks", "months", "years"]
    origin: Label
    endpoint: Label
    comparison: Comparison | None = None
    competing: CompetingEvent | None = None
    risks: RiskSettings | None = None

    @model_validator(mode="after")
    def check_causes(self):
        if r := self.risks:
            if (
                not self.competing
                or (r.uncertainty and not r.fineGray)
                or not (r.fineGray or r.causeSpecific)
                or len(set(r.covariates)) != len(r.covariates)
                or set(r.covariates).intersection(self.columns.model_dump().values())
                or not (r.reference or r.covariates)
            ):
                raise ValueError("Invalid competing-risk predictors.")
        if self.competing and (
            self.comparison
            or not self.event
            or len({self.event, self.censored, self.competing.code}) != 3
        ):
            raise ValueError("Conflicting event settings.")
        return self


class Survival(Settings):
    kind: Literal["survival"]
    plan: SurvivalPlan
    time: Annotated[float, Field(ge=0)] | None


class ForestColumns(Settings):
    study: Column
    estimate: Column
    lower: Column
    upper: Column
    source: OptionalColumn
    size: OptionalColumn
    measure: OptionalColumn
    level: OptionalColumn


class ForestPlan(Settings):
    columns: ForestColumns
    outcome: Label
    comparison: Label
    measure: Literal["RR", "OR", "HR", "MD", "SMD"]
    level: Literal["90", "95", "99"]
    units: Unit


class Forest(Settings):
    kind: Literal["forest"]
    plan: ForestPlan
    omitted: list[Annotated[int, Field(ge=1, le=100)]] = Field(max_length=100)


class TablePlan(Settings):
    operation: Literal["summary", "counts", "groups", "scatter", "followup"]
    x: ColumnId
    y: ColumnId | None
    missing: Literal["common", "blank"]
    unit: Unit
    yUnit: Unit

    @model_validator(mode="after")
    def validate_followup(self):
        if self.operation == "followup" and (not self.y or self.y == self.x or self.yUnit):
            raise ValueError("Select distinct baseline and follow-up measurements.")
        return self


class Table(Settings):
    kind: Literal["table"]
    plan: TablePlan
    method: Literal["welch", "distributions", "correlation"] | None = None

    @model_validator(mode="after")
    def validate_method(self):
        if self.method is None:
            return self
        plan = self.plan
        expected = "scatter" if self.method == "correlation" else "groups"
        if (
            plan.operation != expected
            or not plan.y
            or plan.y == plan.x
            or plan.missing != "common"
            or plan.unit
            or plan.yUnit
        ):
            raise ValueError("Invalid study comparison settings.")
        return self


class RegressionPlan(Settings):
    pool: Literal[True] | None = None
    external: Digest | None = None
    site: ColumnId | None = None
    transport: Digest | None = None
    strategies: Literal[True] | None = None
    predictive: Literal[True] | None = None
    selectFill: Literal[True] | None = None
    refine: Literal[True] | None = None
    patterns: Literal["both", "curvature", "interactions"] | None = None
    investigation: Literal[True] | None = None
    outcome: ColumnId
    exposure: ColumnId
    adjust: list[ColumnId] = Field(max_length=4)
    event: Annotated[int, Field(strict=True, ge=0, le=1)] | None = None

    @model_validator(mode="after")
    def check_columns(self):
        if self.pool and (self.external or self.investigation):
            raise ValueError("Pooled inference requires a single additive model.")
        if self.site and not self.external:
            raise ValueError("A site comparison needs an independent validation table.")
        if self.selectFill and not self.predictive:
            raise ValueError("Missing-data selection requires prediction checks.")
        if self.predictive and not self.strategies:
            raise ValueError("Prediction checks need independent model comparison.")
        if self.strategies and not self.transport:
            raise ValueError("Alternative models require an independent test cohort.")
        if self.transport and (not self.external or self.transport == self.external):
            raise ValueError("Recalibration requires separate calibration and test files.")
        if self.refine and not self.patterns:
            raise ValueError("Joint validation requires planned checks.")
        if self.patterns and not self.investigation:
            raise ValueError("Pattern checks require an investigation.")
        if not self.adjust and (self.investigation or self.event is None):
            raise ValueError("This regression requires adjustment.")
        keys = [self.outcome, self.exposure, *self.adjust]
        if len(set(keys)) != len(keys):
            raise ValueError("The regression needs distinct variables.")
        return self


class Regression(Settings):
    kind: Literal["regression"]
    plan: RegressionPlan

    def extends_table(self, original):
        plan = original.get("plan", {})
        return (
            original.get("method") == "welch"
            and plan.get("operation") == "groups"
            and plan.get("missing") == "common"
            and self.plan.event is None
            and self.plan.outcome == plan.get("x")
            and self.plan.exposure == plan.get("y")
        )


class WorkflowPlan(Settings):
    steps: list[TablePlan] = Field(min_length=2, max_length=4)
    focus: int = Field(ge=0, le=3)

    @model_validator(mode="after")
    def check_steps(self):
        if self.focus >= len(self.steps) or len({s.missing for s in self.steps}) != 1:
            raise ValueError("Invalid chart selection or missing-value rule.")
        if len({(s.operation, s.x, s.y) for s in self.steps}) != len(self.steps):
            raise ValueError("Duplicate workflow step.")
        for step in self.steps:
            paired = step.operation in {"scatter", "groups", "followup"}
            if paired != (step.y is not None) or step.x == step.y:
                raise ValueError("Check the workflow columns.")
        return self


class Diagnostic(Settings):
    basis: int = Field(ge=1, le=3)
    signal: CheckSignal
    source: Literal["browser", "model"]


Header = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^\p{Cc}\p{Cf}]+$")]


class ReviewedColumn(Settings):
    file: Literal["A", "B"]
    column: ColumnId
    header: Header
    template: Header


class Workflow(Settings):
    screen: Literal["coverage-v1"] | None = Field(default=None, exclude_if=lambda v: v is None)
    aliases: list[ReviewedColumn] | None = Field(
        default=None, min_length=1, max_length=8, exclude_if=lambda v: v is None
    )
    kind: Literal["workflow"]
    plan: WorkflowPlan
    rowCoverage: bool = False
    sharedRows: bool = False
    # Adaptively chosen steps always form a suffix after at least one original step.
    checks: list[Diagnostic] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_diagnostics(self):
        steps = self.plan.steps
        if self.screen and (
            not self.sharedRows
            or self.aliases
            or self.checks
            or any(s.unit or s.yUnit for s in steps)
            or [s.operation for s in steps]
            not in (
                ["summary", "summary", "scatter"],
                ["summary", "counts", "groups"],
                ["summary", "counts", "groups", "scatter"],
            )
        ):
            raise ValueError("Check the outcome exploration steps.")
        if self.screen:
            outcome, other, comparison = steps[:3]
            if comparison.operation == "groups":
                valid = (
                    self.plan.focus == 2
                    and comparison.x == outcome.x
                    and comparison.y == other.x
                    and (len(steps) == 3 or (steps[3].y == outcome.x and steps[3].x != other.x))
                )
            else:
                valid = (
                    self.plan.focus in (0, 2)
                    and comparison.y == outcome.x
                    and comparison.x == other.x
                )
            if not valid:
                raise ValueError("Check the outcome and comparison columns.")
        for i, check in enumerate(self.checks, len(steps) - len(self.checks)):
            if check.basis > i:
                raise ValueError
            basis, step = steps[check.basis - 1], steps[i]
            if check.signal == "baseline_coverage":
                valid = step.operation == "followup" and (
                    (basis.operation == "summary" and step.y == basis.x)
                    or (basis.operation == "scatter" and {basis.x, basis.y} == {step.x, step.y})
                )
            elif check.signal == "missing_measure":
                valid = (
                    basis.operation == "summary"
                    and step.operation == "groups"
                    and step.x == basis.x
                )
            elif check.signal == "group_totals":
                valid = (
                    basis.operation == "groups" and step.operation == "counts" and step.x == basis.y
                )
            else:
                valid = (
                    basis.operation == "scatter"
                    and step.operation == "summary"
                    and step.x in (basis.x, basis.y)
                )
            if not valid:
                raise ValueError
        return self

    def extends_table(self, original):
        return len(self.checks) == len(self.plan.steps) - 1 and self.plan.steps[
            0
        ].model_dump() == original.get("plan")


class CohortPlan(Settings):
    id: Column
    by: Column | None
    split: Literal["availability", "levels"]
    numeric: list[Column] = Field(max_length=8)
    categories: list[Column] = Field(max_length=8)
    visits: list[Column] = Field(max_length=8)
    missing: Literal["blank", "common"]

    @model_validator(mode="after")
    def valid_columns(self):
        baseline = self.numeric + self.categories
        if (
            len(baseline) > 8
            or bool(baseline) != (self.by is not None)
            or not (self.visits or baseline)
        ):
            raise ValueError("Check baseline and visit selections.")
        columns = [self.id, *baseline, *self.visits]
        if self.by is not None and not (self.split == "availability" and self.by in self.visits):
            columns.append(self.by)
        if len(set(columns)) != len(columns):
            raise ValueError("Duplicate cohort column.")
        return self


class Cohort(Settings):
    kind: Literal["cohort"]
    plan: CohortPlan


class MixedPlan(Settings):
    site: ColumnId | None = None
    pool: Literal[True] | None = None
    external: Digest | None = None
    investigate: Literal[True] | None = None
    sharedSchedule: Literal[True] | None = None
    compare: Literal[True] | None = None
    timeUnit: str | None = Field(default=None, max_length=24)
    outcomeUnit: str | None = Field(default=None, max_length=24)
    subject: Column
    time: Column
    outcome: Column
    group: OptionalColumn
    delta: float | None = Field(gt=0, le=1e12)

    @model_validator(mode="after")
    def distinct(self):
        if self.site and not self.external:
            raise ValueError("Separate sites require an external cohort.")
        if (self.investigate and not self.compare) or (
            (self.sharedSchedule or self.pool or self.external) and not self.investigate
        ):
            raise ValueError("Check trajectory settings.")
        if self.compare and self.delta is not None:
            raise ValueError("Dropout shifts require a shared visit schedule.")
        if len({self.subject, self.time, self.outcome, self.group}) != 4:
            raise ValueError("Mixed model requires distinct columns.")
        return self


class FactorPlan(Settings):
    transport: Digest | None = None
    external: Digest | None = None
    outcome: Column
    predictors: list[Column] = Field(min_length=2, max_length=7)
    automatic: bool
    previous: list[Column] | None = Field(default=None, min_length=2, max_length=7)

    @model_validator(mode="after")
    def compare(self):
        if self.transport and (not self.external or self.transport == self.external):
            raise ValueError("Choose separate calibration and test files.")
        for columns in (self.predictors, self.previous or []):
            if self.outcome in columns or len(set(columns)) != len(columns):
                raise ValueError("Separate the outcome and predictors.")
        if self.previous and (
            self.automatic or len(set(self.previous) ^ set(self.predictors)) != 1
        ):
            raise ValueError("Revise one factor at a time.")
        return self


class Factors(Settings):
    kind: Literal["factors"]
    plan: FactorPlan


class SurvivalValidationPlan(Settings):
    external: Digest
    id: Column
    time: Column
    event: Column
    predictors: list[Column] = Field(min_length=1, max_length=6)
    horizon: float = Field(gt=0, le=1e100)
    unit: Literal["days", "weeks", "months", "years"]

    @model_validator(mode="after")
    def distinct_columns(self):
        if len({self.id, self.time, self.event, *self.predictors}) != 3 + len(self.predictors):
            raise ValueError("Use separate columns for IDs, outcomes and predictors.")
        return self


class SurvivalValidation(Settings):
    kind: Literal["survivalValidation"]
    plan: SurvivalValidationPlan


class Mixed(Settings):
    kind: Literal["mixed"]
    plan: MixedPlan


class InquiryPlan(Settings):
    outcome: ColumnId
    predictor: ColumnId
    method: Literal["auto", "groups", "curve"]

    @model_validator(mode="after")
    def pair(self):
        if self.outcome == self.predictor:
            raise ValueError("Choose two distinct measurements.")
        return self


class Exploratory(Settings):
    kind: Literal["exploratory"]
    plan: InquiryPlan


class VersionPin(Settings):
    id: str = Field(pattern=r"^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$")
    number: int = Field(ge=1, le=50)


class FilePin(VersionPin):
    format: Literal["csv", "tsv"]


class TemplatePin(VersionPin):
    sha256: Digest


class SplineCurve(Settings):
    x: str = Field(min_length=1, max_length=60)
    y: str = Field(min_length=1, max_length=160)
    points: list[Annotated[list[float], Field(min_length=5, max_length=5)]] = Field(
        min_length=41, max_length=41
    )


class SplineRepair(Settings):
    method: Literal["line", "blend", "offset", "scaled"]
    intercept: float = Field(ge=-1e100, le=1e100)
    slope: float = Field(gt=0, le=1e100)
    stable: bool

    @model_validator(mode="after")
    def check_coefficients(self):
        if (self.method != "scaled" and self.slope != 1) or (
            self.method in ("line", "blend") and self.intercept != 0
        ):
            raise ValueError("Unexpected recalibration coefficients.")
        return self


class SplineContrast(Settings):
    mean: float
    low: float
    high: float

    @model_validator(mode="after")
    def valid_interval(self):
        if not -1e103 <= self.low <= self.mean <= self.high <= 1e103:
            raise ValueError("Invalid diagnostic interval.")
        return self


class SplineAssessment(Settings):
    checks: list[SplineContrast | None] = Field(min_length=3, max_length=3)
    paired: SplineContrast
    reference: SplineContrast
    check: SplineContrast | None


class AdjustedPlan(Settings):
    probes: list[float | None] | None = Field(
        default=None, min_length=3, max_length=3, exclude_if=lambda v: v is None
    )
    assessment: SplineAssessment | None = Field(default=None, exclude_if=lambda v: v is None)
    repair: SplineRepair | Literal["withheld"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    transport: Digest | None = Field(default=None, exclude_if=lambda v: v is None)
    first: list[ColumnId] = Field(min_length=3, max_length=6)
    second: list[ColumnId] = Field(min_length=3, max_length=6)
    external: Digest
    binary: bool
    automatic: bool
    reused: Literal[True] | None = Field(default=None, exclude_if=lambda v: v is None)
    spline: SplineCurve | Literal["unavailable"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    checks: list[list[list[float]]] | None = Field(
        default=None, min_length=2, max_length=2, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def check_roles(self):
        if len(self.first) != len(self.second) or any(
            len(set(role)) != len(role) for role in (self.first, self.second)
        ):
            raise ValueError("Match distinct columns for each model role in both files.")
        if self.probes and (
            not isinstance(self.repair, SplineRepair)
            or any(v is not None and (v == 0 or abs(v) > 1e101) for v in self.probes)
        ):
            raise ValueError("Expected fixed directions from the selection population.")
        if bool(self.assessment) != bool(self.probes and self.transport):
            raise ValueError(
                "Independent checks require the third population and saved predictions."
            )
        if self.repair and not isinstance(self.spline, SplineCurve):
            raise ValueError("A correction requires a fitted spline.")
        if self.transport and (
            not isinstance(self.repair, SplineRepair) or self.transport == self.external
        ):
            raise ValueError("Expected a locked correction and a new cohort.")
        if self.reused and not self.spline:
            raise ValueError("Expected a population prediction check.")
        if self.spline and not self.checks:
            raise ValueError("Spline comparison requires the underlying adjusted fits.")
        if isinstance(self.spline, SplineCurve):
            last = -float("inf")
            for x, additive, point, lower, upper in self.spline.points:
                if (
                    x <= last
                    or max(abs(x), abs(additive), abs(lower), abs(upper)) > 1e100
                    or not lower <= point <= upper
                    or (self.binary and not (0 <= additive <= 1 and 0 <= lower <= upper <= 1))
                ):
                    raise ValueError("Invalid adjusted prediction curve.")
                last = x
        if self.checks:
            for cohort in self.checks:
                terms = []
                if not 1 <= len(cohort) <= 7:
                    raise ValueError("Expected a primary model and bounded sensitivity checks.")
                for row in cohort:
                    if len(row) != 5:
                        raise ValueError("Invalid model summary.")
                    term, n, value, lower, upper = row
                    if (
                        not term.is_integer()
                        or term not in (*range(len(self.first)), 6)
                        or not n.is_integer()
                        or not 6 <= n <= 10000
                        or not -1e100 <= lower <= value <= upper <= 1e100
                        or (self.binary and lower <= 0)
                    ):
                        raise ValueError("Check the model term, row count and interval.")
                    terms.append(term)
                if terms != sorted(set(terms)) or terms[0] != 0:
                    raise ValueError("Unexpected model order.")
            if [r[0] for r in self.checks[0] if r[0] != 6] != [
                r[0] for r in self.checks[1] if r[0] != 6
            ]:
                raise ValueError("Pattern checks must match.")
        return self


class AdjustedCohorts(Settings):
    kind: Literal["adjustedCohorts"]
    plan: AdjustedPlan


class ComparisonPlan(Settings):
    investigation: Literal["auto", "browser", "verify", "unavailable"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    first: WorkflowPlan
    second: WorkflowPlan
    external: Digest
    standardize: Literal["pooled"] | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def matching_steps(self):
        a, b = self.first.steps, self.second.steps
        if self.investigation:
            for steps in (a, b):
                if (
                    len(steps) != 2
                    or steps[0].operation != "summary"
                    or steps[1].operation not in ("groups", "scatter")
                    or steps[0].x != steps[1].x
                    or bool(self.standardize) != (steps[1].operation == "groups")
                ):
                    raise ValueError("Select one outcome with the same comparison in both files.")
        if self.standardize and not any(s.operation == "groups" for s in a):
            raise ValueError("A pooled group mix requires a grouped measurement.")
        if len(a) != len(b) or any(
            s.missing != "common" or s.operation == "followup" or s.unit or s.yUnit for s in a + b
        ):
            raise ValueError("Expected matching descriptive steps.")
        mapping = {}
        for left, right in zip(a, b, strict=True):
            if left.operation != right.operation:
                raise ValueError("Match the workflow step order.")
            for x, y in ((left.x, right.x), (left.y, right.y)):
                if mapping.setdefault(x, y) != y:
                    raise ValueError("Use one mapping per field.")
        if len(set(mapping.values())) != len(mapping):
            raise ValueError("Map different fields to distinct columns.")
        return self


class WorkflowComparison(Settings):
    aliases: list[ReviewedColumn] | None = Field(
        default=None, min_length=1, max_length=16, exclude_if=lambda v: v is None
    )
    kind: Literal["workflowComparison"]
    plan: ComparisonPlan


class WorkflowCheck(Settings):
    """Browser-reported provenance only. No server attestation or executable code."""

    input: Digest
    output: Digest
    fileVersion: int = Field(ge=1, le=50)
    secondInput: Digest | None = Field(default=None, exclude_if=lambda v: v is None)
    secondFileVersion: int | None = Field(default=None, ge=1, le=50, exclude_if=lambda v: v is None)
    python: str = Field(pattern=r"^3\.[0-9]{1,2}\.[0-9]{1,3}$")
    runtime: Digest
    scriptSha256: Digest
    resultSha256: Digest


class ComputationTrace(Settings):
    method: Literal["groups", "curve", "linear", "logistic"]
    diagnostics: list[ComputationSignal] = Field(max_length=5)
    action: Literal[
        "automatic", "retain", "compare", "curvature", "interactions", "unavailable", "unstable"
    ]

    def check(self, settings):
        if isinstance(settings, Exploratory):
            if (
                self.method != settings.plan.method
                or self.action != "automatic"
                or self.diagnostics
            ):
                raise ValueError
            return
        if not isinstance(settings, Regression):
            raise ValueError
        plan = settings.plan
        expected = "linear" if plan.event is None else "logistic"
        if (
            self.method != expected
            or plan.external
            or plan.pool
            or plan.refine
            or (self.action == "automatic") != (not plan.adjust)
            or (self.action == "automatic" and self.diagnostics)
            or bool(plan.investigation) != (self.action in ("compare", "curvature", "interactions"))
            or plan.patterns
            != (self.action if self.action in ("curvature", "interactions") else None)
        ):
            raise ValueError


# Quoted from the question. The researcher agreed to run the closest analysis
# without these parts, and the saved text repeats them for every later reader.
UncoveredPart = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$")]


class AnalysisRecord(Settings):
    uncovered: list[UncoveredPart] | None = Field(
        default=None, min_length=1, max_length=8, exclude_if=lambda v: v is None
    )
    planning: ComputationTrace | None = Field(default=None, exclude_if=lambda v: v is None)
    template: TemplatePin | None = Field(default=None, exclude_if=lambda v: v is None)
    pythonCheck: WorkflowCheck | None = None
    files: list[FilePin] | None = Field(default=None, min_length=1, max_length=3)
    version: Literal["solvio.chat-run.v1"]
    input: Digest
    output: Digest
    settings: Annotated[
        Expression
        | Survival
        | Factors
        | SurvivalValidation
        | Forest
        | Table
        | Workflow
        | AdjustedCohorts
        | WorkflowComparison
        | Cohort
        | Regression
        | Exploratory
        | Mixed,
        Field(discriminator="kind"),
    ]

    @model_validator(mode="after")
    def distinct_inputs(self):
        if self.planning:
            self.planning.check(self.settings)
        correction = (
            isinstance(self.settings, (Factors, AdjustedCohorts)) and self.settings.plan.transport
        )
        if isinstance(self.settings, (WorkflowComparison, AdjustedCohorts)) and (
            not self.files
            or len(self.files) != (3 if correction else 2)
            or self.input == self.settings.plan.external
        ):
            raise ValueError("Use distinct pinned tables for a workflow comparison.")
        if (
            isinstance(self.settings, Workflow)
            and self.settings.screen
            and (not self.pythonCheck or self.template)
        ):
            raise ValueError("A coverage-based exploration requires a browser check on its input.")
        if self.template and not (
            isinstance(self.settings, WorkflowComparison)
            or (isinstance(self.settings, Workflow) and self.settings.sharedRows)
        ):
            raise ValueError("Templates require a pinned descriptive workflow.")
        if isinstance(self.settings, (Workflow, WorkflowComparison)) and self.settings.aliases:
            if not self.template:
                raise ValueError("Column replacements require a pinned workflow template.")
            plan = self.settings.plan
            sides = (
                {"A": plan.first, "B": plan.second}
                if isinstance(plan, ComparisonPlan)
                else {"A": plan}
            )
            for name in ("A", "B"):
                aliases = [a for a in self.settings.aliases if a.file == name]
                if not aliases:
                    continue
                if name not in sides:
                    raise ValueError("Unknown file in the column review.")
                columns = {x for step in sides[name].steps for x in (step.x, step.y)}
                if (
                    any(a.column not in columns for a in aliases)
                    or len({a.column for a in aliases}) != len(aliases)
                    or len({a.header for a in aliases}) != len(aliases)
                    or len({a.template for a in aliases}) != len(aliases)
                    or {a.template for a in aliases} & {a.header for a in aliases}
                ):
                    raise ValueError("Check the reviewed workflow columns.")
        check = self.pythonCheck
        comparison = isinstance(self.settings, WorkflowComparison)
        if check and (
            not self.files
            or check.fileVersion != self.files[0].number
            or check.input != self.input
            or check.output != self.output
            or check.secondInput != (self.settings.plan.external if comparison else None)
            or check.secondFileVersion != (self.files[1].number if comparison else None)
        ):
            raise ValueError("The Python check must describe these exact inputs and result.")
        if (check and not comparison) or (
            isinstance(self.settings, Workflow) and self.settings.sharedRows
        ):
            if (
                not isinstance(self.settings, Workflow)
                or self.settings.checks
                or not self.settings.rowCoverage
                or not self.files
                or len(self.files) != 1
                or any(
                    step.operation == "followup" or step.missing != "common"
                    for step in self.settings.plan.steps
                )
            ):
                raise ValueError("These checks require a descriptive library workflow.")
        if correction and self.input == correction:
            raise ValueError("A test cohort must be independent.")
        if self.files and (
            (len(self.files) == 3) != bool(correction)
            or len({p.id for p in self.files}) != len(self.files)
        ):
            raise ValueError("Verify the number and identity of the input versions.")
        if (
            isinstance(self.settings, (Mixed, SurvivalValidation, Factors))
            and self.input == self.settings.plan.external
        ):
            raise ValueError("Validation requires a different cohort.")
        if isinstance(self.settings, Regression) and self.input in (
            self.settings.plan.external,
            self.settings.plan.transport,
        ):
            raise ValueError("Validation requires a different cohort.")
        return self
