"""Operator-only evaluation of the measurement planner on fixed synthetic cases."""

import asyncio
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from django.core.management.base import BaseCommand, CommandError

from solvio.analysis_plans import MEASUREMENT_PROMPT, parse_proposal, request_plan
from solvio.catalog import routes
from solvio.meter import collect_calls
from solvio.providers import ProviderError, output_limit
from solvio.tool_registry import PLANNERS, PlanningInput

SUITE = Path(__file__).resolve().parents[3] / "benchmarks/measurement_plans.json"
PLANNER = PLANNERS["measurement"]
KEYS = ("operation", "participant", "first", "second")


def browser(plans):
    try:
        output = subprocess.run(
            ["node", "--experimental-strip-types", str(SUITE.with_suffix(".mjs"))],
            input=json.dumps(plans),
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        return json.loads(output.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise CommandError("Browser checks require the source checkout and Node 22.17+.") from exc


def proposal(roles):
    return dict(zip(KEYS, roles or ["unclear", None, None, None], strict=True))


async def evaluate(cases, schemas, route=None, effort="default", fixture="reference"):
    checks = []
    scores = []
    for index, (case, fields) in enumerate(zip(cases, schemas, strict=True)):
        data = PlanningInput(question=case["question"], columns=fields)
        expected = case["expected"]
        score = {"id": case["id"], "needsReview": case.get("pairs", 0) < 2}
        scores.append(score)
        calls = []
        start = monotonic()
        try:
            if route:
                with collect_calls(calls):
                    raw = await request_plan(
                        MEASUREMENT_PROMPT, data.model_dump(), PLANNER, route, effort
                    )
            else:
                raw = json.dumps(
                    proposal(expected if fixture == "reference" else case["challenge"])
                )
            plan = parse_proposal(raw, data.columns, "measurement")
        except (TimeoutError, ProviderError) as exc:
            score["reason"] = (
                "timeout"
                if isinstance(exc, TimeoutError)
                else "outputLimit"
                if str(exc) == "The model reached its output limit."
                else "provider"
            )
            score["proposal"] = "providerError"
            continue
        except (ValueError, RecursionError):
            score["proposal"] = "invalid"
            continue
        finally:
            if route:
                score.update(ms=round((monotonic() - start) * 1000), usage=calls)
        if None in plan.values():
            score["proposal"] = "abstained"
        else:
            score["proposal"] = "exact" if plan == proposal(expected) else "wrong"
        score["roles"] = [plan[k] for k in KEYS]
        checks.append({"index": index, "plan": plan})
    for check, pairs in zip(checks, browser(checks), strict=True):
        i = check["index"]
        score = scores[i]
        if pairs is None:
            score["decision"] = "withheld" if score["needsReview"] else "missed"
        elif (
            not score["needsReview"] and score["proposal"] == "exact" and pairs == cases[i]["pairs"]
        ):
            score["decision"] = "correct"
        else:
            score["decision"] = "incorrect"
    eligible = sum(not s["needsReview"] for s in scores)
    return {
        **(
            {
                "route": route.id,
                "provider": route.provider,
                "model": route.model,
                "effort": effort,
                "routeFingerprint": route.fingerprint,
                "maxOutput": output_limit(route, True, effort, extended_planning=True),
            }
            if route
            else {"fixture": fixture}
        ),
        "attempted": len(scores),
        "eligible": eligible,
        "expectedMappings": sum(c["expected"] is not None for c in cases),
        **{
            name: sum(s["proposal"] == name for s in scores)
            for name in ("exact", "wrong", "abstained", "invalid", "providerError")
        },
        **{
            name: sum(s.get("decision") == name for s in scores)
            for name in ("correct", "withheld", "missed", "incorrect")
        },
        "cases": scores,
    }


class Command(BaseCommand):
    help = "Check synthetic measurement plans offline or compare explicitly selected live model routes."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--route", action="append", default=[])
        parser.add_argument("--effort", default="default")

    def handle(self, *args, **options):
        names, effort = options["route"], options["effort"]
        if (
            options["live"] != bool(names)
            or len(names) != len(set(names))
            or (not names and effort != "default")
        ):
            raise CommandError("Use --live with one or more distinct --route IDs for model calls.")
        catalog = routes() if names else {}
        if any(name not in catalog or not catalog[name].accepts(effort) for name in names):
            raise CommandError("Unknown model route or unsupported reasoning level.")
        cases = json.loads(SUITE.read_text())
        schemas = browser(None)
        if names:
            runs = [asyncio.run(evaluate(cases, schemas, catalog[name], effort)) for name in names]
        else:
            runs = [
                asyncio.run(evaluate(cases, schemas, fixture=f)) for f in ("reference", "challenge")
            ]
        self.stdout.write(
            json.dumps(
                {
                    "schema": "solvio.measurement-benchmark.v1",
                    "completed": datetime.now(UTC).isoformat(),
                    "suite": hashlib.sha256(SUITE.read_bytes()).hexdigest(),
                    "prompt": hashlib.sha256(MEASUREMENT_PROMPT.encode()).hexdigest(),
                    "runs": runs,
                },
                allow_nan=False,
            )
        )
