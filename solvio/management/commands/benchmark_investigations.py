"""Compare fixed and adaptive investigations on a frozen synthetic corpus."""

import asyncio
import json

from django.core.management.base import BaseCommand, CommandError

from solvio.catalog import routes
from solvio.management.investigations import compare


def display(value):
    if isinstance(value, dict):
        return f"{value['hits']}/{value['total']}" if value["total"] else "n/a"
    return str(value) if value is not None else "unknown"


class Command(BaseCommand):
    help = "Replay paired synthetic investigations offline. Only --route calls a model."

    def add_arguments(self, parser):
        parser.add_argument("--route", help="Use a configured model. May incur charges.")
        parser.add_argument("--reasoning", default="default", help="Answer reasoning level")
        parser.add_argument("--case", help="Run one named fixture")
        parser.add_argument("--json", action="store_true", help="Emit full traces as JSON")

    def handle(self, *args, **options):
        route = None
        reasoning = options["reasoning"]
        if options["route"] is not None:
            route = routes().get(options["route"])
            if not route or not route.accepts(reasoning):
                raise CommandError("Unknown or disabled model or unsupported reasoning level.")
        elif reasoning != "default":
            raise CommandError("Reasoning requires --route.")
        try:
            report = asyncio.run(compare(route, reasoning, options["case"]))
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if options["json"]:
            self.stdout.write(json.dumps(report, indent=2))
            return
        self.stdout.write(
            f"{route.id} / {route.model} / {reasoning}" if route else "Offline scripted replay"
        )
        fixed, adaptive = report["summary"]["fixed"], report["summary"]["adaptive"]
        self.stdout.write(f"{'Metric':<24}{'Fixed':>14}{'Adaptive':>14}")
        for name in fixed:
            self.stdout.write(f"{name:<24}{display(fixed[name]):>14}{display(adaptive[name]):>14}")
        pairs = report["pairs"]
        self.stdout.write(
            f"Both passed {pairs['both']} · fixed only {pairs['fixedOnly']} · "
            f"adaptive only {pairs['adaptiveOnly']} · neither {pairs['neither']}"
        )
        for row in report["results"]:
            if not row["passed"] or row["decision"] == "unavailable":
                self.stdout.write(
                    f"{row['case']} / {row['arm']} · {row['status']} · "
                    f"expected {row['expected']} · retrieved evidence {row['observed'] or '—'} · "
                    f"answer {row['verdict'] or '—'} · decision {row['decision'] or '—'}"
                )
