"""Rebuild a saved investigation report without credentials, a database or model calls."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from solvio.investigation_report import package
from solvio.tool_registry import unique_object


def verified_replay(path):
    saved = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
    result = package(saved["snapshot"])
    if result["replay"] != saved:
        raise ValueError
    return result


class Command(BaseCommand):
    help = "Rebuild and check the Markdown report from a Solvio investigation replay file."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("replay", type=Path)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        try:
            result = verified_replay(options["replay"])
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
            OverflowError,
        ) as exc:
            raise CommandError("Invalid investigation snapshot or report digest mismatch.") from exc
        if path := options["output"]:
            try:
                with path.open("xb") as stream:
                    stream.write(result["markdown"].encode())
            except OSError as exc:
                raise CommandError("Choose a new writable file for the report.") from exc
        self.stdout.write("Report reproduced · SHA-256 · " + result["replay"]["sha256"])
