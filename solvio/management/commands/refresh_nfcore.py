"""Update the public metadata snapshot without installing nf-core or Nextflow."""

import httpx
from django.core.management.base import BaseCommand, CommandError

from solvio.nfcore import MAX_FEED, SOURCE, install, normalize


def download():
    raw = bytearray()
    with httpx.stream(
        "GET",
        SOURCE,
        headers={"Accept": "application/json", "Accept-Encoding": "identity"},
        timeout=30,
        follow_redirects=False,
        trust_env=False,
    ) as response:
        response.raise_for_status()
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Expected uncompressed metadata")
        for chunk in response.iter_raw(65536):
            if len(raw) + len(chunk) > MAX_FEED:
                raise ValueError("Feed exceeds size limit")
            raw.extend(chunk)
    return bytes(raw)


class Command(BaseCommand):
    help = "Validate and atomically replace the local nf-core inventory."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument(
            "--fetch", action="store_true", help="Download public catalog metadata from nf-co.re"
        )
        source.add_argument(
            "--file", help="Import an nf-core pipelines list --json export or pipelines.json"
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Check the catalog without replacing the snapshot",
        )

    def handle(self, *args, **options):
        try:
            if options["fetch"]:
                raw = download()
            else:
                with open(options["file"], "rb") as stream:
                    raw = stream.read(MAX_FEED + 1)
            snapshot = normalize(raw, "download" if options["fetch"] else "file")
            if not options["dry_run"]:
                install(snapshot)
        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
            OverflowError,
            RecursionError,
            httpx.HTTPError,
        ) as exc:
            raise CommandError(
                "Could not refresh the nf-core inventory. Check the source and release metadata. Previous catalog retained."
            ) from exc
        action = "Checked" if options["dry_run"] else "Installed"
        self.stdout.write(
            f"{action} {len(snapshot.pipelines)} published pipelines. Source SHA-256 {snapshot.sha256}"
        )
