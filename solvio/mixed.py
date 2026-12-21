"""Reconstruct a random-intercept REML fit from grouped sufficient statistics."""

from math import fsum, isclose, log, log1p, sqrt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Real = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e40, le=1e40)]
Size = Annotated[int, Field(strict=True, ge=0, le=10000)]


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Visit(Summary):
    n: Annotated[Size, Field(ge=3)]
    mean: Real
    terminal: Size


class Moments(Summary):
    # Sums and cross-products of participant totals at a common observation count.
    last: list[Size] = Field(min_length=3, max_length=40)
    m: Annotated[Size, Field(ge=1, le=40)]
    n: Annotated[Size, Field(ge=1)]
    x: Real
    y: Real
    xx: Real
    xy: Real
    yy: Real


class Arm(Summary):
    name: str = Field(min_length=1, max_length=48, pattern=r"\S")
    visits: list[Visit] = Field(min_length=3, max_length=40)
    buckets: list[Moments] = Field(min_length=1, max_length=40)
    n: Annotated[Size, Field(ge=8)]
    gap: Size
    baselineGap: Real | None
    baselineMeans: tuple[Real, Real] | None
    ss: Real
    base: Real
    change: Real
    v00: Real
    v01: Real
    v11: Real

    def totals(self, times, center):
        if len(self.visits) != len(times) or self.visits[0].n != self.n or self.ss < 0:
            raise ValueError("Incomplete baseline or invalid follow-up.")
        final = self.visits[-1]
        if (self.baselineGap is not None) != (min(final.n, final.terminal) >= 3):
            raise ValueError("Invalid baseline comparison.")
        if self.baselineMeans is None:
            if self.baselineGap is not None:
                raise ValueError("Missing baseline summaries.")
        else:
            lost, retained = self.baselineMeans
            if (
                self.baselineGap is None
                or not close(lost - retained, self.baselineGap)
                or not close(
                    (lost * final.terminal + retained * final.n) / self.n, self.visits[0].mean
                )
            ):
                raise ValueError("Invalid baseline means.")
        if any(
            len(b.last) != len(times) or sum(b.last) != b.n or any(b.last[: b.m - 1])
            for b in self.buckets
        ):
            raise ValueError("Inconsistent final visit counts.")
        if sum(sum(b.last[b.m :]) for b in self.buckets) != self.gap:
            raise ValueError("Incorrect number returning after a gap.")
        prior = gaps = 0
        for j, v in enumerate(self.visits):
            ending = sum(b.last[j] for b in self.buckets)
            if v.terminal != prior or v.n + v.terminal > self.n or ending > v.n:
                raise ValueError("Invalid loss of follow-up.")
            prior += ending
            gaps += self.n - v.n - v.terminal
        if final.n + final.terminal != self.n or not (
            self.gap <= gaps <= self.gap * (len(times) - 2)
        ):
            raise ValueError("Inconsistent visit gaps.")
        buckets = self.buckets
        if (
            sum(b.n for b in buckets) != self.n
            or len({b.m for b in buckets}) != len(buckets)
            or any(
                b.m > len(times)
                or b.xx < 0
                or b.yy < 0
                or b.x < 0
                or b.x > b.n * b.m
                or b.x**2 > b.n * b.xx + 1e-7
                or b.y**2 > b.n * b.yy * (1 + 1e-9) + 1e-7
                or b.xy**2 > b.xx * b.yy * (1 + 1e-9) + 1e-7
                for b in buckets
            )
        ):
            raise ValueError("Invalid participant moments.")
        n = sum(v.n for v in self.visits)
        x = fsum(t * v.n for t, v in zip(times, self.visits, strict=True))
        y = fsum((v.mean - center) * v.n for v in self.visits)
        if (
            sum(b.n * b.m for b in buckets) != n
            or not close(x, fsum(b.x for b in buckets))
            or abs(y - fsum(b.y for b in buckets)) > 1e-7 * max(1, sqrt(n * self.ss))
        ):
            raise ValueError("Visit totals disagree with grouped measurements.")
        xx = fsum(t * t * v.n for t, v in zip(times, self.visits, strict=True))
        xy = fsum(t * (v.mean - center) * v.n for t, v in zip(times, self.visits, strict=True))
        return n, x, y, xx, xy, self.ss

    def solve(self, total, r):
        # Orthogonally separate within-participant deviations from participant
        # means. Only the latter depend on the random-intercept variance.
        n, x, y, xx, xy, yy = total
        w = [b.m / (1 + r * b.m) for b in self.buckets]

        def weighted(values):
            return fsum(s * v for s, v in zip(w, values, strict=True))

        def within(value, key):
            return value - fsum(getattr(b, key) / b.m for b in self.buckets)

        a = weighted(b.n for b in self.buckets)
        mx = weighted(b.x / b.m for b in self.buckets) / a
        my = weighted(b.y / b.m for b in self.buckets) / a
        vx = within(xx, "xx") + weighted(b.xx / b.m**2 for b in self.buckets) - a * mx**2
        cov = within(xy, "xy") + weighted(b.xy / b.m**2 for b in self.buckets) - a * mx * my
        vy = within(yy, "yy") + weighted(b.yy / b.m**2 for b in self.buckets) - a * my**2
        if vx <= 0:
            raise ValueError("Unidentifiable slope.")
        slope = cov / vx
        logdet = log(a * vx) + fsum(b.n * log1p(r * b.m) for b in self.buckets)
        return (
            vy - cov * slope,
            logdet,
            (my - mx * slope, slope, 1 / a + mx**2 / vx, -mx / vx, 1 / vx),
        )


