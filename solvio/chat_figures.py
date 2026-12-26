"""Validated, inert chart data. Only the explicitly selected estimate enters chat."""

import json
from bisect import bisect_left, bisect_right
from itertools import combinations
from math import erfc, exp, fsum, isclose, lgamma, log, log1p, pi, sqrt
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .mixed import MixedFigure
from .trajectory import Trajectory

Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e100, le=1e100)]
Probability = Annotated[Number, Field(ge=0, le=1)]
Label = Annotated[str, Field(min_length=1, max_length=180, pattern=r"\S")]
Count = Annotated[int, Field(strict=True, ge=0, le=10000)]


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Gene(Data):
    name: Label
    effect: Number
    p: Probability
    adjusted: Probability


BinCount = Annotated[int, Field(strict=True, ge=0, le=50000)]
CellIndex = Annotated[int, Field(strict=True, ge=0, lt=96 * 48)]


class VolcanoOverview(Data):
    """Each nonselectable test is counted once on a 96 by 48 grid."""

    tested: Annotated[int, Field(strict=True, gt=128, le=50000)]
    extent: Annotated[float, Field(strict=True, allow_inf_nan=False, ge=1, le=1.15e100)]
    bins: list[tuple[CellIndex, BinCount, BinCount, BinCount]] = Field(
        min_length=1, max_length=96 * 48
    )

    @model_validator(mode="after")
    def validate_cells(self):
        seen = set()
        for cell, other, lower, higher in self.bins:
            if (
                cell in seen
                or not other + lower + higher
                or (lower and cell % 96 >= 48)
                or (higher and cell % 96 < 48)
            ):
                raise ValueError("Invalid volcano cell.")
            seen.add(cell)
        return self


class PathwayLibrary(Data):
    source: str = Field(pattern=r"^Reactome v[0-9]+$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    count: Annotated[int, Field(strict=True, ge=1, le=5000)]


class PathwayRow(Data):
    name: Annotated[Label, Field(pattern=r"^R-HSA-[0-9]+ · .+")]
    size: BinCount
    overlap: BinCount
    p: Probability
    q: Probability


class ExpressionPathways(Data):
    library: PathwayLibrary
    tested: BinCount
    totalHits: BinCount
    background: BinCount
    hits: BinCount
    rows: list[PathwayRow] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_counts(self):
        n, h = self.background, self.hits
        if not (
            0 < h < n <= self.tested
            and h <= self.totalHits <= self.tested - n + h
            and len({r.name for r in self.rows}) == len(self.rows) <= self.library.count
        ):
            raise ValueError("Inconsistent enrichment background.")

        def choose(a, b):
            return lgamma(a + 1) - lgamma(b + 1) - lgamma(a - b + 1)

        # Recheck the upper tail from saved margins. The full membership and
        # adjustment across all sets require replay with the original input.
        previous_p = previous_q = 0
        for rank, row in enumerate(self.rows, 1):
            k, m = row.overlap, row.size
            if not (1 <= k <= min(m, h) and m - k <= n - h):
                raise ValueError("Impossible pathway overlap.")
            p = fsum(
                exp(choose(m, i) + choose(n - m, h - i) - choose(n, h))
                for i in range(k, min(h, m) + 1)
            )
            if (
                not 0 < row.p <= row.q
                or not isclose(p, row.p, rel_tol=1e-7)
                or row.p < previous_p
                or row.q < previous_q
                or row.q > row.p * self.library.count / rank * (1 + 1e-10)
            ):
                raise ValueError("Check pathway probabilities and ranking.")
            previous_p, previous_q = row.p, row.q
        return self


class Volcano(Data):
    kind: Literal["volcano"]
    contrast: Label
    baseline: Label
    correction: Literal["BH", "Bonferroni"]
    alpha: Annotated[Probability, Field(gt=0)]
    minimum: Annotated[Number, Field(ge=0)]
    genes: list[Gene] = Field(min_length=1, max_length=2000)
    initial: Count
    overview: VolcanoOverview | None = None
    pathways: ExpressionPathways | None = None

    @model_validator(mode="after")
    def validate_genes(self):
        if (
            self.initial >= len(self.genes)
            or len(set(g.name for g in self.genes)) != len(self.genes)
            or any(
                g.adjusted > h.adjusted for g, h in zip(self.genes, self.genes[1:], strict=False)
            )
        ):
            raise ValueError("Invalid gene selection or order.")
        if self.overview:
            binned = sum(sum(cell[1:]) for cell in self.overview.bins)
            if (
                len(self.genes) not in (128, 129)
                or (len(self.genes) == 129 and self.initial != 128)
                or self.overview.tested != binned + len(self.genes)
                or any(abs(g.effect) > self.overview.extent for g in self.genes)
            ):
                raise ValueError("Invalid volcano overview.")
        if self.pathways:
            hits = sum(
                g.adjusted <= self.alpha and abs(g.effect) >= self.minimum and g.effect != 0
                for g in self.genes
            )
            if self.overview:
                hits += sum(lower + higher for _, _, lower, higher in self.overview.bins)
            tested = self.overview.tested if self.overview else len(self.genes)
            if self.pathways.tested != tested or self.pathways.totalHits != hits:
                raise ValueError("Enrichment counts differ from the expression result.")
        return self

    def pathway(self, index):
        data = self.pathways
        if not data:
            raise ValueError("No pathways saved.")
        row = data.rows[index]
        return {
            "label": row.name,
            "detail": (
                f"{self.contrast} vs {self.baseline} · {data.library.source} · "
                f"{data.background} of {data.tested} tested symbols mapped. "
                f"{data.hits} of {data.totalHits} hits mapped at {self.correction} adjusted p ≤ "
                f"{self.alpha:g} and |log₂ fold change| ≥ {self.minimum:g}, both directions pooled. "
                f"{row.overlap} hits among {row.size} matched pathway genes. "
                f"Upper-tail hypergeometric p {row.p:.6g}, BH adjusted p {row.q:.6g} "
                f"across {data.library.count} pathways. Exploratory overlap cannot establish activity."
            ),
        }

    def select(self, index):
        g = self.genes[index]
        return (
            g.name,
            f"{self.contrast} vs {self.baseline} · log2 fold change {g.effect}, raw p {g.p}, {self.correction} adjusted p {g.adjusted}",
        )


class Protein(Data):
    name: Label
    a: Count
    b: Count
    mean: Number
    effect: Number
    p: Probability
    adjusted: Probability


MatrixCount = Annotated[int, Field(strict=True, ge=0, le=50000)]


CHROMOSOME_LENGTHS = json.loads(Path(__file__).with_name("chromosome_lengths.json").read_text())


class Variant(Data):
    name: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,80}$")
    chr: int = Field(strict=True, ge=1, le=24)
    bp: int = Field(strict=True, ge=1, le=250_000_000)
    p: Probability = Field(ge=1e-300)
    rank: int = Field(strict=True, ge=1, le=2_000_000)
    ea: str = Field(pattern=r"^[ACGT]{0,20}$")
    other: str = Field(pattern=r"^[ACGT]{0,20}$")
    effect: Number | None
    n: int | None = Field(strict=True, gt=0, le=2**53 - 1)


class Association(Data):
    kind: Literal["association"]
    regional: bool = Field(default=False, strict=True)
    build: Literal["GRCh37", "GRCh38"]
    measure: Literal["beta", "OR", "none"]
    total: int = Field(strict=True, ge=2, le=2_000_000)
    tested: int = Field(strict=True, ge=2, le=2_000_000)
    initial: Count
    variants: list[Variant] = Field(min_length=2, max_length=600)

    @model_validator(mode="after")
    def validate_variants(self):
        if not 2 <= self.tested <= self.total or self.initial >= len(self.variants):
            raise ValueError("Invalid test count or selection.")
        if self.tested <= 600:
            ranks = set(range(1, self.tested + 1))
        else:
            # Same half-up rounding and inclusive end ranks as the browser.
            ranks = set(range(1, 51)) | {
                51 + (i * (self.tested - 51) + 274) // 548 for i in range(549)
            }
            ranks.add(self.variants[self.initial].rank)
        if [v.rank for v in self.variants] != sorted(ranks):
            raise ValueError("Invalid association ranks.")
        previous = 0
        loci = set()
        names = set()
        for v in self.variants:
            locus = (v.chr, v.bp, *sorted([v.ea, v.other]))
            if (
                v.bp > CHROMOSOME_LENGTHS[self.build][v.chr - 1]
                or v.p < previous
                or locus in loci
                or v.name.lower() in names
                or bool(v.ea) != bool(v.other)
                or (v.ea and v.ea == v.other)
                or (self.measure != "none" and not v.ea)
                or (
                    v.effect is not None
                    and (self.measure == "none" or (self.measure == "OR" and v.effect <= 0))
                )
            ):
                raise ValueError("Check association order, alleles and estimates.")
            previous = v.p
            loci.add(locus)
            names.add(v.name.lower())
        return self

    def select(self, index):
        v = self.variants[index]
        chrom = {23: "X", 24: "Y"}.get(v.chr, str(v.chr))
        details = [
            f"{self.build} · {chrom}:{v.bp}",
            f"p {v.p}",
            f"rank {v.rank} of {self.tested}",
            f"effect allele {v.ea} vs {v.other}" if v.ea else "alleles unavailable",
            f"{self.measure} {v.effect}" if v.effect is not None else "estimate unavailable",
            f"n {v.n}" if v.n else "n unavailable",
        ]
        if self.regional:
            details.append("regional extract only")
        return v.name, " · ".join(details)


class SampleQC(Data):
    group: Literal["A", "B"]
    observed: MatrixCount
    quartiles: tuple[Number, Number, Number] | None


