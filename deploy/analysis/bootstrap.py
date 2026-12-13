"""Exploratory percentile bootstrap for independent rows.

Read one JSON array from stdin. Each row is [value] or [before, after].
Skip incomplete rows (null). For paired change, resample whole differences.
"""

import json
import random
import sys
from statistics import fmean, median, quantiles


def analyze(rows, operation, seed):
    paired = operation == "paired_change"
    if operation not in ("bootstrap_mean", "bootstrap_median", "paired_change"):
        raise ValueError("Unknown method")
    if not all(isinstance(row, list) and len(row) == (2 if paired else 1) for row in rows):
        raise ValueError("Unexpected input shape")
    values = [row[1] - row[0] if paired else row[0] for row in rows if None not in row]
    n = len(values)
    if not 2 <= n <= 2000:
        raise ValueError("Expected 2 to 2000 complete rows")
    statistic = median if operation == "bootstrap_median" else fmean
    rng = random.Random(seed)
    estimates = [statistic(rng.choices(values, k=n)) for _ in range(2000)]
    cuts = quantiles(estimates, n=40, method="inclusive")
    return {
        "included": n,
        "excluded": len(rows) - n,
        "estimate": statistic(values),
        "interval95": [cuts[0], cuts[-1]] if cuts[0] < cuts[-1] else None,
    }


if __name__ == "__main__":
    result = analyze(json.load(sys.stdin), "bootstrap_mean", 42)
    print(json.dumps(result, allow_nan=False))
