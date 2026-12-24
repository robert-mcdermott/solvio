"""Recompute a Solvio descriptive workflow with standard-library Python 3.12+.

Run with uv run --no-project workflow.py original.csv
Use the unchanged CSV or TSV downloaded from the data library.
"""

import csv
import hashlib
import io
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

# Positions are one-based. A zero second position means the step uses one field.
PLAN = None


def describe(values):
    if not values:
        return None
    lo, hi = min(values), max(values)
    q1, median, q3 = (
        statistics.quantiles(values, n=4, method="inclusive") if len(values) > 1 else [lo, lo, lo]
    )
    return {
        "min": lo,
        "max": hi,
        "mean": statistics.fmean(values),
        "sampleSD": statistics.stdev(values) if len(values) > 1 else None,
        "q1": q1,
        "median": median,
        "q3": q3,
    }


def clean(cell):
    value = cell.strip()
    return None if value.upper() in {"", "NA", "N/A", "NULL"} else value


def calculate(rows, op, x, y):
    a = [r[x - 1] for r in rows]
    b = [r[y - 1] for r in rows] if y else []
    mask = [v is not None and (op != "scatter" or b[i] is not None) for i, v in enumerate(a)]
    step = {
        "operation": op,
        "observed": sum(mask),
        "mask": hashlib.sha256(bytes(mask)).hexdigest(),
    }
    if op == "counts":
        counts = Counter(v for v in a if v is not None)
        step["counts"] = counts.most_common()
    elif op == "summary":
        step["statistics"] = describe([float(v) for v in a if v is not None])
    elif op == "groups":
        # Keep an unlabeled group. Only missing measurements reduce the denominator.
        groups = []
        labels = list(dict.fromkeys(v for v in b if v is not None))
        if None in b:
            labels.append(None)
        for label in labels:
            values = [v for v, g in zip(a, b, strict=True) if g == label]
            valid = [float(v) for v in values if v is not None]
            groups.append([label, len(values), len(valid), describe(valid)])
        step["groups"] = groups
    elif op == "scatter":
        xs = [float(v) for v, ok in zip(a, mask, strict=True) if ok]
        ys = [float(v) for v, ok in zip(b, mask, strict=True) if ok]
        both = sum(x is None and y is None for x, y in zip(a, b, strict=True))
        step["missingXOnly"] = a.count(None) - both
        step["missingYOnly"] = b.count(None) - both
        step["missingBoth"] = both
        step["pearson"] = step["spearman"] = None
        if len(set(xs)) > 1 and len(set(ys)) > 1:
            step["pearson"] = statistics.correlation(xs, ys)
            step["spearman"] = statistics.correlation(xs, ys, method="ranked")
    else:
        raise ValueError("Unsupported operation")
    return mask, step


def sensitivity(rows, steps, plan):
    """Use original category order and mark absent group means as unavailable."""
    if all(step["observed"] == len(rows) for step in steps):
        return None
    estimates = []
    for original, spec in zip(steps, plan["steps"], strict=True):
        if not rows or original["observed"] == len(rows):
            estimates.append(None)
            continue
        _, restricted = calculate(rows, *spec)
        match original["operation"]:
            case "summary":
                estimate = {"mean": restricted["statistics"]["mean"]}
            case "counts":
                counts = dict(restricted["counts"])
                estimate = {
                    "counts": [
                        {"value": value, "count": counts.get(value, 0)}
                        for value, _ in original["counts"]
                    ]
                }
            case "groups":
                means = {
                    value: (n, summary["mean"]) for value, _, n, summary in restricted["groups"]
                }
                groups = []
                for value, *_ in original["groups"]:
                    count, mean = means.get(value, (0, None))
                    groups.append({"value": value, "observed": count, "mean": mean})
                estimate = {"groups": groups}
            case "scatter":
                estimate = {key: restricted[key] for key in ("pearson", "spearman")}
        estimates.append(estimate)
    return {"rows": len(rows), "estimates": estimates}


def analyze(path, plan):
    with Path(path).open("rb") as handle:
        raw = handle.read(1048577)
    if len(raw) > 1048576 or hashlib.sha256(raw).hexdigest() != plan["sha256"]:
        raise ValueError("The file fingerprint differs from the workflow input.")
    delimiter = {"csv": ",", "tsv": "\t"}[plan["format"]]
    reader = csv.reader(
        io.StringIO(raw.decode("utf-8-sig"), newline=None), delimiter=delimiter, strict=True
    )
    header = [v.strip() for v in next(reader)]
    if not 1 <= len(header) <= 100 or not 2 <= len(plan["steps"]) <= 4:
        raise ValueError("Unsupported table or workflow size")
    rows = []
    for row in reader:
        if not row and len(header) == 1:
            row = [""]
        if len(row) != len(header) or len(rows) >= min(10000, 100000 // len(header)):
            raise ValueError("Unexpected row width or count")
        rows.append([clean(v) for v in row])
    shared = [True] * len(rows)
    steps = []
    for op, x, y in plan["steps"]:
        if not (1 <= x <= len(header) and 0 <= y <= len(header) and x != y):
            raise ValueError("Invalid column position")
        if bool(y) != (op in {"scatter", "groups"}):
            raise ValueError("Invalid column count")
        mask, step = calculate(rows, op, x, y)
        step["fields"] = [header[i - 1] for i in (x, y) if i]
        steps.append(step)
        shared = [s and keep for s, keep in zip(shared, mask, strict=True)]
    common = [row for row, keep in zip(rows, shared, strict=True) if keep]
    return {
        "rows": len(rows),
        "shared": len(common),
        "steps": steps,
        "sensitivity": sensitivity(common, steps, plan),
    }


if __name__ == "__main__":
    if PLAN is None or len(sys.argv) != 2:
        raise SystemExit("Run the exported workflow.py with the original file as its argument.")
    print(json.dumps(analyze(sys.argv[1], PLAN), indent=2, allow_nan=False))