def close(a, b):
    return isclose(a, b, rel_tol=1e-6, abs_tol=1e-8)


class MixedFigure(Summary):
    kind: Literal["mixed"]
    time: str = Field(min_length=1, max_length=64, pattern=r"\S")
    outcome: str = Field(min_length=1, max_length=64, pattern=r"\S")
    times: list[Real] = Field(min_length=3, max_length=40)
    center: Real
    delta: Annotated[Real, Field(gt=0, le=1e12)]
    noise: Annotated[Real, Field(gt=0)]
    random: Annotated[Real, Field(ge=0)]
    arms: list[Arm] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def verify(self):
        if sorted(set(self.times)) != self.times or len({a.name for a in self.arms}) != len(
            self.arms
        ):
            raise ValueError("Check scheduled times and groups.")
        span = self.times[-1] - self.times[0]
        xs = [(t - self.times[0]) / span for t in self.times]
        if any(not 0 <= x <= 1 for x in xs) or not self.random <= self.noise * 2**20:
            raise ValueError("Invalid time or variance range.")
        totals = [a.totals(xs, self.center) for a in self.arms]
        if abs(fsum(row[2] for row in totals)) > 1e-7 * max(
            1, sqrt(sum(g.ss for g in self.arms) * sum(row[0] for row in totals))
        ):
            raise ValueError("Incorrect outcome center.")
        df = sum(row[0] - 2 for row in totals)

        def objective(r, check=False):
            solutions = [a.solve(t, r) for a, t in zip(self.arms, totals, strict=True)]
            noise = fsum(s[0] for s in solutions) / df
            if noise <= 0:
                raise ValueError("Degenerate mixed model.")
            if check:
                if not close(noise, self.noise):
                    raise ValueError("Residual variance differs from reconstructed fit.")
                for arm, (_, _, (base, slope, v00, v01, v11)) in zip(
                    self.arms, solutions, strict=True
                ):
                    if not (
                        close(base + self.center, arm.base)
                        and close(arm.change, slope)
                        and arm.v11 > 0
                        and arm.v00 * arm.v11 > arm.v01**2
                        and close(arm.v00, noise * v00)
                        and close(arm.v01, noise * v01)
                        and close(arm.v11, noise * v11)
                    ):
                        raise ValueError(
                            "Mixed estimates or covariance differ from reconstructed fit."
                        )
            return df * log(noise) + fsum(s[1] for s in solutions)

        ratio = self.random / self.noise
        actual = objective(ratio, True)
        # Check optimality without using the browser's analytic score equation.
        step = (1 + ratio) * 1e-4
        grid = [0, max(0, ratio - step), ratio + step, *[2.0**i for i in range(-15, 21)]]
        if min(map(objective, grid)) < actual - 1e-9 * df:
            raise ValueError("Variance ratio fails the restricted likelihood check.")
        return self

    def contrast(self):
        a = self.arms[0]
        if len(self.arms) == 1:
            return "Overall", a.change, a.v11
        b = self.arms[1]
        return f"{b.name} minus {a.name}", b.change - a.change, b.v11 + a.v11

    def select(self, index):
        j, i = divmod(index, len(self.times))
        g = self.arms[j]
        t = self.times[i]
        x = (t - self.times[0]) / (self.times[-1] - self.times[0])
        v = g.visits[i]
        return (
            f"{g.name} · {self.time} {t:g}",
            f"{v.n}/{g.n} observed, mean {v.mean:.5g}, fitted {g.base + g.change * x:.5g}, {v.terminal} past last observation",
        )
