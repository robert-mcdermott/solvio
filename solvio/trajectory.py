"""Verify longitudinal ML comparisons using saved whitened normal equations."""

from math import fsum, isclose, log, pi, sqrt, tanh
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .mixed import Real, Size, Summary

Model = Literal["linear", "quadratic", "linearSlope", "quadraticSlope", "spline", "splineSlope"]
Row = Annotated[list[Real], Field(min_length=2, max_length=5)]
Name = Annotated[str, Field(min_length=1, max_length=64, pattern=r"\S")]


class Group(Summary):
    name: Name
    n: Size
    observations: Size
    distinct: Size
    repeated: Size
    triples: Size
    first: Real
    last: Real

    @model_validator(mode="after")
    def valid(self):
        if not (
            self.first < self.last
            and 8 <= self.repeated <= self.n
            and self.triples <= self.repeated
            and self.observations >= self.n + self.repeated + self.triples
            and 3 <= self.distinct <= self.observations
        ):
            raise ValueError("Check trajectory group support.")
        return self


def dot(x, y):
    return fsum(a * b for a, b in zip(x, y, strict=True))


def dimension(name):
    return 4 if name.startswith("spline") else 3 if name.startswith("quadratic") else 2


def basis(d, x, rate=False):
    if d < 4:
        return ([0, 1, 2 * x] if rate else [1, x, x * x])[:d]

    def hinge(k):
        return (3 if rate else 1) * max(x - k, 0) ** (2 if rate else 3) / (1 - k)

    return ([0, 1] if rate else [1, x]) + [hinge(k) - hinge(1 / 3) for k in (-1, -1 / 3)]


def solve(m, b):
    # Symmetric elimination with positive pivots, independent of browser Cholesky.
    n = len(b)
    rows = [m[i][:n] + [b[i]] for i in range(n)]
    for i, row in enumerate(rows):
        if row[i] <= 0:
            raise ValueError("Singular trajectory design.")
        pivot = row[i]
        for k in range(i, n + 1):
            row[k] /= pivot
        for j, other in enumerate(rows):
            if j != i:
                scale = other[i]
                for k in range(i, n + 1):
                    other[k] -= scale * row[k]
    return [row[-1] for row in rows]


class Equation(Summary):
    gram: list[Row] = Field(min_length=3, max_length=5)
    beta: Row
    cov: list[Row] = Field(min_length=2, max_length=4)

    def check(self, d, noise):
        m = self.gram
        if (
            len(self.beta) != d
            or len(m) != d + 1
            or any(len(r) != d + 1 for r in m)
            or len(self.cov) != d
            or any(len(r) != d for r in self.cov)
        ):
            raise ValueError("Unexpected model dimension.")
        # Check positive definite information, normal equations and the
        # scaled inverse, independently of the browser's factorization.
        for matrix in (m, self.cov):
            for i, row in enumerate(matrix):
                if row[i] <= 0 or any(
                    not isclose(v, matrix[j][i], abs_tol=1e-9) for j, v in enumerate(row)
                ):
                    raise ValueError("Invalid information or covariance.")
        solve(m, [0.0] * d)
        for i, row in enumerate(m[:d]):
            if not isclose(dot(row[:d], self.beta), row[d], rel_tol=1e-7, abs_tol=1e-8):
                raise ValueError("Inconsistent trajectory coefficients.")
            for j, cov in enumerate(self.cov):
                if not isclose(dot(row[:d], cov) / noise, float(i == j), abs_tol=1e-6):
                    raise ValueError("Inconsistent trajectory covariance.")
        return m[d][d] - dot(m[d][:d], self.beta)

    def estimate(self, x, z=None):
        row = basis(len(self.beta), x)
        if z is not None:
            row = [v - u for u, v in zip(row, basis(len(self.beta), z), strict=True)]
        return dot(row, self.beta), dot(row, [dot(row, c) for c in self.cov])


class Pair(Summary):
    a: Real
    b: Real
    c: Real


