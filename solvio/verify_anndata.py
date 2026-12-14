"""Check a Solvio AnnData ZIP offline, with optional replay in the local pilot."""

import argparse
import hashlib
import json
import zipfile
import zlib
from pathlib import Path

import httpx

from .anndata_contract import SOCKET, InspectionError
from .anndata_history import Summary
from .inspect_anndata import read_input
from .tool_registry import unique_object

BASE = {
    "manifest.json",
    "summary.json",
    "workflow.json",
    "report.html",
    "methods.txt",
    "README.txt",
    "SHA256SUMS",
    "review.json",
}
SOURCE = {"runner/h5ad.py", "runner/uv.lock", "runner/LICENSE"}
ALLOWED = BASE | SOURCE | {"figure.svg"}
LIMIT = 2 * 1024**2


class Mismatch(ValueError):
    """Message safe for display. Do not echo untrusted file contents."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_archive(path):
    if not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
        raise Mismatch("Choose a bundle up to 2 MiB.")
    # Fixed filenames, bounded decompression and no extraction or code execution.
    files = {}
    remaining = LIMIT
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            name = member.orig_filename
            if (
                name not in ALLOWED
                or name in files
                or member.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                or member.flag_bits & 1
                or not 0 < member.file_size <= remaining
            ):
                raise Mismatch("Unexpected, duplicate, empty or oversized archive entry.")
            with archive.open(member) as stream:
                files[name] = stream.read(remaining + 1)
            remaining -= len(files[name])
            if len(files[name]) != member.file_size or remaining < 0:
                raise Mismatch("Invalid entry size.")
    if not BASE <= files.keys():
        raise Mismatch("Incomplete bundle.")
    sums = "".join(
        f"{digest(files[name])}  {name}\n" for name in sorted(files) if name != "SHA256SUMS"
    )
    if sums.encode() != files["SHA256SUMS"]:
        raise Mismatch("A file or checksum has changed.")
    return files


def verify(path):
    files = read_archive(path)

    def load(name):
        return json.loads(files[name].decode(), object_pairs_hook=unique_object)

    summary = Summary.model_validate(load("summary.json"))
    summary.check()
    report, coverage = summary.report, summary.coverage
    inventory = report.inventory
    report.verified(inventory.sha256)
    manifest = load("manifest.json")
    if not isinstance(manifest, dict) or type(manifest.get("sourceIncluded")) is not bool:
        raise Mismatch("Invalid manifest.")
    expected = BASE.copy()
    if summary.metric:
        expected.add("figure.svg")
    if manifest["sourceIncluded"]:
        expected.update(SOURCE)
    if files.keys() != expected:
        raise Mismatch("The manifest and file list disagree.")
    env = report.environment
    if manifest["sourceIncluded"] and (
        digest(files["runner/h5ad.py"]) != env.script or digest(files["runner/uv.lock"]) != env.lock
    ):
        raise Mismatch("The reference files differ from the recorded runner.")
    if (
        manifest.get("schema") != "solvio.anndata.bundle.v1"
        or not isinstance(manifest.get("exportVersion"), str)
        or manifest.get("inputSha256") != inventory.sha256
        or manifest.get("operation") != (coverage.plan.operation if coverage else report.schema_id)
        or manifest.get("image") != report.image
        or manifest.get("environment") != env.model_dump()
        or "displayedFigure" not in manifest
        or manifest["displayedFigure"] != summary.metric
        or manifest.get("summarySha256") != digest(files["summary.json"])
        or manifest.get("workflowSha256") != digest(files["workflow.json"])
    ):
        raise Mismatch("The manifest does not match the recorded review.")
    mapping = {}
    if coverage:
        coverage.verified(coverage.plan)
        if coverage.counts.observations != inventory.observations:
            raise Mismatch("The observation counts disagree.")
        for role, field in coverage.plan.mapping.model_dump().items():
            if not field:
                continue
            counts = inventory.fields.get(field)
            if not counts or not counts.distinct or field in [m["name"] for m in mapping.values()]:
                raise Mismatch("Invalid field mapping.")
            mapping[role] = {"name": field, "units": counts.units}
            if role in ("donor", "sample"):
                totals = getattr(coverage.counts, role)
                if (totals.distinct, totals.missing) != (counts.distinct, counts.missing):
                    raise Mismatch("Identifier counts differ from the inventory.")
    if load("workflow.json") != {
        "schema": "solvio.anndata.workflow.v1",
        "intent": summary.proposal.intent.model_dump(),
        "runner": {"image": report.image, "script": env.script, "lock": env.lock},
        "fields": mapping,
    }:
        raise Mismatch("The workflow differs from the reviewed fields, steps or environment.")
    return summary


def check_input(summary, source, replay=False):
    data = read_input(source)
    if digest(data) != summary.report.inventory.sha256:
        raise Mismatch("Input fingerprint differs. No replay attempted.")
    if not replay:
        return
    # The archive cannot choose a URL, executable, image or host file.
    with httpx.Client(
        transport=httpx.HTTPTransport(uds=str(SOCKET)), trust_env=False, timeout=65
    ) as client:

        def run(route, payload):
            response = client.post("http://runner/" + route, content=payload)
            response.raise_for_status()
            return response.json()

        if run("", data) != summary.report.model_dump(by_alias=True, exclude_unset=True):
            raise Mismatch("Inventory, environment or image differs. Coverage was not run.")
        if summary.coverage:
            header = summary.coverage.plan.model_dump_json().encode()
            if run("coverage", header + b"\n" + data) != summary.coverage.model_dump(
                exclude_unset=True
            ):
                raise Mismatch("Recomputed coverage differs from the recorded results.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument(
        "--input", type=Path, help="Check a separate public or synthetic .h5ad file"
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Send --input to the local Podman pilot and compare exact aggregate outputs",
    )
    args = parser.parse_args()
    if args.replay and not args.input:
        parser.error("--replay requires --input")
    try:
        summary = verify(args.bundle)
        if args.input:
            check_input(summary, args.input, args.replay)
    except (Mismatch, InspectionError) as exc:
        parser.error(str(exc))
    except httpx.HTTPError:
        parser.error("Local replay failed. Check the AnnData runner, image and file limits.")
    except (
        OSError,
        ValueError,
        RecursionError,
        RuntimeError,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
    ):
        parser.error("Cannot verify this bundle or read the supplied file.")
    print("Checksums and review metadata match. Confirm the source independently.")
    print("Input SHA-256", summary.report.inventory.sha256)
    if args.input:
        print("Input fingerprint matches.")
    if args.replay:
        print("Exact replay match for inventory, environment and all recorded aggregate results.")
    else:
        print("No analysis was rerun.")


if __name__ == "__main__":
    main()
