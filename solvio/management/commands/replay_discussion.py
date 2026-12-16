"""Rebuild the saved Markdown from frozen inputs without another model call."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from solvio.cohort_discussion import render
from solvio.pipeline_contract import fingerprint
from solvio.tool_registry import unique_object


class Command(BaseCommand):
    help = "Verify and print a saved Solvio cohort discussion offline."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)

    def handle(self, file, **options):
        try:
            with file.open("rb") as stream:
                raw = stream.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError
            package = json.loads(raw, object_pairs_hook=unique_object)
            if fingerprint(package["inputs"]) != package["digest"]:
                raise ValueError
            _, _, markdown = render(package["inputs"])
            if markdown != package["markdown"]:
                raise ValueError
        except (
            ValueError,
            OSError,
            TypeError,
            KeyError,
            RecursionError,
            AttributeError,
            IndexError,
            OverflowError,
        ) as exc:
            raise CommandError(
                "Cannot reproduce this discussion. Check the file and Solvio version."
            ) from exc
        return markdown
