"""Verify longitudinal ML comparisons using saved whitened normal equations."""

from math import fsum, isclose, log, pi, sqrt, tanh
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .mixed import Real, Size, Summary

Model = Literal["linear", "quadratic", "linearSlope", "quadraticSlope"]
Row = Annotated[list[Real], Field(min_length=2, max_length=4)]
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


class Equation(Summary):
    gram: list[Row] = Field(min_length=3, max_length=4)
    beta: Row
    cov: list[Row] = Field(min_length=2, max_length=3)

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
        if m[0][0] * m[1][1] <= m[0][1] ** 2:
            raise ValueError("Singular time effect.")
        if d == 3:
            a, b, c = m[0][:3]
            e, f = m[1][1:3]
            h = m[2][2]
            if a * (e * h - f * f) - b * (b * h - f * c) + c * (b * f - e * c) <= 0:
                raise ValueError("Singular curvature.")
        for i, row in enumerate(m[:d]):
            if not isclose(dot(row[:d], self.beta), row[d], rel_tol=1e-7, abs_tol=1e-8):
                raise ValueError("Inconsistent trajectory coefficients.")
            for j, cov in enumerate(self.cov):
                if not isclose(dot(row[:d], cov) / noise, float(i == j), abs_tol=1e-6):
                    raise ValueError("Inconsistent trajectory covariance.")
        return m[d][d] - dot(m[d][:d], self.beta)

    def estimate(self, x, z=None):
        row = [1, x, x * x] if z is None else [0, z - x, z * z - x * x]
        row = row[: len(self.beta)]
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
        return len(self.blocks) * (3 if self.id.startswith("quadratic") else 2) + (
            4 if self.id.endswith("Slope") else 2
        )

    def check(self, n):
        slope = self.id.endswith("Slope")
        d = 3 if self.id.startswith("quadratic") else 2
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


class Trajectory(Summary):
    kind: Literal["trajectory"]
    time: Name
    outcome: Name
    center: Real
    omitted: Size
    groups: list[Group] = Field(min_length=1, max_length=2)
    fits: list[Candidate] = Field(min_length=1, max_length=4)
    skipped: list[Skipped] = Field(max_length=3)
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
        if len(all_models) != 4 or len({m.id for m in all_models}) != 4:
            raise ValueError("Incomplete set of trajectory comparisons.")
        for m in all_models:
            unsupported = any(
                (m.id.endswith("Slope") and g.triples < 8)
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
