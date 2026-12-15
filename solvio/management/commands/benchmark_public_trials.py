"""Evaluate pinned public evidence independently of model generation."""

import json

import httpx
from django.core.management.base import BaseCommand, CommandError

from solvio.management.commands.benchmark_investigations import display
from solvio.management.public_trials import evaluate


class Command(BaseCommand):
    help = "Check public trial comparisons and claim warnings. Only --fetch uses the network."

    def add_arguments(self, parser):
        parser.add_argument("--fetch", action="store_true", help="Download missing public records.")
        parser.add_argument("--json", action="store_true", help="Emit per-item scores.")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--packet", action="store_true", help="Export an unlabeled review packet."
        )
        mode.add_argument(
            "--reviews", nargs=2, metavar=("FIRST", "SECOND"), help="Score agreed answers."
        )

    def handle(self, *args, **options):
        try:
            report = evaluate(options["fetch"], options["packet"], options["reviews"])
        except httpx.HTTPError as exc:
            raise CommandError("Public source unavailable. Retry --fetch later.") from exc
        except (
            OSError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            json.JSONDecodeError,
        ) as exc:
            raise CommandError("Unreadable evidence or review file.") from exc
        except ValueError as exc:
            raise CommandError(str(exc) or "Invalid evidence or duplicate keys.") from exc
        if options["packet"] or options["json"]:
            self.stdout.write(json.dumps(report, indent=2))
            return
        self.stdout.write(f"Public trial replay · {report['reference']} · {report['version']}")
        for key, value in report["summary"].items():
            if value is not None:
                self.stdout.write(f"{key:<24}{display(value):>12}")
        for row in report["results"]:
            if not row["correct"]:
                self.stdout.write(
                    f"PMID {row['pmid']} · {row['item']} · expected {row['expected']}, got {row['predicted']}"
                )
