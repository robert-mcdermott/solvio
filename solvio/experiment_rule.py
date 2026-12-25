"""Standalone, replayable experiment menu. The model only sees qualitative diagnostics."""

import hashlib
import json
from collections import defaultdict

PROMPT = """The researcher wants one more experiment to test if a verified direction is sensitive to
extremes or population differences. You are choosing the next analysis, not interpreting it.
The options are feasible on the original data and have not been run. Each signal is observed:
median, trimmed, rank, ordering, omission and cohort mean the primary direction REVERSED
against that check. An unusual_observation alone only indicates a large deviation.
local_reversal and local_rank_disagreement indicate conflicting within-range trends.
curvature indicates lower cross-validated error with a quadratic.
Choose the most informative untried test for a reversal. Prefer concordant warning signs
over an isolated outlier. If none addresses an observed concern, stop.
cap limits both outcome tails while preserving every row. It tests mean or slope sensitivity
to extreme outcomes, particularly when central summaries and pairwise ordering disagree
with the mean. interior tests whether extreme predictors drive local or nonlinear trends.
overlap compares conflicting cohort slopes over their common predictor range.
Return only JSON with a single integer choice, the one-based index in options (0 to stop).
Do not invent options, report results, or supply code."""


def bounds(values):
    ordered = sorted(values)
    k = len(ordered) // 10
    return ordered[k], ordered[-1 - k]


def derive(step, rows, parent, kind, interval=None):
    spec = step["selection"]
    grouped = spec["method"] == "groups"
    groups = defaultdict(list)
    for y, x in rows:
        groups[x if grouped else None].append(y)
    if kind == "cap":
        if min(map(len, groups.values())) < 10:
            return
        limits = {key: bounds(values) for key, values in groups.items()}
        if any(lo >= hi for lo, hi in limits.values()):
            return
        data = []
        for y, x in rows:
            lo, hi = limits[x if grouped else None]
            data.append([min(hi, max(lo, y)), x])
    else:
        lo, hi = interval or bounds(x for _, x in rows)
        data = [row for row in rows if lo <= row[1] <= hi]
        if len(data) < 12 or len({x for _, x in data}) < 5:
            return
    if data == rows or len({y for y, _ in data}) < 3:
        return
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False)
    if len(payload) > 240000:
        return
    selection = dict(spec, included=len(data), excluded=spec["excluded"] + len(rows) - len(data))
    child = dict(
        step,
        selection=selection,
        parent=parent,
        follow=kind,
        experiment=True,
        sha256=hashlib.sha256(payload.encode()).hexdigest(),
    )
    return child, payload


def menu(steps, inputs, results):
    """Choose the same transformation for both cohorts. Never use derived rows as primary."""
    if not len(steps) == len(results) == len(inputs) or any("experiment" in s for s in steps):
        raise ValueError("Incomplete investigation")
    primary = [k for k, s in enumerate(steps) if "parent" not in s]
    matched = "cohort" in steps[0]
    options, jobs = [], []
    for indices in [primary] if matched else [[k] for k in primary]:
        signals = set()
        for k in indices:
            r = results[k]
            signals.update(r["finding"].get("reasons", []))
            if r["decision"]["status"] == "refit":
                signals.add("unusual_observation")
            local = []
            for s, result in zip(steps, results, strict=True):
                if s.get("parent") == k and s.get("follow") == "ranks":
                    delta = r["output"]["metrics"][r["finding"]["contrast"]][0]
                    ranks = result["output"]["metrics"][0][0]
                    if delta * ranks < 0:
                        signals.add("ordering")
                if s.get("parent") != k or s.get("follow") not in ("lower", "upper"):
                    continue
                out = result["output"]
                slope = out["metrics"][0][3]
                local.append(slope)
                if slope * out["checks"][2] < 0:
                    signals.add("local_rank_disagreement")
            if len(local) == 2 and local[0] * local[1] < 0:
                signals.add("local_reversal")
        if not signals:
            continue
        method = steps[indices[0]]["selection"]["method"]
        rows = [json.loads(inputs[k]) for k in indices]
        experiments = {"cap": None}
        if method == "curve":
            experiments["interior"] = None
            if matched:
                ranges = [[x for _, x in table] for table in rows]
                experiments["overlap"] = (max(map(min, ranges)), min(map(max, ranges)))
        for kind, interval in experiments.items():
            group = [
                derive(steps[k], table, k, kind, interval)
                for k, table in zip(indices, rows, strict=True)
            ]
            if all(group):
                options.append(
                    dict(analysis=method, test=kind, signals=sorted(signals), matched=matched)
                )
                jobs.append(group)
    return options, jobs


def reconstruct(steps, inputs, results, trial):
    options, jobs = menu(steps, inputs, results)
    choice = trial["choice"]
    if (
        trial["options"] != options
        or type(choice) is not int
        or not 0 <= choice <= len(jobs)
        or (trial["status"] == "selected") != bool(choice)
        or trial["status"]
        not in ("selected", "stop", "unavailable", "ineligible", "interrupted", "policy", "invalid")
        or (trial["status"] == "ineligible") != (not options)
    ):
        raise ValueError("Different experiment decision")
    return jobs[choice - 1] if choice else []