class Candidate(Summary):
    id: Model
    noise: Annotated[Real, Field(gt=0)]
    random: Pair
    moment: Pair
    logdet: Annotated[Real, Field(ge=0)]
    aic: Real
    blocks: list[Equation] = Field(min_length=1, max_length=2)

    @property
    def parameters(self):
        return len(self.blocks) * dimension(self.id) + (4 if self.id.endswith("Slope") else 2)

    def check(self, n):
        slope = self.id.endswith("Slope")
        d = dimension(self.id)
        a, b, c = self.random.a, self.random.b, self.random.c
        if not (
            0 < a < 1e7
            and (
                (not slope and b == c == 0)
                or (slope and 0 < c < 1e7 and abs(b) <= tanh(3.8) * sqrt(a * c))
            )
        ):
            raise ValueError("Invalid random effects.")
        rss = fsum(t.check(d, self.noise) for t in self.blocks)
        if not isclose(rss / n, self.noise, rel_tol=1e-6):
            raise ValueError("Inconsistent residual variance.")
        expected = n * (1 + log(2 * pi * self.noise)) + self.logdet + 2 * self.parameters
        if not isclose(expected, self.aic, rel_tol=1e-10, abs_tol=1e-6):
            raise ValueError("Inconsistent trajectory AIC.")
        # At an interior ML optimum sum(b_i b_i') = sigma² D (sum Z'V^-1 Z) D
        # for predicted deviations b_i and unit-residual covariance D.
        h = [[fsum(t.gram[i][j] for t in self.blocks) for j in range(2)] for i in range(2)]

        def moment(x, y):
            return self.noise * dot(x, [dot(r, y) for r in h])

        r = [a, b]
        s = [b, c]
        xx, xy, yy = moment(r, r), moment(r, s), moment(s, s)
        if not (
            xx > 0
            and yy >= 0
            and isclose(xx, self.moment.a, rel_tol=1e-4)
            and isclose(yy, self.moment.c, rel_tol=1e-4)
            and abs(xy - self.moment.b) <= 1e-4 * sqrt(xx * yy)
        ):
            raise ValueError(
                "Participant slope summaries disagree with fitted variance components."
            )


class Skipped(Summary):
    id: Model
    reason: Literal["boundary", "support", "unstable"]


class Score(Summary):
    id: Model
    aic: Real
    loss: Annotated[Real, Field(ge=0)]


class Fold(Summary):
    n: Size
    observations: Size
    outside: Size
    selected: Model | None
    scores: list[Score] = Field(max_length=6)


class Pattern(Summary):
    gaps: Size
    terminal: Size
    early: Size
    excluded: Size
    gram: list[Annotated[list[Real], Field(min_length=4, max_length=6)]] = Field(
        min_length=4, max_length=6
    )
    gapWeight: Real
    terminalWeight: Real


class Missing(Summary):
    shared: bool = Field(strict=True)
    blocks: list[Pattern] = Field(min_length=1, max_length=2)


