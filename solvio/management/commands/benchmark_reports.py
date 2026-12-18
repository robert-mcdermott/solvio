"""Evaluate an isolated run of public questions using only saved replays."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from solvio.management.commands.benchmark_investigations import display
from solvio.management.report_benchmark import evaluate


class Command(BaseCommand):
    help = "Score public investigation report replays offline. Missing cases count as incomplete."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("folder", type=Path)
        parser.add_argument(
            "--manifest", type=Path, help="Preregistered two- or three-round investigations."
        )
        parser.add_argument(
            "--blind", action="store_true", help="Mask finding status for claim review."
        )
        parser.add_argument("--case", help="Score one case ID only.")
        parser.add_argument("--json", action="store_true")
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--packet", action="store_true", help="Include original evidence for review."
        )
        mode.add_argument("--reviews", nargs=2, metavar=("FIRST", "SECOND"))

    def handle(self, *args, **options):
        if options["blind"] and not (options["packet"] or options["reviews"]):
            raise CommandError("Use --blind with --packet or --reviews.")
        try:
            result = evaluate(
                options["folder"],
                options["case"],
                options["packet"],
                options["reviews"],
                blind=options["blind"],
                manifest=options["manifest"],
            )
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            IndexError,
            RecursionError,
            OverflowError,
        ) as exc:
            raise CommandError("Invalid benchmark folder, case, replay or review packet.") from exc
        if options["json"] or options["packet"]:
            self.stdout.write(json.dumps(result, indent=2, ensure_ascii=False))
            return
        self.stdout.write("Offline investigation evaluation · " + result["version"])
        for key, value in result["summary"].items():
            self.stdout.write(f"{key:<24}{display(value):>12}")
        for row in result["results"]:
            self.stdout.write(
                f"{row['case']} · {row['rounds']} rounds · {row['records']} records · "
                f"{len(row['inFindings'])} reference papers in findings"
            )
            for field, label in (
                ("missedInSearch", "Missing from retrieval"),
                ("notCited", "Retrieved without citation"),
                ("heldForReview", "Cited without an accepted finding"),
            ):
                if row[field]:
                    self.stdout.write(f"  {label} · PMIDs {', '.join(row[field])}")
            if row["numericWarnings"]:
                self.stdout.write(f"  Checks with numeric warnings · {row['numericWarnings']}")
        if scores := result["independent"]:
            for key, value in scores.items():
                self.stdout.write(
                    f"{key:<24}{len(value) if isinstance(value, list) else display(value):>12}"
                )
        else:
            self.stdout.write(
                "Citation links check numbering only. Independent support review pending."
            )
