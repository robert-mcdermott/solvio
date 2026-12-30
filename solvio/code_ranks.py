"""Whether the interval of a Hodges-Lehmann difference is as wide as it says.

The estimate is the median of all differences between two groups. The ends of its interval are two
of these differences, chosen by a formula that programs often write by hand. A common slip halves
the margin, so that a 95% interval covers about 67%. A second program can make the same slip, and
the two then agree. The file settles it without either of them.
"""

import math
import re
from bisect import bisect_left, bisect_right
from itertools import permutations
from statistics import NormalDist

from .code_contract import same, table

NAMED = re.compile(r"(?i)\bhodges\b|\blehman")
# An interval must reach this share of its margin. The slip leaves about half. A bootstrap interval is
# sound too, but in a small group it can fall short of the formula by up to a third.
SHARE, RESAMPLED = 0.75, 0.65
# The formula is an approximation that needs a few values in each group.
FEWEST = 5


def sample(header, rows, group, column):
    """The numbers of one group, in order."""
    at, where = header.index(column), [(header.index(c), v) for c, v in group.where.items()]
    found = []
    for row in rows:
        if at < len(row) and all(i < len(row) and same(row[i], v) for i, v in where):
            try:
                found.append(float(row[at]))
            except ValueError:
                continue
    return sorted(v for v in found if math.isfinite(v))


def reach(a, b, e):
    """How far each end lies from the middle of all differences a - b, in standard errors.

    None if the estimate is not their median, so that it belongs to other rows or another direction.
    """
    pairs = len(a) * len(b)
    error = math.sqrt(pairs * (len(a) + len(b) + 1) / 12)
    slack = 1e-9 * max(1, abs(a[0]), abs(a[-1]), abs(b[0]), abs(b[-1]))

    def below(d):
        return sum(len(b) - bisect_right(b, x - d + slack) for x in a)

    def above(d):
        return sum(bisect_left(b, x - d - slack) for x in a)

    if below(e.value) > pairs / 2 or above(e.value) > pairs / 2:
        return None
    return min(pairs / 2 - below(e.low), pairs / 2 - above(e.high)) / error


def problems(result, contents):
    """Hodges-Lehmann intervals that are clearly too narrow for the values in the file."""
    chosen = [
        e
        for e in result.estimates
        if None not in (e.low, e.high) and len(e.shuffle) == 1 and NAMED.search(f"{e.name} {e.how}")
    ]
    groups = [g for g in result.groups if g.where]
    if not chosen or len(groups) < 2 or not contents:
        return []
    found, tables = [], {n: table(n, data) for n, data in contents.items()}
    tables = {n: (header, list(rows)) for n, (header, rows) in tables.items()}
    for e in chosen:
        level = e.level or 95
        level = level / 100 if level > 1 else level
        if not 0.5 <= level < 1:
            continue
        reached = []
        for header, rows in tables.values():
            fit = [g for g in groups if {*g.where, *e.shuffle} <= set(header)]
            samples = {tuple(sample(header, rows, g, e.shuffle[0])) for g in fit}
            samples = sorted(s for s in samples if len(s) >= FEWEST)
            reached += [reach(a, b, e) for a, b in permutations(samples, 2)]
        reached = [r for r in reached if r is not None]
        resampled = re.search(r"(?i)bootstrap|resampl", f"{e.name} {e.how} {result.method}")
        needed = RESAMPLED if resampled else SHARE
        # With ties, the same estimate can fit in both directions. Take the better one.
        if reached and max(reached) < needed * NormalDist().inv_cdf((1 + level) / 2):
            covers = 2 * NormalDist().cdf(max(0, *reached)) - 1
            found.append(
                f"{e.name}: the {100 * level:g}% interval is too narrow for the values in the file. It "
                f"covers about {100 * covers:.0f}%. Sort all N = m*n differences. The ends are entries "
                "k and N-k-1, counted from 0, with k = floor(N/2 - z*sqrt(m*n*(m+n+1)/12)). Only N is "
                "halved, and not z times the root."
            )
    return found