class Checks(Summary):
    folds: list[Fold] = Field(max_length=5)
    missing: Missing

    def verify(self, f, winner):
        n = sum(g.n for g in f.groups)
        if len(self.folds) != (5 if min(g.repeated for g in f.groups) >= 10 else 0):
            raise ValueError("Wrong fold count.")
        if self.folds and sum(v.observations for v in self.folds) != sum(
            g.observations for g in f.groups
        ):
            raise ValueError("Incomplete validation coverage.")
        for i, v in enumerate(self.folds):
            if (
                v.n != sum((g.n + 4 - i) // 5 for g in f.groups)
                or v.n > v.observations
                or v.outside > v.observations
                or len({s.id for s in v.scores}) != len(v.scores)
                or bool(v.selected) != bool(v.scores)
            ):
                raise ValueError("Invalid participant validation.")
            if v.scores:
                best = min(s.aic for s in v.scores)
                fit = min(
                    (s for s in v.scores if s.aic <= best + 2),
                    key=lambda s: (
                        dimension(s.id) * len(f.groups) + (4 if s.id.endswith("Slope") else 2),
                        s.aic,
                    ),
                )
                if fit.id != v.selected:
                    raise ValueError("Inconsistent training selection.")
        total = sum(p.gaps + p.terminal + p.excluded for p in self.missing.blocks)
        count = total + sum(g.observations for g in f.groups)
        if (
            total < f.omitted
            or count > 10000
            or (self.missing.shared and count % n)
            or (not self.missing.shared and total != f.omitted)
        ):
            raise ValueError("Inconsistent missing visit totals.")
        d = dimension(winner.id)
        contrast = [v - u for u, v in zip(*(basis(d, f.scale(t)) for t in f.interval), strict=True)]
        for g, p in zip(f.groups, self.missing.blocks, strict=True):
            m = p.gram
            if (
                len(m) != d + 2
                or any(len(row) != d + 2 for row in m)
                or p.early > min(g.n, p.terminal)
                or bool(p.early) != bool(p.terminal)
                or (
                    self.missing.shared
                    and (p.gaps + p.terminal + p.excluded + g.observations) * n != count * g.n
                )
                or any(
                    not isclose(x, m[j][i], abs_tol=1e-8)
                    for i, row in enumerate(m)
                    for j, x in enumerate(row)
                )
            ):
                raise ValueError("Inconsistent visit design.")
            for j, (amount, weight) in enumerate(
                [(p.gaps, p.gapWeight), (p.terminal, p.terminalWeight)], d
            ):
                if (
                    not 0 <= m[j][j] <= amount + 1e-7
                    or bool(amount) != bool(m[j][j])
                    or not isclose(dot(contrast, solve(m, m[j][:d])), weight, abs_tol=1e-7)
                ):
                    raise ValueError("Incorrect visit shift sensitivity.")


class Interval(Summary):
    within: Annotated[Real, Field(gt=0)]
    between: Annotated[Real, Field(ge=0)]
    df: Annotated[Real, Field(ge=1)]
    estimate: Real
    lower: Real
    upper: Real


class Pooled(Summary):
    estimates: list[Real] = Field(min_length=20, max_length=20)
    variances: list[
        Annotated[list[Annotated[Real, Field(gt=0)]], Field(min_length=3, max_length=3)]
    ] = Field(min_length=20, max_length=20)
    pooled: list[Interval] = Field(min_length=3, max_length=3)

    def verify(self, f, winner):
        from .chat_figures import check_t_interval

        if not f.check or not any(b.gaps + b.terminal for b in f.check.missing.blocks):
            raise ValueError("No eligible visits for imputation.")
        width = sqrt(winner.noise) * fsum(
            abs(b.gapWeight) + abs(b.terminalWeight) for b in f.check.missing.blocks
        )
        mean = fsum(self.estimates) / 20
        between = fsum((x - mean) ** 2 for x in self.estimates) / 19
        df = sum(g.n for g in f.groups) - len(f.groups) * dimension(winner.id)
        for j, shift in enumerate((0, -width, width)):
            v = self.pooled[j]
            within = fsum(row[j] for row in self.variances) / 20
            total = within + 1.05 * between
            if not total or not within:
                raise ValueError("Missing variance.")
            fraction = within / total
            observed = fraction * df * (df + 1) / (df + 3)
            if not observed:
                raise ValueError("Insufficient information for pooling.")
            dof = 1 / (1 / observed + (1 - fraction) ** 2 / 19)
            if (
                not isclose(v.within, within)
                or not isclose(v.between, between, abs_tol=1e-15)
                or not isclose(v.df, dof)
                or not isclose(v.estimate, mean + shift, abs_tol=1e-9)
                or not isclose((v.lower + v.upper) / 2, v.estimate, abs_tol=1e-9)
                or not check_t_interval((v.upper - v.lower) / 2 / sqrt(total), dof)
            ):
                raise ValueError("Incorrect pooled change or uncertainty.")


class External(Summary):
    participants: Size
    unscored: Size
    missing: Size
    outside: Size
    observations: Size
    signed: Real
    squaredBias: Annotated[Real, Field(ge=0)]
    absolute: Annotated[Real, Field(ge=0)]
    squared: Annotated[Real, Field(ge=0)]
    half: Annotated[Real, Field(ge=0)]

    def verify(self):
        from .chat_figures import check_t_interval

        n = self.participants
        if (
            not 8 <= n <= self.observations
            or self.unscored > self.missing + self.outside
            or abs(self.signed) > self.absolute * (1 + 1e-9)
            or self.signed**2 > n * self.squaredBias * (1 + 1e-9)
            or self.squaredBias > self.squared * (1 + 1e-9)
            or self.absolute**2 > n * self.squared * (1 + 1e-9)
        ):
            raise ValueError("Inconsistent validation counts or errors.")
        se = sqrt(max(0, self.squaredBias - self.signed**2 / n) / (n * (n - 1)))
        if not check_t_interval(self.half / se, n - 1) if se else self.half != 0:
            raise ValueError("Inconsistent bias interval.")


class Profile(Summary):
    n: Annotated[Size, Field(ge=8)]
    observations: Size
    missing: Size
    terminal: Size
    outside: Size
    unscored: Size
    time: Real
    first: Real
    whole: Size
    secondGroup: Size

    @model_validator(mode="after")
    def check_counts(self):
        if (
            self.n > self.observations
            or self.whole > self.observations
            or self.terminal > self.missing
            or self.unscored > self.missing + self.outside
            or self.secondGroup > self.n
            or abs(self.first) > 1e12 * self.n
        ):
            raise ValueError("Invalid site profile.")
        return self


class Site(Profile):
    withGaps: Size
    gapSquared: Annotated[Real, Field(ge=0)]
    half: Annotated[Real, Field(ge=0)]
    signed: Real
    squaredBias: Annotated[Real, Field(ge=0)]
    squared: Annotated[Real, Field(ge=0)]
    secondSquared: Annotated[Real, Field(ge=0)]


class Transfer(Summary):
    reference: Profile
    sites: list[Site] = Field(min_length=2, max_length=12)

    def verify(self, f):
        from .chat_figures import check_t_interval

        r = self.reference
        if (
            not f.external
            or r.n != sum(g.n for g in f.groups)
            or r.observations != sum(g.observations for g in f.groups)
            or r.missing != f.omitted
            or r.outside
            or r.unscored
            or r.secondGroup != (f.groups[1].n if len(f.groups) == 2 else 0)
        ):
            raise ValueError("Site reference does not match training.")
        for s in [r, *self.sites]:
            if (len(f.groups) == 1 and s.secondGroup) or not (
                f.groups[0].first * (s.n - s.secondGroup)
                + f.groups[-1].first * s.secondGroup
                - 1e-6
                <= s.time
                <= f.groups[0].last * (s.n - s.secondGroup)
                + f.groups[-1].last * s.secondGroup
                + 1e-6
            ):
                raise ValueError("Invalid site time or groups.")
        for s in self.sites:
            se = sqrt(max(0, s.squaredBias - s.signed**2 / s.n) / (s.n * (s.n - 1)))
            if not check_t_interval(s.half / se, s.n - 1) if se else s.half != 0:
                raise ValueError("Incorrect site uncertainty.")
            if (
                s.withGaps > min(s.n, s.missing)
                or s.gapSquared > s.squared * (1 + 1e-9)
                or (not s.withGaps and s.gapSquared)
                or (s.withGaps == s.n and not isclose(s.gapSquared, s.squared))
                or s.signed**2 > s.n * s.squaredBias * (1 + 1e-9)
                or s.squaredBias > s.squared * (1 + 1e-9)
                or s.secondSquared > s.squared * (1 + 1e-9)
                or (not s.secondGroup and s.secondSquared)
                or (s.n == s.secondGroup and not isclose(s.secondSquared, s.squared))
            ):
                raise ValueError("Inconsistent site prediction moments.")
        for key in (
            "observations",
            "missing",
            "unscored",
            "outside",
            "signed",
            "squared",
            "squaredBias",
            "participants",
        ):
            actual = fsum(getattr(s, "n" if key == "participants" else key) for s in self.sites)
            if not isclose(actual, fsum(getattr(g, key) for g in f.external), abs_tol=1e-7):
                raise ValueError("Site totals disagree with the external cohort.")
        if sum(s.secondGroup for s in self.sites) != (
            f.external[1].participants if len(f.external) == 2 else 0
        ) or not isclose(
            fsum(s.secondSquared for s in self.sites),
            f.external[1].squared if len(f.external) == 2 else 0,
            abs_tol=1e-8,
        ):
            raise ValueError("Inconsistent site group totals.")


class Trajectory(Summary):
    transfer: Transfer | None = None
    pooled: Pooled | None = None
    external: list[External] | None = Field(default=None, min_length=1, max_length=2)
    kind: Literal["trajectory"]
    time: Name
    outcome: Name
    center: Real
    omitted: Size
    groups: list[Group] = Field(min_length=1, max_length=2)
    fits: list[Candidate] = Field(min_length=1, max_length=6)
    skipped: list[Skipped] = Field(max_length=5)
    check: Checks | None = None
    selected: Model
    effect: Real
    half: Annotated[Real, Field(gt=0)]

    @property
    def interval(self):
        return max(g.first for g in self.groups), min(g.last for g in self.groups)

    def scale(self, t):
        first = min(g.first for g in self.groups)
        return 2 * (t - first) / (max(g.last for g in self.groups) - first) - 1

    @model_validator(mode="after")
    def validate_models(self):
        lo, hi = self.interval
        n = sum(g.observations for g in self.groups)
        if (
            lo >= hi
            or any(abs(t) > 1e8 for g in self.groups for t in (g.first, g.last))
            or n + self.omitted > 10000
            or sum(g.n for g in self.groups) > 1000
            or len({g.name for g in self.groups}) != len(self.groups)
        ):
            raise ValueError("Incompatible group ranges or counts.")
        all_models = self.fits + self.skipped
        if (
            len(all_models) != (6 if self.check else 4)
            or len({m.id for m in all_models}) != len(all_models)
            or (not self.check and any(dimension(m.id) == 4 for m in all_models))
        ):
            raise ValueError("Incomplete set of trajectory comparisons.")
        for m in all_models:
            unsupported = any(
                (dimension(m.id) == 4 and (g.distinct < 5 or g.triples < 8))
                or (m.id.endswith("Slope") and g.triples < 8)
                or (m.id.startswith("quadratic") and (g.triples < 5 or g.distinct < 4))
                for g in self.groups
            )
            if unsupported != (isinstance(m, Skipped) and m.reason == "support"):
                raise ValueError("Inconsistent candidate support.")
        for m in self.fits:
            if len(m.blocks) != len(self.groups):
                raise ValueError("Missing group estimates.")
            m.check(n)
        best = min(m.aic for m in self.fits)
        winner = min(
            (m for m in self.fits if m.aic <= best + 2), key=lambda m: (m.parameters, m.aic)
        )
        changes = [t.estimate(self.scale(lo), self.scale(hi)) for t in winner.blocks]
        effect = changes[-1][0] - (changes[0][0] if len(changes) == 2 else 0)
        if any(c[1] <= 0 for c in changes):
            raise ValueError("Invalid contrast variance.")
        half = 1.959963984540054 * sqrt(fsum(c[1] for c in changes))
        if (
            self.selected != winner.id
            or not isclose(effect, self.effect, abs_tol=1e-9)
            or not isclose(half, self.half, rel_tol=1e-7)
        ):
            raise ValueError("Incorrect selection or common-range contrast.")
        if self.check:
            self.check.verify(self, winner)
        if self.pooled:
            self.pooled.verify(self, winner)
        if self.transfer:
            self.transfer.verify(self)
        if self.external:
            if (
                not self.check
                or len(self.external) != len(self.groups)
                or sum(a.observations + a.missing + a.outside for a in self.external) > 10000
            ):
                raise ValueError("Invalid validation cohort.")
            for a in self.external:
                a.verify()
        return self

    @property
    def label(self):
        return (
            "Overall"
            if len(self.groups) == 1
            else f"{self.groups[1].name} minus {self.groups[0].name}"
        )

    def select(self, index):
        arm, i = divmod(index, 11)
        g = self.groups[arm]
        t = g.first + (g.last - g.first) * i / 10
        fit = next(m for m in self.fits if m.id == self.selected)
        mean, var = fit.blocks[arm].estimate(self.scale(t))
        mean += self.center
        half = 1.959963984540054 * sqrt(var)
        return (
            f"{g.name} · {self.time} {t:.6g}",
            f"Fitted {self.outcome} {mean:.6g} (95% CI {mean - half:.6g} to {mean + half:.6g})",
        )
