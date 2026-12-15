"""Evaluate reviewed trial lookups and passage suggestions on frozen records."""

import hashlib
import json

from django.conf import settings

from solvio.evidence import trial
from solvio.sources import TRIALS
from solvio.trial_comparison import comparison

from .investigations import cost, rate, run_case

FIXTURE = settings.ROOT / "benchmarks" / "trial_investigations.json"


def normalize(record):
    if record["kind"] != TRIALS:
        return record
    return trial(
        {
            "protocolSection": {
                "identificationModule": {"nctId": record["key"], "briefTitle": record["title"]},
                "descriptionModule": {"briefSummary": record["excerpt"]},
                "outcomesModule": {"primaryOutcomes": record["primaryOutcomes"]},
            }
        }
    )


def score(expected, turn, row):
    """Check the selected study separately from the saved comparison and its quotes."""
    plan = turn.plan
    link = plan.get("registration", {})
    selected = [turn.sources[n - 1]["key"] for n in link.get("citations", [])]
    decisions = [plan[k] for k in ("decision", "nextDecision") if k in plan]
    stop = plan.get("stopReason")
    gap = decisions[-1].get("gap") if stop == "clarify" else None
    data = comparison(plan, turn.sources, turn.searches)
    target = expected.get("id")
    matched = expected["stop"] == "matched"
    checks = {
        "stop": row["status"] == "complete" and stop == expected["stop"],
        "registry": link.get("id") == target
        and sum(s["kind"] == TRIALS for s in row["searches"]) == int(bool(target)),
        "paper": selected == ([expected["paper"]] if target else []),
    }
    checks["comparison"] = (
        data is not None and checks["paper"] and turn.sources[data["registry"] - 1]["key"] == target
        if matched
        else data is None
    )
    if "gap" in expected:
        checks["clarification"] = gap == expected["gap"]
    paper = None
    if matched:
        if checks["comparison"] and checks["registry"]:
            paper = data["papers"][0]
        for field in ("primary", "window"):
            quote = paper["passages"][paper[field] - 1] if paper and paper[field] else None
            # Failure to retrieve a paper cannot earn credit for an absent passage.
            checks[field] = paper is not None and quote == expected[field]
    return {
        **row,
        "actions": [d["action"] for d in decisions],
        "stop": stop,
        "expectedStop": expected["stop"],
        "clarification": gap,
        "retrieved": [source["key"] for source in turn.sources],
        "papers": selected,
        "registration": link.get("id"),
        "comparison": bool(data),
        "passages": {k: paper[k] for k in ("primary", "window")} if paper else None,
        "checks": checks,
        "passed": all(checks.values()),
    }


def summarize(rows):
    calls = [c for row in rows for c in row["calls"]]
    searches = [s for row in rows for s in row["searches"]]
    totals = {"passed": rate(sum(row["passed"] for row in rows), len(rows))}
    for name in ("stop", "registry", "paper", "comparison", "clarification", "primary", "window"):
        values = [row["checks"][name] for row in rows if name in row["checks"]]
        totals[name] = rate(sum(values), len(values))
    return {
        **totals,
        "searches": len(searches),
        "outages": sum(s["count"] is None for s in searches),
        "unavailableDecisions": sum("unavailable" in row["actions"] for row in rows),
        "modelCalls": len(calls),
        "estimatedUsd": cost(calls),
        "elapsedMs": round(sum(row["elapsedMs"] for row in rows), 3),
    }


async def evaluate(route=None, case_id=None):
    data = FIXTURE.read_bytes()
    results = []
    for case in json.loads(data):
        if case_id is not None and case_id != case["id"]:
            continue
        case["records"] = [normalize(r) for r in case["records"]]
        turn, _, row = await run_case(case, "multiStep", route)
        results.append(score(case["expected"], turn, row))
    if not results:
        raise ValueError("Unknown benchmark case")
    return {
        "suite": "trials",
        "fixtureSha256": hashlib.sha256(data).hexdigest(),
        "route": route.public() if route else None,
        "summary": summarize(results),
        "results": results,
    }
