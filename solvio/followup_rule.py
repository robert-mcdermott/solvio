"""Portable second-round planner. Inputs are already approved, complete numeric pairs."""

import hashlib
import json
import math
from bisect import bisect_left, bisect_right
from itertools import combinations
from statistics import median


def opposite(a, b):
    return min(abs(a), abs(b)) > 1e-12 and (a < 0) != (b < 0)


def contrasts(output, refit, other):
    levels = output["series"]
    checks = output["checks"]
    for k, (i, j) in enumerate(combinations(range(len(levels)), 2)):
        mean = output["metrics"][k][0]
        reasons = []
        if other and opposite(mean, other["metrics"][k][0]):
            reasons.append("cohort")
        if refit and opposite(mean, refit["metrics"][k][0]):
            reasons.append("omission")
        if opposite(mean, checks[5 * i] - checks[5 * j]):
            reasons.append("median")
        if min(levels[i][0], levels[j][0]) >= 5 and opposite(
            mean, checks[5 * i + 4] - checks[5 * j + 4]
        ):
            reasons.append("trimmed")
        if reasons:
            yield dict(pair=[i, j], contrast=k, reasons=reasons)


def group_plan(rows, output, refit, other):
    conflicts = list(contrasts(output, refit, other))
    if not conflicts:
        return dict(status="stable"), []
    # Prioritize the same discordant contrast in both populations. Never choose
    # the largest estimate, smallest p-value or most favorable follow-up.
    chosen = next((c for c in conflicts if "cohort" in c["reasons"]), conflicts[0])
    i, j = chosen["pair"]
    info = dict(chosen, conflicts=len(conflicts))
    if min(output["series"][k][0] for k in (i, j)) < 5:
        return dict(info, status="sparse"), []
    pair = [(v, int(g == j)) for v, g in rows if g in (i, j)]
    ordered = sorted(v for v, _ in pair)
    if len(set(ordered)) < 3:
        return dict(info, status="sparse"), []
    # One-based pooled midranks. Keep the observation order and all ties.
    ranks = [[(bisect_left(ordered, v) + bisect_right(ordered, v) + 1) / 2, g] for v, g in pair]
    return dict(info, status="planned"), [("ranks", ranks)]


def curve_plan(rows, output, refit, other):
    slope = output["metrics"][0][3]
    reasons = []
    if other and opposite(slope, other["metrics"][0][3]):
        reasons.append("cohort")
    if refit and opposite(slope, refit["metrics"][0][3]):
        reasons.append("omission")
    if opposite(slope, output["checks"][2]):
        reasons.append("rank")
    if len(output["checks"]) > 3:
        reasons.append("curvature")
    if not reasons:
        return dict(status="stable"), []
    pivot = median(x for _, x in rows)
    info = dict(pivot=pivot, reasons=reasons)
    parts = [
        ("lower", [r for r in rows if r[1] <= pivot]),
        ("upper", [r for r in rows if r[1] > pivot]),
    ]
    for _, part in parts:
        if len(part) < 12 or len({x for _, x in part}) < 5 or len({y for y, _ in part}) < 3:
            return dict(info, status="sparse"), []
    return dict(info, status="planned"), parts


def plan(steps, inputs, results):
    """Build one bounded round only after primary and case-deletion jobs finish."""
    if not len(steps) == len(inputs) == len(results):
        raise ValueError("Incomplete first round")
    omissions = {
        s["parent"]: r["output"] for s, r in zip(steps, results, strict=True) if "parent" in s
    }
    decisions, jobs = {}, []
    for k, step in enumerate(steps):
        if "follow" in step:
            raise ValueError("Nested investigation")
        if "parent" in step:
            continue
        spec = step["selection"]
        if not spec.get("robust") or not spec.get("verify_r"):
            raise ValueError("Requires verified alternatives")
        other = results[1 - k]["output"] if "cohort" in step else None
        rows = json.loads(inputs[k])
        choose = group_plan if spec["method"] == "groups" else curve_plan
        decision, parts = choose(rows, results[k]["output"], omissions.get(k), other)
        decisions[k] = decision
        for kind, data in parts:
            payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
            selection = dict(
                spec, included=len(data), excluded=spec["excluded"] + len(rows) - len(data)
            )
            child = dict(
                step,
                parent=k,
                follow=kind,
                selection=selection,
                sha256=hashlib.sha256(payload.encode()).hexdigest(),
            )
            if kind == "ranks":
                child["levels"] = [step["levels"][i] for i in decision["pair"]]
                child["labels"] = ["Pooled rank of " + step["labels"][0], step["labels"][1]]
            jobs.append((child, payload))
    return decisions, jobs


def verify_rank(original, pair, output):
    """Independently count strict wins plus half ties on the original measurement scale."""
    left = [v for v, g in original if g == pair[0]]
    right = sorted(v for v, g in original if g == pair[1])
    wins = sum(bisect_left(right, v) + bisect_right(right, v) for v in left)
    probability = wins / (2 * len(left) * len(right))
    estimate = 0.5 + output["metrics"][0][0] / (len(left) + len(right))
    if not math.isclose(probability, estimate, abs_tol=1e-12, rel_tol=0):
        raise ValueError("Rank comparison differs from the original observations")