class ProteinInput(Data):
    input: str = Field(pattern=r"^[0-9a-f]{64}$")
    id: Count
    groups: list[Literal["A", "B", "-"]] = Field(min_length=5, max_length=100)
    selected: MatrixCount


class Proteomics(Data):
    recheck: ProteinInput | None = Field(default=None, exclude_if=lambda v: v is None)
    kind: Literal["proteomics"]
    total: MatrixCount
    tested: MatrixCount
    initial: Count
    qc: list[SampleQC] = Field(min_length=4, max_length=99)
    proteins: list[Protein] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_plot(self):
        if (
            self.initial >= len(self.proteins)
            or len(self.proteins) != min(self.tested, 500)
            or self.tested > self.total
            or len({p.name for p in self.proteins}) != len(self.proteins)
        ):
            raise ValueError("Invalid protein selection.")
        for q in self.qc:
            if (
                q.observed > self.total
                or bool(q.observed) != bool(q.quartiles)
                or (q.quartiles and list(q.quartiles) != sorted(q.quartiles))
            ):
                raise ValueError("Check sample coverage and quartiles.")
        if r := self.recheck:
            if (
                r.id >= len(r.groups)
                or r.groups[r.id] != "-"
                or [g for g in r.groups if g != "-"] != [q.group for q in self.qc]
                or r.selected >= self.tested
                or self.initial != min(499, r.selected)
            ):
                raise ValueError("Protein input differs from the plotted groups.")
        a = sum(q.group == "A" for q in self.qc)
        b = len(self.qc) - a
        raw = adjusted = 0
        for p in self.proteins:
            if (
                not (2 <= p.a <= a and 2 <= p.b <= b)
                or p.p < raw
                or p.adjusted < adjusted
                or p.adjusted + 1e-14 < p.p
            ):
                raise ValueError("Invalid protein counts or probabilities.")
            raw, adjusted = p.p, p.adjusted
        for group, observed in (
            ("A", sum(p.a for p in self.proteins)),
            ("B", sum(p.b for p in self.proteins)),
        ):
            if observed > sum(q.observed for q in self.qc if q.group == group):
                raise ValueError("Sample totals cannot support observed protein counts.")
        return self

    def select(self, index):
        p = self.proteins[index]
        return p.name, (
            f"Mean log2 intensity B minus A {p.effect}, mean of group means {p.mean}, "
            f"observed A/B {p.a}/{p.b}, Welch p {p.p}, BH adjusted p {p.adjusted}"
        )


class Study(Data):
    study: Label
    size: int | None = Field(strict=True, gt=0, le=2**53 - 1)
    values: tuple[Number, Number, Number]


class Forest(Data):
    kind: Literal["forest"]
    outcome: Label
    comparison: Label
    measure: Literal["RR", "OR", "HR", "MD", "SMD"]
    units: str = Field(max_length=80)
    level: Literal["90", "95", "99"]
    total: int = Field(strict=True, le=100, gt=0)
    studies: list[Study] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_intervals(self):
        if len(self.studies) > self.total:
            raise ValueError
        for study in self.studies:
            point, lo, hi = study.values
            if (
                not lo <= point <= hi
                or lo == hi
                or (self.measure in {"RR", "OR", "HR"} and lo <= 0)
            ):
                raise ValueError("Invalid study interval.")
        return self

    def select(self, index):
        study = self.studies[index]
        point, lo, hi = study.values
        n = f", n={study.size}" if study.size else ""
        units = f" {self.units}" if self.units else ""
        return study.study, f"{self.measure} {point}{units}, {self.level}% CI {lo} to {hi}{n}"


class Incidence(Data):
    competing: Count
    target: Probability
    other: Probability


class Step(Data):
    incidence: Incidence | None = None
    time: Annotated[Number, Field(ge=0)]
    risk: MatrixCount
    events: MatrixCount
    censored: MatrixCount
    survival: Probability
    lower: Probability | None
    upper: Probability | None


class Curve(Data):
    name: Label
    n: MatrixCount
    events: MatrixCount
    median: Number | None
    steps: list[Step] = Field(min_length=1, max_length=1200)

    @model_validator(mode="after")
    def validate_steps(self):
        risk, time, survival = self.n, -1, 1
        target = other = var_s = var_f = cov = 0.0
        aj = self.steps[0].incidence is not None
        if aj and self.median is not None:
            raise ValueError("Incidence has no survival median.")
        for step in self.steps:
            removed = (
                step.events + step.censored + (step.incidence.competing if step.incidence else 0)
            )
            if (
                (step.incidence is not None) != aj
                or step.time <= time
                or step.risk != risk
                or not 0 < removed <= risk
                or step.survival > survival
            ):
                raise ValueError("Invalid risk set.")
            if (step.lower is None) != (step.upper is None) or (
                step.lower is not None and not step.lower <= step.upper
            ):
                raise ValueError("Invalid survival interval.")
            if step.incidence:
                a = step.events / risk
                q = (risk - step.events - step.incidence.competing) / risk
                target += survival * a
                other += survival * step.incidence.competing / risk
                w = survival**2 / risk
                var_f = max(0.0, var_f + 2 * a * cov + a * a * var_s + w * a * (1 - a))
                cov = q * (cov + a * var_s) - w * q * a
                var_s = q * q * var_s + w * q * (1 - q)
                half = 1.959963984540054 * sqrt(var_f)
                if (
                    not isclose(target, step.incidence.target, abs_tol=1e-10)
                    or not isclose(other, step.incidence.other, abs_tol=1e-10)
                    or not isclose(survival * q, step.survival, abs_tol=1e-10)
                    or (step.lower is None) != (half == 0)
                    or half
                    and (
                        not isclose(step.lower, max(0, target - half), abs_tol=1e-10)
                        or not isclose(step.upper, min(1, target + half), abs_tol=1e-10)
                    )
                ):
                    raise ValueError("Cumulative incidence differs from risk sets.")
            time, survival = step.time, step.survival
            risk -= removed
        if risk or sum(step.events for step in self.steps) != self.events:
            raise ValueError("Invalid event totals.")
        return self

    def point(self, time):
        """Pre-time risk set and post-time estimate, bounded to observed follow-up."""
        i = bisect_left(self.steps, time, key=lambda step: step.time)
        if i == len(self.steps):
            return None
        row = self.steps[i]
        step = row if row.time == time else self.steps[i - 1] if i else None
        if row.incidence:
            probability = step.incidence.target if step else 0
        else:
            probability = step.survival if step else 1
        return row, step, probability

    def describe(self, time):
        point = self.point(time)
        if not point:
            return f"{self.name} beyond follow-up"
        row, step, prob = point
        exact = row.time == time
        if row.incidence:
            target = step.incidence.target if step else 0
            other = step.incidence.other if step else 0
            return f"{self.name} at risk {row.risk}, cumulative incidence {target:.6g}, competing incidence {other:.6g}"
        interval = (
            f"{step.lower} to {step.upper}" if step and step.lower is not None else "unavailable"
        )
        return f"{self.name} at risk {row.risk}, events {row.events if exact else 0}, censored {row.censored if exact else 0}, survival {prob} (95% CI {interval})"


