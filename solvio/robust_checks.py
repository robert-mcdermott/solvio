"""Check the generated programs' choices and estimates against the original numeric pairs."""

import math
from itertools import combinations
from statistics import correlation, median


def median_index(n, groups):
    # Largest k with P(Bin(n, .5) < k) <= .025 / groups. Sum from the mode
    # downward to avoid starting from an underflowed probability at large n.
    j = n // 2
    mass = math.exp(
        math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) - n * math.log(2)
    )
    tail = 0.5 - (mass / 2 if n % 2 == 0 else mass)
    while j and tail > 0.025 / groups:
        mass *= j / (n - j + 1)
        tail -= mass
        j -= 1
    return j


def midranks(column):
    ordered = sorted(range(len(column)), key=column.__getitem__)
    ranks = [0.0] * len(column)
    i = 0
    while i < len(column):
        j = i + 1
        while j < len(column) and column[ordered[j]] == column[ordered[i]]:
            j += 1
        for index in ordered[i:j]:
            ranks[index] = (i + j + 1) / 2
        i = j
    return ranks


def association(rows):
    if len(rows) < 6 or any(len(set(col)) < 3 for col in zip(*rows, strict=True)):
        return [len(rows), 0, 0.0]
    y, x = zip(*rows, strict=True)
    return [len(rows), 1, correlation(midranks(x), midranks(y))]


def expected(method, rows, output):
    if method == "groups":
        groups = [[] for _ in output.series]
        for y, code in rows:
            groups[int(code)].append(y)
        values = []
        for group in groups:
            group.sort()
            n = len(group)
            k = median_index(n, len(groups))
            trim = n // 5
            middle = math.fsum(group[trim : n - trim]) / (n - 2 * trim) if trim else 0.0
            values.extend(
                [median(group), k, group[k - 1] if k else 0.0, group[-k] if k else 0.0, middle]
            )
        return values
    values = association(rows)
    linear, quadratic = output.metrics[0][6:8]
    if quadratic < 0.95 * linear and linear > 1e-12 * max(abs(y) for y, _ in rows):
        pivot = median(x for _, x in rows)
        values.extend(
            [
                pivot,
                *association([r for r in rows if r[1] <= pivot]),
                *association([r for r in rows if r[1] > pivot]),
            ]
        )
    return values


def verify(plan, rows, output):
    if not plan.robust:
        if output.checks is not None or output.independent is not None:
            raise ValueError("Unexpected alternative")
        return
    # Reconstruct the comparisons whose signs drive the report, even when both
    # programs return the same result. Exclude only numerical noise at zero.
    if plan.method == "groups":
        means = [
            math.fsum(y for y, g in rows if g == i) / s[0] for i, s in enumerate(output.series)
        ]
        observed = [row[0] for row in output.metrics]
        primary = [a - b for a, b in combinations(means, 2)]
    else:
        x = math.fsum(b for _, b in rows) / len(rows)
        y = math.fsum(a for a, _ in rows) / len(rows)
        slope = math.fsum((a - y) * (b - x) for a, b in rows) / math.fsum(
            (b - x) ** 2 for _, b in rows
        )
        observed = [output.metrics[0][3]]
        primary = [slope]
    if any(
        not math.isclose(a, b, rel_tol=1e-8, abs_tol=1e-12)
        for a, b in zip(observed, primary, strict=True)
    ):
        raise ValueError("Primary contrast differs from the approved observations")
    target = expected(plan.method, rows, output)
    for values in (output.checks, output.independent):
        if (
            not values
            or len(values) != len(target)
            or any(
                not math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
                for a, b in zip(target, values, strict=True)
            )
        ):
            raise ValueError("Alternative differs from the approved observations")