class CurveChecks(Data):
    predictors: list[Label] = Field(max_length=6)
    seed: Literal[1729]
    attempted: Literal[0, 500]
    valid: Count
    through: Number | None
    radius: Probability | None
    reduced: list[Annotated[list[Probability], Field(min_length=1, max_length=1200)]] | None = (
        Field(default=None, min_length=2, max_length=4)
    )
    sensitivityError: (
        Literal[
            "The cohort-only sensitivity fit was unstable.",
            "The cohort-only sensitivity check requires multiple cohorts and a baseline predictor.",
        ]
        | None
    ) = None
    reason: (
        Literal[
            "No shared target-event window with at least ten at risk per cohort.",
            "Bootstrap exceeds the browser work limit. The original model and sensitivity results remain available.",
            "Fewer than 90% of draws retained follow-up, target events and a stable fit.",
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def check_fit(self):
        usable = self.valid >= 450
        if (
            len(set(self.predictors)) != len(self.predictors)
            or (self.reduced is not None and not self.predictors)
            or self.valid > self.attempted
            or usable != (self.radius is not None)
            or usable != (self.through is not None)
            or usable == (self.reason is not None)
            or (self.reason is not None and self.reason.startswith("Fewer") != bool(self.attempted))
            or (self.reduced is None) == (self.sensitivityError is None)
        ):
            raise ValueError("Inconsistent bootstrap or sensitivity result.")
        return self


class StandardizedIncidence(Data):
    checks: CurveChecks | None = None
    times: list[Number] = Field(min_length=1, max_length=1200)
    values: list[Annotated[list[Probability], Field(min_length=1, max_length=1200)]] = Field(
        min_length=1, max_length=4
    )

    def uncertainty(self, i, time):
        b = self.checks
        if not b:
            return ""
        text = ""
        value = self.at(i, time)
        if b.through is not None and self.times[0] <= time <= b.through:
            text += f", simultaneous 95% band {max(0, value - b.radius):.2%} to {min(1, value + b.radius):.2%}"
        else:
            text += ", no bootstrap band at this time"
        if b.reduced:
            j = bisect_right(self.times, time)
            reduced = b.reduced[i][j - 1] if j else 0
            text += f", cohort-only {reduced:.2%}, adjustment shift {100 * (value - reduced):+.2f} percentage points"
        return text

    def at(self, i, time):
        idx = bisect_right(self.times, time)
        return self.values[i][idx - 1] if idx else 0.0


def chi_probability(value, df):
    """Upper tail for the small integer df used by fitted survival models."""
    x = value / 2
    odd = df % 2
    tail = erfc(sqrt(x)) if odd else exp(-x)
    for j in range(1 if odd else 2, df, 2):
        tail += x ** (j / 2) * exp(-x - lgamma(j / 2 + 1))
    return min(1.0, tail)


class HazardTerm(Data):
    name: Annotated[str, Field(min_length=1, max_length=400, pattern=r"\S")]
    estimate: Number
    se: Annotated[Number, Field(gt=0)]
    hr: Annotated[Number, Field(gt=0)]
    lower: Annotated[Number, Field(gt=0)]
    upper: Annotated[Number, Field(gt=0)]
    p: Probability

    @model_validator(mode="after")
    def check(self):
        z = abs(self.estimate) / self.se
        if (
            not self.lower < self.hr < self.upper
            or not isclose(log(self.hr), self.estimate, abs_tol=1e-10)
            or not isclose(
                log(self.lower), self.estimate - 1.959963984540054 * self.se, abs_tol=1e-10
            )
            or not isclose(
                log(self.upper), self.estimate + 1.959963984540054 * self.se, abs_tol=1e-10
            )
            or not isclose(self.p, erfc(z / sqrt(2)), abs_tol=1e-9)
        ):
            raise ValueError(
                "Hazard ratio, interval or Wald test disagrees with the log coefficient and standard error."
            )
        return self


class PHScore(Data):
    statistic: Annotated[Number, Field(ge=0)]
    df: Annotated[int, Field(strict=True, ge=1, le=6)]
    p: Probability


class HazardSummary(Data):
    model: Literal["cox", "gray", "target", "other"]
    terms: list[HazardTerm] = Field(min_length=1, max_length=6)
    ph: list[PHScore | None] | None = Field(default=None, max_length=14)

    @model_validator(mode="after")
    def check(self):
        k = len(self.terms)
        if self.model == "gray":
            if self.ph is not None:
                raise ValueError("Unexpected Cox checks for Fine–Gray.")
        elif not self.ph or len(self.ph) not in (k + 1, 2 * (k + 1)):
            raise ValueError("Missing model diagnostics.")
        for i, test in enumerate(self.ph or []):
            if test and (
                test.df != (1 if i % (k + 1) else k)
                or not isclose(test.p, chi_probability(test.statistic, test.df), abs_tol=1e-9)
            ):
                raise ValueError("Inconsistent proportional hazards score test.")
        return self


class Survival(Data):
    hazards: list[HazardSummary] | None = Field(default=None, min_length=1, max_length=3)
    adjusted: StandardizedIncidence | None = None
    competing: Label | None = None
    kind: Literal["survival"]
    endpoint: Label
    origin: Label
    unit: Literal["hours", "days", "weeks", "months", "years"]
    initial: Annotated[Number, Field(ge=0)]
    curves: list[Curve] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def validate_followup(self):
        models = [h.model for h in self.hazards or []]
        if len(set(models)) != len(models) or any(
            (m == "cox") == bool(self.competing) for m in models
        ):
            raise ValueError("Model type differs from the saved endpoint.")
        if a := self.adjusted:
            targets = sorted({s.time for c in self.curves for s in c.steps if s.events})
            if not self.competing or a.times != targets or len(a.values) != len(self.curves):
                raise ValueError("Standardized estimates need every target event time.")
            for curve, values in zip(self.curves, a.values, strict=True):
                if (
                    not curve.events
                    or len(values) != bisect_right(targets, curve.steps[-1].time)
                    or values != sorted(values)
                ):
                    raise ValueError("Invalid standardized incidence curve.")
            if b := a.checks:
                end = min(
                    max((s.time for s in c.steps if s.risk >= 10), default=-1) for c in self.curves
                )
                if b.through is not None and (end <= 0 or b.through != end or end < targets[0]):
                    raise ValueError("Invalid bootstrap horizon.")
                if b.reduced and (
                    len(b.reduced) != len(self.curves)
                    or any(
                        len(v) != len(u) or v != sorted(v)
                        for v, u in zip(b.reduced, a.values, strict=True)
                    )
                ):
                    raise ValueError("Invalid sensitivity curves.")
        if any(bool(c.steps[0].incidence) != bool(self.competing) for c in self.curves):
            raise ValueError("Inconsistent competing event labels.")
        end = max(c.steps[-1].time for c in self.curves)
        if end <= 0 or self.initial > end or sum(len(c.steps) for c in self.curves) > 1200:
            raise ValueError("Invalid follow-up.")
        return self

    def select(self, index):
        times = {s.time for c in self.curves for s in c.steps}
        time = sorted(times | {0.0, self.initial})[index]
        details = []
        for i, curve in enumerate(self.curves):
            text = curve.describe(time)
            if self.adjusted and time <= curve.steps[-1].time:
                text += f", standardized target incidence {self.adjusted.at(i, time):.6g}"
                text += self.adjusted.uncertainty(i, time)
            details.append(text)
        return f"{int(time) if time.is_integer() else time} {self.unit}", " · ".join(details)


class CoverageStep(Data):
    measure: Annotated[str, Field(min_length=1, max_length=400, pattern=r"\S")]
    observed: Count


class CoverageSeries(Data):
    version: Annotated[str, Field(pattern=r"^(v[1-9][0-9]?|This run)$")]
    total: Annotated[Count, Field(ge=1)]
    synthetic: Annotated[bool, Field(strict=True)]
    steps: list[CoverageStep] = Field(min_length=2, max_length=4)


class CoverageFigure(Data):
    kind: Literal["coverage"]
    missing: Literal["blank", "common"]
    series: tuple[CoverageSeries, CoverageSeries]

    @model_validator(mode="after")
    def check_steps(self):
        a, b = self.series
        if (
            a.version == b.version
            or a.version == "This run"
            or len(a.steps) != len(b.steps)
            or any(step.observed > s.total for s in self.series for step in s.steps)
        ):
            raise ValueError("Invalid coverage comparison.")
        return self

    def select(self, index):
        step, run = divmod(index, 2)
        s = self.series[run]
        point = s.steps[step]
        prefix = "Synthetic · " if s.synthetic else ""
        return f"Step {step + 1} · {s.version}", (
            f"{prefix}{point.measure} · {point.observed}/{s.total} observed · "
            f"{s.total - point.observed} missing"
        )


class MissingPairs(Data):
    missingBaseline: Count
    missingFollowup: Count
    missingBoth: Count


class BootstrapFigure(Data):
    kind: Literal["bootstrap"]
    statistic: Literal["Mean", "Median", "Mean paired change"]
    measure: Annotated[str, Field(min_length=1, max_length=360, pattern=r"\S")]
    unit: Annotated[str, Field(min_length=1, max_length=50, pattern=r"\S")]
    engine: Literal["pyodide", "podman", "docker"]
    seed: Annotated[int, Field(strict=True, ge=0, le=4294967295)]
    missing: Literal["common", "blank"]
    included: Annotated[int, Field(strict=True, ge=2, le=2000)]
    excluded: Count
    pairMissing: MissingPairs | None = None
    estimate: Number
    interval95: tuple[Number, Number] | None

    @model_validator(mode="after")
    def check_result(self):
        if self.included + self.excluded > 10000:
            raise ValueError("Invalid bootstrap row counts.")
        p = self.pairMissing
        if p and (
            self.statistic != "Mean paired change"
            or p.missingBaseline + p.missingFollowup + p.missingBoth != self.excluded
        ):
            raise ValueError("Missing visit counts disagree with the paired change result.")
        # Percentile intervals need not contain the point estimate.
        if self.interval95 and self.interval95[0] >= self.interval95[1]:
            raise ValueError("Use null for a collapsed interval.")
        return self

    def select(self, index):
        if index == 0:
            bounds = " to ".join(map(str, self.interval95)) if self.interval95 else "collapsed"
            return "Estimate and interval", (
                f"{self.statistic} · {self.measure} · {self.estimate} {self.unit} · "
                f"95% percentile bootstrap interval {bounds}"
            )
        if index == 1:
            rule = "Blanks only" if self.missing == "blank" else "Blanks, NA, N/A, NULL"
            return "Sample and method", (
                f"{self.included} complete · {self.excluded} excluded · {rule} · "
                f"2,000 resamples · seed {self.seed} · {self.engine}"
            )
        if index == 2 and (p := self.pairMissing):
            return "Missing pairs", (
                f"{self.measure} · {self.included} of {self.included + self.excluded} complete pairs · "
                f"{p.missingBaseline} missing baseline only · "
                f"{p.missingFollowup} missing follow-up only · {p.missingBoth} missing both · "
                "Change describes complete pairs only. Reasons for missing visits are unknown."
            )
        raise IndexError


class BoxStats(Data):
    min: Number
    q1: Number
    median: Number
    q3: Number
    max: Number


class FollowupGroup(Data):
    count: MatrixCount
    observed: MatrixCount
    statistics: BoxStats | None


def validate_box_groups(groups: list[FollowupGroup], limit=10000):
    if sum(g.count for g in groups) > limit or not any(g.observed for g in groups):
        raise ValueError("Invalid box plot totals.")
    for group in groups:
        stats = group.statistics
        if (
            not group.count
            or group.observed > group.count
            or bool(group.observed) != (stats is not None)
        ):
            raise ValueError("Inconsistent group counts.")
        if stats and not stats.min <= stats.q1 <= stats.median <= stats.q3 <= stats.max:
            raise ValueError("Invalid box plot statistics.")


class NamedGroup(FollowupGroup):
    value: Label | None


class WelchCheck(Data):
    means: tuple[Number, Number]
    sd: tuple[Number, Number]
    lower: Number
    upper: Number

    def check(self, groups):
        if len(groups) != 2 or min(self.sd) <= 0 or min(g.observed for g in groups) < 2:
            raise ValueError("Invalid Welch samples.")
        if any(
            not g.statistics.min <= m <= g.statistics.max
            for g, m in zip(groups, self.means, strict=True)
        ):
            raise ValueError("Group means outside observed values.")
        n, k = (g.observed for g in groups)
        a, b = self.sd[0] ** 2 / n, self.sd[1] ** 2 / k
        if not a or not b:
            raise ValueError("Invalid group variances.")
        df = 1 / ((a / (a + b)) ** 2 / (n - 1) + (b / (a + b)) ** 2 / (k - 1))
        d = self.means[1] - self.means[0]
        if not isclose(self.upper - d, d - self.lower, rel_tol=1e-6) or not check_t_interval(
            (self.upper - self.lower) / (2 * sqrt(a + b)), df
        ):
            raise ValueError("Invalid Welch bounds.")


class GroupedFigure(Data):
    welch: WelchCheck | None = None
    kind: Literal["grouped"]
    measure: Label
    groupBy: Label
    missingRule: Literal["blank", "common"]
    groups: list[NamedGroup] = Field(min_length=2, max_length=13)

    @model_validator(mode="after")
    def validate_groups(self):
        validate_box_groups(self.groups, limit=50000)
        if self.welch:
            self.welch.check([g for g in self.groups if g.value is not None])
        labels = {group.value for group in self.groups}
        if len(labels) != len(self.groups) or not 2 <= len(labels - {None}) <= 12:
            raise ValueError("Expected two to twelve distinct group labels.")
        return self

    def select(self, index):
        group = self.groups[index]
        label = f"“{group.value}”" if group.value is not None else "Missing label"
        detail = f"{self.measure} · {group.observed} of {group.count} values available"
        stats = group.statistics
        if stats:
            detail += f" · median {stats.median} · Q1–Q3 {stats.q1} to {stats.q3} · range {stats.min} to {stats.max}"
        else:
            detail += " · no estimate"
        return label, detail


class FollowupFigure(Data):
    kind: Literal["followup"]
    baseline: Label
    followup: Label
    missingRule: Literal["blank", "common"]
    groups: list[FollowupGroup] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_groups(self):
        validate_box_groups(self.groups)
        return self

    def select(self, index):
        group = self.groups[index]
        stats = group.statistics
        label = ("Follow-up recorded", "Follow-up missing")[index]
        detail = f"{self.baseline} · {group.observed} of {group.count} baseline values available"
        if stats:
            detail += f" · median {stats.median} · Q1–Q3 {stats.q1} to {stats.q3} · range {stats.min} to {stats.max}"
        else:
            detail += " · no baseline estimate"
        return label, detail


class ExploreSeries(Data):
    kind: Literal["exploration"]
    method: Literal["profile", "groups", "curve"]
    labels: list[Label] = Field(min_length=1, max_length=30)
    levels: list[Label] = Field(max_length=8)
    n: Annotated[int, Field(strict=True, ge=1, le=10000)]
    series: list[Annotated[list[Number], Field(min_length=2, max_length=8)]] = Field(
        min_length=1, max_length=30
    )
    metrics: list[Annotated[list[Number], Field(min_length=4, max_length=10)]] = Field(
        max_length=28
    )

    @model_validator(mode="after")
    def consistent(self):
        if len(set(self.labels)) != len(self.labels) or len(set(self.levels)) != len(self.levels):
            raise ValueError("Ambiguous labels")
        if any(not s[0].is_integer() or not 0 <= s[0] <= self.n for s in self.series):
            raise ValueError("Invalid counts")
        k = len(self.series)
        if self.method == "profile":
            if self.levels or self.metrics or len(self.labels) != k:
                raise ValueError("Invalid profile")
            for s in self.series:
                if (
                    len(s) not in (2, 8)
                    or not s[1].is_integer()
                    or not int(s[0] > 0) <= s[1] <= s[0]
                ):
                    raise ValueError("Invalid distinct values")
                if len(s) == 8 and (
                    not s[0]
                    or s[2:7] != sorted(s[2:7])
                    or not s[7].is_integer()
                    or not 0 <= s[7] <= s[0]
                ):
                    raise ValueError("Invalid profile distribution")
            return self
        if (
            len(self.labels) != 2
            or any(len(s) != 5 for s in self.series)
            or sum(s[0] for s in self.series) != self.n
        ):
            raise ValueError("Invalid coverage")
        if self.method == "groups":
            if k < 2 or len(self.levels) != k or len(self.metrics) != k * (k - 1) // 2:
                raise ValueError("Invalid group count")
            if any(n < 2 or sd <= 0 or not lo <= m <= hi for n, m, lo, hi, sd in self.series):
                raise ValueError("Invalid mean")
            for (a, b), stats in zip(combinations(self.series, 2), self.metrics, strict=True):
                d, lo, hi, p = stats
                if (
                    not 0 <= p <= 1
                    or not lo <= d <= hi
                    or not isclose(d, a[1] - b[1], abs_tol=1e-10)
                ):
                    raise ValueError("Invalid contrast")
        else:
            if (
                self.levels
                or self.n < 12
                or k != min(10, self.n // 3)
                or len(self.metrics) != 1
                or len(self.metrics[0]) != 10
            ):
                raise ValueError("Invalid curve")
            m = self.metrics[0]
            if (
                not m[8] < m[0] < m[9]
                or m[2] <= 0
                or min(m[6:8]) < 0
                or any(s[0] < 3 for s in self.series)
            ):
                raise ValueError("Invalid range")
        return self

    def select(self, index):
        if self.method == "groups" and index >= len(self.series):
            pair = index - len(self.series)
            left, right = list(combinations(self.levels, 2))[pair]
            delta, low, high, _ = self.metrics[pair]
            adjusted = 0.0
            for rank, k in enumerate(
                sorted(range(len(self.metrics)), key=lambda i: self.metrics[i][3])
            ):
                adjusted = max(adjusted, (len(self.metrics) - rank) * self.metrics[k][3])
                if k == pair:
                    break
            return f"{left} − {right}", (
                f"{self.labels[0]} mean difference {delta:.6g} (individual 95% CI {low:.6g} to {high:.6g})"
                f" · Holm p = {min(1, adjusted):.6g}"
            )
        s = self.series[index]
        if self.method == "profile":
            stats = f"{s[0]:g} observed, {self.n - s[0]:g} missing, {s[1]:g} distinct"
            if len(s) == 8:
                stats += f" · median {s[4]:.6g}, quartiles {s[3]:.6g} and {s[5]:.6g}, {s[7]:g} outside fences"
            return self.labels[index], stats
        if self.method == "groups":
            return (
                self.levels[index],
                f"{self.labels[0]} mean {s[1]:.6g} (95% CI {s[2]:.6g} to {s[3]:.6g}), SD {s[4]:.6g}, n={s[0]:g}",
            )
        return (
            f"Bin {index + 1}",
            f"n={s[0]:g} · {self.labels[1]} mean {s[1]:.6g}, {self.labels[0]} mean {s[2]:.6g}, mean residuals (line {s[3]:.6g}, quadratic {s[4]:.6g})",
        )


class ExplorationChecks(Data):
    profile: ExploreSeries
    rule: Literal["fences", "influence"]
    omitted: Count
    refit: ExploreSeries | None = None


class ExploreFigure(ExploreSeries):
    pythonJob: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None
    investigation: ExplorationChecks | None = None

    @model_validator(mode="after")
    def check_investigation(self):
        if not (check := self.investigation):
            return self
        profile = check.profile
        if (
            self.pythonJob
            or self.method == "profile"
            or profile.method != "profile"
            or not set(self.labels) <= set(profile.labels)
            or not 1 <= check.omitted <= self.n
            or (check.rule == "influence" and check.omitted != 1)
        ):
            raise ValueError("Invalid exploratory design")
        y, x = (profile.series[profile.labels.index(label)] for label in self.labels)
        if (
            len(y) != 8
            or (self.method == "curve" and len(x) != 8)
            or not y[0] + x[0] - profile.n <= self.n <= min(x[0], y[0])
            or (self.method == "groups" and x[1] != len(self.levels))
        ):
            raise ValueError("Profile and complete rows disagree")
        if (other := check.refit) and (
            other.n != self.n - check.omitted
            or other.labels != self.labels
            or other.levels != self.levels
            or other.method != self.method
            or (
                self.method == "groups"
                and any(a[0] < b[0] for a, b in zip(self.series, other.series, strict=True))
            )
        ):
            raise ValueError("Invalid sensitivity fit")
        return self

    def select(self, index):
        label, detail = super().select(index)
        # Only group indices have identical meaning after exclusions.
        if self.method == "groups" and self.investigation and self.investigation.refit:
            _, estimate = self.investigation.refit.select(index)
            detail += f" · Sensitivity refit · {estimate}"
        return label, detail


class EffectInterval(Data):
    lower: Number
    estimate: Number
    upper: Number

    @model_validator(mode="after")
    def ordered(self):
        if not self.lower <= self.estimate <= self.upper:
            raise ValueError("Invalid coefficient interval.")
        return self


class RegressionInterval(EffectInterval):
    label: Label


class AdjustmentCandidate(Data):
    name: Label
    exposureR: Annotated[Number, Field(ge=-1, le=1)]
    outcomeR: Annotated[Number, Field(ge=-1, le=1)]
    omitted: EffectInterval


class PatternTest(EffectInterval):
    p: Probability
    holm: Probability


class ConditionalEffect(EffectInterval):
    at: Number
    count: Count | None = None
    level: Label | None = None


class WithheldCheck(Data):
    target: Annotated[int, Field(strict=True, ge=0, le=4)]
    reason: Literal["binary", "variation", "sparse", "overlap", "unstable"]


class TestedCheck(Data):
    target: Annotated[int, Field(strict=True, ge=0, le=4)]
    test: PatternTest
    points: list[ConditionalEffect] = Field(min_length=2, max_length=2)
    deletion: PatternTest | None = None


Loss = Annotated[Number, Field(ge=0)]


class ValidationFold(Data):
    n: Count
    base: Loss
    joint: Loss
    omitted: list[Loss] = Field(min_length=1, max_length=5)


class HeldOut(Data):
    folds: list[ValidationFold] = Field(min_length=5, max_length=5)


class JointTerm(PatternTest):
    target: Annotated[int, Field(strict=True, ge=0, le=4)]


class UnavailableFit(Data):
    reason: Literal["support", "unstable"]


class JointFit(Data):
    terms: list[JointTerm] = Field(min_length=1, max_length=5)
    validation: HeldOut | UnavailableFit


class ModelComparison(Data):
    refinement: JointFit | UnavailableFit | None = None
    checks: list[WithheldCheck | TestedCheck] | None = Field(
        default=None, min_length=1, max_length=5
    )
    available: Count
    deltaAic: list[Number] = Field(min_length=2, max_length=6)
    candidates: list[AdjustmentCandidate] = Field(min_length=1, max_length=4)

    def pattern_mode(self):
        if not self.checks:
            return None
        targets = [c.target for c in self.checks]
        interactions = list(range(1, len(self.candidates) + 1))
        if targets == [0]:
            return "curvature"
        if targets == interactions:
            return "interactions"
        if targets == [0, *interactions]:
            return "both"
        raise ValueError("Incomplete or duplicated family of checks.")

    def validate_checks(self, n, events):
        if not self.pattern_mode():
            if self.refinement:
                raise ValueError("Missing planned checks.")
            return
        tested = [c for c in self.checks if isinstance(c, TestedCheck)]
        for c in tested:
            if (
                n < 30
                or (c.deletion and n < 31)
                or (events is not None and min(events, n - events) < 5 * (len(self.candidates) + 2))
            ):
                raise ValueError("Insufficient observations for these checks.")
            a, b = c.points
            if any(pt.count is not None or pt.level is not None for pt in c.points):
                if not (
                    c.target
                    and (a.at, b.at) == (0, 1)
                    and a.level
                    and b.level
                    and a.level != b.level
                    and min(a.count or 0, b.count or 0) >= 10
                    and a.count + b.count == n
                ):
                    raise ValueError("Invalid subgroup comparison.")
            change = c.test.estimate * (b.at - a.at) * (1 if c.target else 2)
            if b.at <= a.at or not isclose(
                b.estimate - a.estimate, change, rel_tol=1e-6, abs_tol=1e-7
            ):
                raise ValueError("Inconsistent conditional effects.")
        families = [[c.test for c in tested], [c.deletion for c in tested if c.deletion]]
        if isinstance(self.refinement, JointFit):
            joint = self.refinement
            expected = [
                c.target
                for c in self.checks
                if not (isinstance(c, WithheldCheck) and c.reason == "binary" and c.target == 0)
            ]
            slopes = 1 + len(self.candidates) + len(expected)
            minimum = max(30, 5 * (slopes + 1))
            if (
                [t.target for t in joint.terms] != expected
                or n < minimum
                or any(
                    isinstance(c, WithheldCheck) and c.reason not in ("unstable", "binary")
                    for c in self.checks
                )
                or (events is not None and min(events, n - events) < 5 * slopes)
            ):
                raise ValueError("Invalid joint model.")
            families.append(joint.terms)
            if isinstance(joint.validation, HeldOut):
                for i, fold in enumerate(joint.validation.folds):
                    if (
                        fold.n != (n + 4 - i) // 5
                        or n - fold.n < minimum
                        or len(fold.omitted) != len(expected)
                        or (len(expected) == 1 and fold.omitted[0] != fold.base)
                        or (events is not None and max(fold.base, fold.joint, *fold.omitted) > 1)
                    ):
                        raise ValueError("Invalid held-out errors or fold sizes.")
        for tests in families:
            adjusted = 0
            for i, t in enumerate(sorted(tests, key=lambda t: t.p)):
                adjusted = min(1, max(adjusted, t.p * (len(self.checks) - i)))
                if not isclose(t.holm, adjusted, rel_tol=1e-8):
                    raise ValueError("Incorrect multiplicity adjustment.")


class Odds(Data):
    events: Annotated[int, Field(strict=True, ge=2)]
    eventIndex: Annotated[int, Field(strict=True, ge=0, le=1)]


class PredictorShift(Data):
    name: Label
    level: Label | None = None
    train: Number
    test: Number
    shift: Number
    beyond: Count


class RangeScores(Data):
    inside: Loss
    outside: Loss


class ExternalValidation(Data):
    trainingTotal: Count
    n: Count
    total: Count
    idsChecked: Annotated[bool, Field(strict=True)]
    trainMean: Number
    observed: Number
    predicted: Number
    shifts: list[PredictorShift] = Field(min_length=1, max_length=5)
    outside: Count
    constant: Loss
    additive: Loss
    score: Loss
    omitted: list[Loss] = Field(max_length=5)
    gain: Number
    margin: Loss
    ranges: RangeScores | None = None

    def check(self, f):
        joint = f.comparison and f.comparison.refinement
        terms = len(joint.terms) if isinstance(joint, JointFit) else 0
        if (
            f.pythonJob
            or self.trainingTotal < f.n
            or not 20 <= self.n <= self.total
            or len(self.omitted) != terms
            or (not terms and self.score != self.additive)
            or len({s.name for s in self.shifts}) != len(self.shifts)
            or self.outside > self.n
            or self.outside > sum(s.beyond for s in self.shifts)
            or any(
                s.beyond > self.outside
                or (s.level and (s.beyond or not 0 < s.train < 1 or not 0 <= s.test <= 1))
                for s in self.shifts
            )
            or bool(self.ranges) != (10 <= self.outside <= self.n - 10)
            or (
                f.comparison
                and [s.name for s in self.shifts[1:]] != [c.name for c in f.comparison.candidates]
            )
        ):
            raise ValueError("Inconsistent validation cohorts or predictors.")
        scores = [self.constant, self.additive, self.score, *self.omitted]
        if self.ranges:
            scores.extend([self.ranges.inside, self.ranges.outside])

        def mse(score):
            return score if f.odds else score**2

        if f.odds:
            events = self.observed * self.n
            if (
                max(scores) > 1
                or not 0 <= self.predicted <= 1
                or not isclose(self.trainMean, f.odds.events / f.n)
                or not isclose(events, round(events))
                or not 5 <= round(events) <= self.n - 5
                or not isclose(
                    self.constant,
                    self.observed * (1 - self.trainMean) ** 2
                    + (1 - self.observed) * self.trainMean**2,
                )
            ):
                raise ValueError("Invalid validation risk or event count.")
        reference = mse(self.additive if terms else self.constant)
        if abs(reference - mse(self.score) - self.gain) > 1e-8 * max(
            1, reference, mse(self.score)
        ) or (
            self.ranges
            and not isclose(
                mse(self.score),
                (
                    self.outside * mse(self.ranges.outside)
                    + (self.n - self.outside) * mse(self.ranges.inside)
                )
                / self.n,
                abs_tol=1e-12,
            )
        ):
            raise ValueError("Inconsistent validation scores.")


class CalibrationScores(Data):
    offset: Loss
    scaled: Loss
    wins: Annotated[int, Field(strict=True, ge=0, le=5)]


class Correction(Data):
    method: Literal["offset", "scaled"]
    intercept: Number
    slope: Annotated[Number, Field(gt=0)]
    comparison: CalibrationScores | None = None


Specification = Literal["primary", "additive", "quadratic", "interaction"]


class CalibrationCandidate(Data):
    model: Specification
    score: Loss


class AlternativeScore(CalibrationCandidate):
    gain: Number
    margin: Loss


RIDGE_GRID = (0.001, 0.01, 0.1, 1, 10)


class PredictionScore(Data):
    score: Loss
    gain: Number
    margin: Loss


class RidgeScore(PredictionScore):
    penalty: Loss
    calibration: list[Loss] = Field(min_length=5, max_length=5)


class MultipleScore(PredictionScore):
    draws: Literal[20]


class FillScores(Data):
    multiple: MultipleScore | None = None
    median: Loss
    mean: Loss
    constant: Loss
    gain: Number
    margin: Loss


class MissingPredictors(Data):
    n: Count
    scores: FillScores | None = None


class ErrorGroup(Data):
    n: Annotated[Count, Field(ge=20)]
    mse: Loss


class PopulationErrors(Data):
    low: ErrorGroup
    high: ErrorGroup


class PopulationSplit(Data):
    cut: Number
    calibration: PopulationErrors
    test: PopulationErrors


FillMethod = Literal["mean", "median", "multiple"]


class FillCandidate(Data):
    method: FillMethod
    score: Loss


class FillSelection(Data):
    n: Count
    methods: list[FillCandidate] | None = Field(default=None, min_length=2, max_length=3)
    constant: Loss | None = None
    selected: FillMethod | None = None
    test: PredictionScore | None = None

    def description(self):
        if not self.selected:
            return f"Insufficient support on {self.n} incomplete calibration rows. Test comparisons are descriptive only."
        name = {"mean": "Mean fill", "median": "Median fill", "multiple": "Multiple imputation"}[
            self.selected
        ]
        scores = ", ".join(f"{r.method} {r.score:.5g}" for r in self.methods)
        result = f"{name} was selected before testing on the basis of {self.n} incomplete calibration rows ({scores}, constant {self.constant:.5g})."
        if not self.test:
            return result + " Test support was insufficient. No alternative was substituted."
        gain, margin = self.test.gain, self.test.margin
        verdict = (
            "Difference uncertain."
            if not margin or abs(gain) <= margin
            else ("Lower error." if gain > 0 else "Higher error.")
        )
        return (
            result
            + f" Test MSE reduction versus the training mean {gain:.5g} (approximate paired 95% interval {gain - margin:.5g} to {gain + margin:.5g}). {verdict}"
        )


class Strategies(Data):
    selection: FillSelection | None = None
    ridge: RidgeScore | None = None
    predictor: Count
    candidates: list[CalibrationCandidate] = Field(max_length=4)
    unavailable: list[Specification] = Field(max_length=4)
    alternative: AlternativeScore | None = None
    population: PopulationSplit | None = None
    missing: MissingPredictors

    def check(self, f, t):
        c = f.external
        shifts = c.shifts
        if self.predictor != max(range(len(shifts)), key=lambda i: abs(shifts[i].shift)):
            raise ValueError("Unexpected population split.")
        joint = f.comparison and f.comparison.refinement
        targets = [x.target for x in joint.terms] if isinstance(joint, JointFit) else []
        expected = []
        if len(shifts) > 1:
            expected.append("primary")
        if targets:
            expected.append("additive")
        if not shifts[0].level and targets != [0]:
            expected.append("quadratic")
        if len(shifts) > 1 and targets != [1]:
            expected.append("interaction")
        models = [a.model for a in self.candidates]
        if sorted(models + self.unavailable) != sorted(expected) or models != [
            k for k in expected if k not in self.unavailable
        ]:
            raise ValueError("Inconsistent model specifications.")

        def mse(x):
            if f.odds and x > 1:
                raise ValueError("Invalid Brier score.")
            return x if f.odds else x * x

        def difference(before, after, gain):
            x, y = mse(before), mse(after)
            if abs(x - y - gain) > 1e-8 * max(1, x, y):
                raise ValueError("Inconsistent paired loss reduction.")

        chosen = None
        for a in self.candidates:
            mse(a.score)
            if a.model == "additive" and not isclose(a.score, c.additive, abs_tol=1e-12):
                raise ValueError("Inconsistent additive score.")
            if not chosen or a.score < chosen.score * (1 - 1e-10):
                chosen = a
        alt = self.alternative
        if (chosen and chosen.model) != (alt and alt.model):
            raise ValueError("The independent test must use the calibration selection.")
        if alt:
            difference(t.score, alt.score, alt.gain)
            if alt.model == "additive" and not isclose(alt.score, t.additive, abs_tol=1e-12):
                raise ValueError("Inconsistent test score.")
        if ridge := self.ridge:
            best = 0
            for i, score in enumerate(ridge.calibration):
                mse(score)
                if score < ridge.calibration[best] * (1 - 1e-10):
                    best = i
            if ridge.penalty != RIDGE_GRID[best]:
                raise ValueError("Ridge penalty differs from calibration selection.")
            difference(t.score, ridge.score, ridge.gain)
            if f.odds and ridge.margin > 1.96 / sqrt(t.n - 1):
                raise ValueError("Invalid ridge uncertainty.")
        m = self.missing
        if (
            m.n > t.total - t.n
            or (m.scores and m.n < 20)
            or (not f.odds and m.n >= 20 and not m.scores)
        ):
            raise ValueError("Invalid missing predictor subset.")
        if z := m.scores:
            mse(z.constant)
            difference(z.mean, z.median, z.gain)
            if mi := z.multiple:
                if not self.ridge or (f.odds and mi.margin > 1.96 / sqrt(m.n - 1)):
                    raise ValueError("Inconsistent multiple imputation.")
                difference(z.mean, mi.score, mi.gain)
        if choice := self.selection:
            if not self.ridge or choice.n > c.total - c.n:
                raise ValueError("Invalid calibration subset.")
            if not choice.methods:
                if any(v is not None for v in (choice.selected, choice.test, choice.constant)) or (
                    not f.odds and choice.n >= 20
                ):
                    raise ValueError("Missing calibration scores.")
            else:
                if (
                    choice.n < 20
                    or choice.constant is None
                    or [r.method for r in choice.methods]
                    not in (["mean", "median"], ["mean", "median", "multiple"])
                ):
                    raise ValueError("Invalid calibration candidates.")
                mse(choice.constant)
                best = choice.methods[0]
                for r in choice.methods:
                    mse(r.score)
                    if r.score < best.score * (1 - 1e-10):
                        best = r
                if best.method != choice.selected:
                    raise ValueError("Method disagrees with calibration scores.")
                expected_score = None
                if z := m.scores:
                    expected_score = {
                        "mean": z.mean,
                        "median": z.median,
                        "multiple": z.multiple.score if z.multiple else None,
                    }[choice.selected]
                if (expected_score is None) != (choice.test is None):
                    raise ValueError("Missing or unsupported selected test score.")
                if v := choice.test:
                    if v.score != expected_score or (f.odds and v.margin > 1.96 / sqrt(m.n - 1)):
                        raise ValueError(
                            "Selected method score disagrees with the test comparison."
                        )
                    difference(m.scores.constant, v.score, v.gain)
        if p := self.population:
            for group, cohort in [(p.calibration, c), (p.test, t)]:
                lo, hi = group.low, group.high
                weighted = (lo.n * lo.mse + hi.n * hi.mse) / cohort.n
                var = cohort.shifts[self.predictor]
                if (
                    lo.n + hi.n != cohort.n
                    or not isclose(weighted, mse(cohort.score), abs_tol=1e-12)
                    or (f.odds and max(lo.mse, hi.mse) > 1)
                    or (var.level and (p.cut != 0.5 or not isclose(hi.n / cohort.n, var.test)))
                ):
                    raise ValueError("Population groups disagree with the original model.")


class Transport(Data):
    strategies: Strategies | None = None
    reference: Loss | None = None
    correction: Correction
    test: ExternalValidation
    idsChecked: Annotated[bool, Field(strict=True)]
    score: Loss
    predicted: Number
    gain: Number
    margin: Loss
    ranges: RangeScores | None = None

    def check(self, f):
        calibration = f.external
        t = self.test
        t.check(f)
        c = self.correction
        cv = c.comparison
        scaled = bool(cv and cv.wins >= 4 and cv.scaled < cv.offset * (1 - 1e-10))
        if (
            not calibration
            or (c.method == "scaled") != scaled
            or (not scaled and c.slope != 1)
            or (cv and calibration.n < 38)
            or (cv and f.odds and max(cv.offset, cv.scaled) > 1)
            or (f.odds and self.reference is not None and self.reference > 1)
            or t.trainingTotal != calibration.trainingTotal
            or t.trainMean != calibration.trainMean
            or [(s.name, s.level, s.train) for s in t.shifts]
            != [(s.name, s.level, s.train) for s in calibration.shifts]
            or bool(self.ranges) != bool(t.ranges)
        ):
            raise ValueError("Invalid calibration comparison or cohort design.")

        def mse(score):
            return score if f.odds else score**2

        if self.strategies:
            self.strategies.check(f, t)
        before, after = mse(t.score), mse(self.score)
        if (
            (
                f.odds
                and (
                    not 0 <= self.predicted <= 1
                    or self.score > 1
                    or (self.ranges and max(self.ranges.inside, self.ranges.outside) > 1)
                )
            )
            or abs(before - after - self.gain) > 1e-8 * max(1, before, after)
            or (self.predicted - t.observed) ** 2 > after + 1e-8 * max(1, after)
            or (
                self.ranges
                and not isclose(
                    after,
                    (
                        t.outside * mse(self.ranges.outside)
                        + (t.n - t.outside) * mse(self.ranges.inside)
                    )
                    / t.n,
                    abs_tol=1e-12,
                )
            )
        ):
            raise ValueError("Inconsistent third-cohort scores.")


class SiteAlternative(Data):
    score: Loss
    se: Loss


class SiteCorrection(SiteAlternative):
    predicted: Number


class SiteScores(Data):
    alternative: SiteAlternative | None = None
    correction: SiteCorrection | None = None
    score: Loss
    constant: Loss
    predicted: Number
    observed: Number
    outside: Count
    se: Loss
    gap: Number
    margin: Loss


class ValidationSite(Data):
    total: Count
    n: Count
    stats: SiteScores | None = None


class SiteComparison(Data):
    column: Annotated[str, Field(pattern=r"^c(?:[1-9][0-9]?|100)$")]
    groups: list[ValidationSite] = Field(min_length=2, max_length=12)

    def check(self, f):
        t = f.transport
        v = t.test if t else f.external
        valid = [g for g in self.groups if g.stats]
        if (
            not v
            or len(valid) < 2
            or sum(g.total for g in self.groups) != v.total
            or sum(g.n for g in self.groups) != v.n
            or any(
                not g.total or g.n > g.total or (not g.stats and not f.odds and g.n >= 20)
                for g in self.groups
            )
        ):
            raise ValueError("Inconsistent site coverage.")

        def mse(score):
            return score if f.odds else score**2

        alt = t and t.strategies and t.strategies.alternative
        for g in valid:
            a = g.stats
            if bool(a.alternative) != bool(alt) or (
                a.alternative
                and f.odds
                and (a.alternative.score > 1 or a.alternative.se > 1 / sqrt(max(1, g.n - 1)))
            ):
                raise ValueError("Inconsistent alternative site scores.")
            if g.n < 20 or a.outside > g.n or (a.observed - a.predicted) ** 2 > mse(a.score) + 1e-9:
                raise ValueError("Invalid site scores.")
            c = a.correction
            if bool(c) != bool(t):
                raise ValueError("Each eligible test site needs one frozen correction.")
            if c:
                if (c.predicted - a.observed) ** 2 > mse(c.score) + 1e-9 * max(1, mse(c.score)) or (
                    f.odds
                    and (not 0 <= c.predicted <= 1 or c.score > 1 or c.se > 1 / sqrt(g.n - 1))
                ):
                    raise ValueError("Invalid corrected site scores.")
                if not f.odds:
                    expected = t.correction.intercept + t.correction.slope * a.predicted
                    if not isclose(expected, c.predicted, abs_tol=1e-9):
                        raise ValueError("Site correction does not match the frozen model.")
            if f.odds:
                events = g.n * a.observed
                if (
                    not 0 <= a.predicted <= 1
                    or a.score > 1
                    or not isclose(events, round(events))
                    or not 5 <= round(events) <= g.n - 5
                    or not isclose(
                        a.constant,
                        a.observed * (1 - v.trainMean) ** 2 + (1 - a.observed) * v.trainMean**2,
                    )
                ):
                    raise ValueError("Invalid site event counts or baseline.")
            others = [h for h in valid if h is not g]
            n = sum(h.n for h in others)
            gap = mse(a.score) - fsum(h.n / n * mse(h.stats.score) for h in others)
            margin = 3 * sqrt(a.se**2 + fsum((h.n / n * h.stats.se) ** 2 for h in others))
            if not isclose(gap, a.gap, abs_tol=1e-10) or not isclose(
                margin, a.margin, abs_tol=1e-10
            ):
                raise ValueError("Inconsistent site contrast.")
        omitted = v.n - sum(g.n for g in valid)
        if not 0 <= v.outside - sum(g.stats.outside for g in valid) <= omitted:
            raise ValueError("Inconsistent site ranges.")
        if alt:
            partial = fsum(g.n / v.n * mse(g.stats.alternative.score) for g in valid)
            pooled = mse(alt.score)
            if (not omitted and not isclose(partial, pooled, abs_tol=1e-9)) or (
                omitted
                and (
                    partial > pooled + 1e-9 or (f.odds and pooled > partial + omitted / v.n + 1e-9)
                )
            ):
                raise ValueError("Alternative scores disagree with pooled validation.")
        if t and not omitted:
            # Reconstruct the variance of individual paired losses across sites.
            # Include between-site variation, not just the within-site standard errors.
            def paired_check(result, field):
                squares = fsum(
                    (g.n - 1) * g.n * getattr(g.stats, field).se ** 2
                    + g.n
                    * (mse(g.stats.score) - mse(getattr(g.stats, field).score) - result.gain) ** 2
                    for g in valid
                )
                if not isclose(
                    result.margin,
                    1.96 * sqrt(squares / (v.n * (v.n - 1))),
                    abs_tol=1e-9,
                    rel_tol=1e-7,
                ):
                    raise ValueError("Site comparisons disagree with paired uncertainty.")

            paired_check(t, "correction")
            if alt:
                paired_check(alt, "alternative")
        fields = [("observed", False), ("predicted", False), ("score", False), ("constant", False)]
        if t:
            fields.extend([("score", True), ("predicted", True)])
        for key, corrected in fields:

            def value(row, field=key):
                x = getattr(row, field)
                return mse(x) if field in ("score", "constant") else x

            pooled = value(t if corrected else v)
            partial = fsum(
                g.n / v.n * value(g.stats.correction if corrected else g.stats) for g in valid
            )
            if (not omitted and not isclose(pooled, partial, abs_tol=1e-9)) or (
                (f.odds or key in ("score", "constant"))
                and (
                    partial > pooled + 1e-9 or (f.odds and pooled > partial + omitted / v.n + 1e-9)
                )
            ):
                raise ValueError("Site results disagree with pooled validation.")


class PooledTerm(Data):
    missing: Count
    outside: Annotated[int, Field(strict=True, ge=0, le=200000)]
    reference: Number
    within: Annotated[Number, Field(gt=0)]
    between: Loss
    df: Annotated[Number, Field(ge=1, le=10000)]


def check_t_interval(width, df):
    # Independently integrate the Student density at the reported half-width.
    # The browser uses inversion of an incomplete beta tail.
    if not 1.95 < width < 12.71:
        return False
    dx = width / 256
    density = exp(lgamma((df + 1) / 2) - lgamma(df / 2)) / sqrt(df * pi)
    area = (
        fsum(
            (1 if i in (0, 256) else 4 if i % 2 else 2)
            * exp(-(df + 1) / 2 * log1p((i * dx) ** 2 / df))
            for i in range(257)
        )
        * dx
        * density
        / 3
    )
    return abs(area - 0.475) < 1e-7


class PooledFit(Data):
    draws: Literal[20]
    complete: Count
    excluded: Count
    terms: list[PooledTerm] = Field(min_length=1, max_length=5)

    def check(self, f):
        k = len(self.terms)
        if (
            f.comparison
            or f.external
            or f.pythonJob
            or f.transport
            or f.sites
            or f.n + self.excluded > 10000
            or not max(20, 5 * (k + 1)) <= self.complete < f.n
            or len(f.intervals) != k
            or len({r.label for r in f.intervals}) != k
            or f.intervals[0].label != f.exposure
            or (not f.odds and k < 2)
            or (f.odds and min(f.odds.events, f.n - f.odds.events) < 5 * k)
            or max(t.missing for t in self.terms) != f.n - self.complete
        ):
            raise ValueError("Inconsistent pooled regression design.")
        dfcom = f.n - k - 1
        for t, r in zip(self.terms, f.intervals, strict=True):
            if t.outside > self.draws * t.missing or (f.odds and min(t.reference, r.lower) <= 0):
                raise ValueError("Invalid pooled estimate or draw count.")
            total = t.within + (1 + 1 / self.draws) * t.between
            if not 0 < t.within / total <= 1:
                raise ValueError("Invalid within-fit variance fraction.")
            fraction = 1 - t.within / total
            observed = t.within / total * dfcom * (dfcom + 1) / (dfcom + 3)
            df = 1 / (1 / observed + fraction**2 / (self.draws - 1))
            lo, x, hi = (r.lower, r.estimate, r.upper)
            if f.odds:
                lo, x, hi = log(lo), log(x), log(hi)
            if (
                not isclose(df, t.df, rel_tol=1e-8)
                or not isclose(hi - x, x - lo, rel_tol=1e-6)
                or not check_t_interval((hi - lo) / (2 * sqrt(total)), df)
            ):
                raise ValueError(
                    "Interval disagrees with the pooled variance and degrees of freedom."
                )


class RegressionFigure(Data):
    pool: PooledFit | None = None
    sites: SiteComparison | None = None
    transport: Transport | None = None
    external: ExternalValidation | None = None
    comparison: ModelComparison | None = None
    kind: Literal["regression"]
    exposure: Label
    outcome: Label
    n: Annotated[int, Field(strict=True, ge=5, le=10000)]
    odds: Odds | None = None
    pythonJob: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None = None
    intervals: list[RegressionInterval] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_models(self):
        if self.pool:
            self.pool.check(self)
            return self
        if self.external:
            self.external.check(self)
        if self.transport:
            self.transport.check(self)
        if self.sites:
            self.sites.check(self)
        labels = [row.label for row in self.intervals]
        if c := self.comparison:
            c.validate_checks(self.n, self.odds.events if self.odds else None)
            names = [a.name for a in c.candidates]
            k = len(names)
            expected = ["Adjusted", "Unadjusted"]
            if k > 1:
                expected.extend(f"Add {name}" for name in names)
            if len(c.deltaAic) != len(expected) or c.deltaAic[0] != 0:
                raise ValueError("Fit comparisons require the same sample and reference.")
            if c.available > self.n and f"All pairs · n={c.available}" in labels:
                expected.append(f"All pairs · n={c.available}")
            if labels[-1] == "Omit highest Cook’s D":
                expected.append(labels[-1])
            if (
                self.pythonJob
                or labels != expected
                or len(set(names)) != k
                or self.n < k + 5
                or self.n > c.available
                or (
                    self.odds
                    and (
                        self.odds.events > self.n - 2
                        or any(t.lower <= 0 for t in self.intervals)
                        or any(a.omitted.lower <= 0 for a in c.candidates)
                    )
                )
            ):
                raise ValueError("Invalid model comparison.")
            if k <= 2:
                for i, a in enumerate(c.candidates):
                    same = self.intervals[1 if k == 1 else 3 - i]
                    if a.omitted.model_dump() != same.model_dump(exclude={"label"}):
                        raise ValueError("Inconsistent reduced model.")
            return self
        if self.odds:
            if (
                self.pythonJob is not None
                or len(labels) > 5
                or self.n < len(labels) + 4
                or self.odds.events > self.n - 2
                or labels[0] != self.exposure
                or len(set(labels)) != len(labels)
                or any(row.lower <= 0 for row in self.intervals)
            ):
                raise ValueError("Invalid logistic regression estimates.")
            return self
        if (
            labels == ["Unadjusted", "Unadjusted · HC3"]
            and self.n >= 6
            and self.intervals[0].estimate == self.intervals[1].estimate
        ):
            return self
        if (
            self.n < 6
            or len(labels) < 4
            or labels[:3] != ["Adjusted", "Unadjusted", "Adjusted · HC3"]
            or self.intervals[0].estimate != self.intervals[2].estimate
            or any(not label.startswith("Omit ") for label in labels[3:])
            or len(set(labels)) != len(labels)
        ):
            raise ValueError("Inconsistent regression sensitivity estimates.")
        return self

    def sample_size(self, index):
        if self.pool:
            return self.n
        label = self.intervals[index].label
        if self.comparison and label.startswith("All pairs ·"):
            return self.comparison.available
        return self.n - int(
            label == "Omit highest Cook’s D" and (bool(self.comparison) or not self.odds)
        )

    def select(self, index):
        row = self.intervals[index]
        if self.pool:
            metric = "odds ratio" if self.odds else "coefficient"
            return row.label, (
                f"{self.outcome} · pooled {metric} {row.estimate:.6g} "
                f"(95% CI {row.lower:.6g} to {row.upper:.6g}) · n={self.n}"
            )
        if self.comparison:
            metric = "odds ratio" if self.odds else "coefficient"
            return row.label, (
                f"{self.exposure} for {self.outcome} · n={self.sample_size(index)} · "
                f"{metric} {row.estimate:.6g} (95% CI {row.lower:.6g} to {row.upper:.6g})"
            )
        if self.odds:
            return row.label, (
                f"{self.outcome} · odds ratio {row.estimate:.6g} "
                f"(95% CI {row.lower:.6g} to {row.upper:.6g})"
            )
        return row.label, (
            f"{self.exposure} for {self.outcome} · coefficient {row.estimate:.6g} "
            f"(95% CI {row.lower:.6g} to {row.upper:.6g})"
        )


class Scatter(Data):
    kind: Literal["scatter"]
    x: Label
    y: Label
    pairs: list[tuple[Number, Number]] = Field(min_length=2, max_length=3000)

    def select(self, index):
        x, y = self.pairs[index]
        return f"Point {index + 1}", f"{self.x} = {x}, {self.y} = {y}"


AggregateCount = Annotated[int, Field(strict=True, ge=0, le=100_000)]


class GroupEstimate(Data):
    label: Label
    used: AggregateCount
    total: AggregateCount
    quartiles: tuple[Number, Number, Number] | None


class AnnDataFigure(Data):
    """Keep only the displayed aggregates, excluding row identifiers and runner metadata."""

    kind: Literal["anndata"]
    metric: Literal["Donors", "Observations", "Donor medians", "Paired change"]
    axis: Label
    visits: Label | None
    rows: list[GroupEstimate] = Field(min_length=1, max_length=81)

    @model_validator(mode="after")
    def validate_groups(self):
        paired = self.metric == "Paired change"
        distribution = paired or self.metric == "Donor medians"
        if paired != bool(self.visits) or (paired and len(self.rows) > 8):
            raise ValueError("Invalid paired visit contrast.")
        if len({r.label for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate group label.")
        for row in self.rows:
            if row.used > row.total or (self.metric == "Observations" and row.used != row.total):
                raise ValueError("Inconsistent counts.")
            if (distribution and row.used >= 2) != (row.quartiles is not None):
                raise ValueError("Quartiles require at least two contributing donors.")
            if row.quartiles:
                q1, median, q3 = row.quartiles
                if not q1 <= median <= q3:
                    raise ValueError("Invalid quartiles.")
        return self

    def select(self, index):
        r = self.rows[index]
        if self.metric == "Observations":
            detail = f"{r.used} observations"
        elif self.metric == "Donors":
            detail = f"{r.used} distinct donor IDs across {r.total} observations"
        else:
            unit = "paired donors" if self.visits else "donors"
            detail = f"{self.metric} · {self.axis}"
            if self.visits:
                detail += f" · {self.visits}"
            detail += f" · {r.used} of {r.total} {unit} used"
            if r.quartiles:
                q1, median, q3 = r.quartiles
                detail += f" · median {median}, Q1 {q1}, Q3 {q3}"
            else:
                detail += " · estimate withheld" if r.used else " · no usable donors"
        return r.label, detail


class CohortGroups(Data):
    by: Label
    split: Literal["availability", "levels"]
    names: list[Label] = Field(min_length=2, max_length=2)
    sizes: list[Count] = Field(min_length=2, max_length=2)


class BaselineCell(Data):
    n: Count
    value: Number | None
    sd: Annotated[float, Field(strict=True, ge=0, le=2e100, allow_inf_nan=False)] | None

    def validate_cell(self, numeric, size):
        if self.n > size:
            raise ValueError("Baseline count exceeds group size.")
        if numeric:
            if (self.n > 0) != (self.value is not None) or (self.n > 1) != (self.sd is not None):
                raise ValueError("Invalid baseline statistics.")
        elif (
            self.sd is not None
            or self.value is None
            or not self.value.is_integer()
            or not 0 <= self.value <= self.n
        ):
            raise ValueError("Invalid category count.")


class BaselineRow(Data):
    label: Label
    level: Label | None
    a: BaselineCell
    b: BaselineCell

    def detail(self, groups):
        cells = [self.a, self.b]
        values = []
        variances = []
        parts = ["Mean (SD)" if self.level is None else "Count (%)"]
        for i, cell in enumerate(cells):
            estimate = "Unavailable"
            if cell.n and cell.value is not None:
                if self.level is None:
                    estimate = (
                        f"{cell.value:.5g} ("
                        + (f"{cell.sd:.5g}" if cell.sd is not None else "—")
                        + ")"
                    )
                    values.append(cell.value)
                    if cell.sd is not None:
                        variances.append(cell.sd**2)
                else:
                    p = cell.value / cell.n
                    estimate = f"{int(cell.value)} ({100 * p:.5g}%)"
                    values.append(p)
                    variances.append(p * (1 - p))
            parts.append(f"{groups.names[i]} {estimate} · {cell.n}/{groups.sizes[i]} available")
        smd = "unavailable"
        if len(variances) == 2 and sum(variances) > 0:
            smd = f"{(values[1] - values[0]) / sqrt(sum(variances) / 2):.5g}"
        parts.append(f"SMD (second minus first) {smd}")
        return " · ".join(parts)


class VisitPattern(Data):
    mask: Annotated[str, Field(pattern="^[01]{1,8}$")]
    count: Annotated[Count, Field(gt=0)]


class CohortFigure(Data):
    kind: Literal["cohort"]
    total: Annotated[Count, Field(gt=0)]
    missing: Literal["blank", "common"]
    groups: CohortGroups | None
    balance: list[BaselineRow] = Field(max_length=64)
    visits: list[Label] = Field(max_length=8)
    patterns: list[VisitPattern] = Field(max_length=256)

    @model_validator(mode="after")
    def validate_counts(self):
        if not (self.visits or self.balance) or bool(self.balance) != bool(self.groups):
            raise ValueError("Choose a cohort analysis.")
        if (
            len(set(self.visits)) != len(self.visits)
            or len({p.mask for p in self.patterns}) != len(self.patterns)
            or any(len(p.mask) != len(self.visits) for p in self.patterns)
            or sum(p.count for p in self.patterns) != (self.total if self.visits else 0)
        ):
            raise ValueError("Invalid visit patterns.")
        g = self.groups
        if not g:
            return self
        if sum(g.sizes) != self.total or not min(g.sizes) or len(set(g.names)) != 2:
            raise ValueError("Invalid group sizes.")
        if g.split == "availability":
            if g.names != ["Recorded", "Missing"]:
                raise ValueError("Invalid follow-up labels.")
            if g.by in self.visits:
                idx = self.visits.index(g.by)
                if sum(p.count for p in self.patterns if p.mask[idx] == "1") != g.sizes[0]:
                    raise ValueError("Visit and group counts differ.")
        elif g.by in self.visits:
            raise ValueError("Invalid group column.")
        labels = {r.label for r in self.balance}
        if len(labels) > 8 or labels.intersection([g.by, *self.visits]):
            raise ValueError("Invalid baseline fields.")
        for label in labels:
            rows = [r for r in self.balance if r.label == label]
            levels = {r.level for r in rows}
            if len(levels) != len(rows) or len(rows) > 8 or (None in levels and len(rows) != 1):
                raise ValueError("Check category levels.")
            for cells, size in [
                ([r.a for r in rows], g.sizes[0]),
                ([r.b for r in rows], g.sizes[1]),
            ]:
                for cell in cells:
                    cell.validate_cell(None in levels, size)
                if None not in levels and (
                    len({c.n for c in cells}) != 1 or sum(c.value for c in cells) != cells[0].n
                ):
                    raise ValueError("Inconsistent category totals.")
        return self

    def select(self, index):
        if index < len(self.visits):
            observed = sum(p.count for p in self.patterns if p.mask[index] == "1")
            detail = f"{observed} of {self.total} recorded · {self.total - observed} missing"
            if index:
                resumed = sum(
                    p.count for p in self.patterns if p.mask[index - 1 : index + 1] == "01"
                )
                detail += f" · {resumed} recorded after missing the previous measurement"
            return self.visits[index], detail
        row = self.balance[index - len(self.visits)]
        return row.label + (" · " + row.level if row.level else ""), row.detail(self.groups)


Figure = Annotated[
    Association
    | Proteomics
    | Volcano
    | Forest
    | Survival
    | Scatter
    | ExploreFigure
    | MixedFigure
    | Trajectory
    | RegressionFigure
    | AnnDataFigure
    | CoverageFigure
    | BootstrapFigure
    | GroupedFigure
    | FollowupFigure
    | CohortFigure,
    Field(discriminator="kind"),
]


FIGURE = TypeAdapter(Figure)


def question_attachment(saved, index):
    """Project a stored snapshot into model context, never copying full plotting arrays."""
    result = {k: saved[k] for k in ("name", "text", "chart")}
    if index is not None:
        if index < 0:
            raise ValueError
        if "figure" in saved:
            figure = FIGURE.validate_python(saved["figure"])
            label, detail = figure.select(index)
        else:
            row = saved["chart"]["rows"][index]
            label, detail = row["label"], f"{saved['chart']['axis']} = {row['value']}"
        result["selection"] = {"index": index, "label": label, "detail": detail}
    return result
