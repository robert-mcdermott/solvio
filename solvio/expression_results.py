"""Read the reviewed synthetic workflow output. No runner, uploads or arbitrary paths."""

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Literal

from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field

from .access import Attachment

ROOT = Path(__file__).with_name("examples") / "differentialabundance"
# The reviewed verification record is the trust anchor, independent of catalog refreshes.
DIGEST = "4aa69459f8e0945d9adfe7c4d2ef456b7f2cd34ecd0b2b965a3e432dc7574efb"
RELEASE = ("differentialabundance", "2.0.0", "30ed7741fc392127156c2fb10cfa3d69d216b54b")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    comparison: Literal["forward", "reverse"]


def checked(path, digest):
    with path.open("rb") as stream:
        data = stream.read(100_001)
    if len(data) > 100_000 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected example digest")
    return data.decode("utf-8")


def manifest():
    root, digest = ROOT, DIGEST
    if not settings.PRODUCTION and settings.EXPRESSION_EXAMPLE:
        match = re.fullmatch(
            r"(synthetic-[a-z0-9_-]{1,64})@([0-9a-f]{64})", settings.EXPRESSION_EXAMPLE
        )
        if not match:
            raise ValueError("Invalid benchmark pin")
        directory = settings.ROOT / "output" / "differentialabundance"
        root, digest = directory / match[1], match[2]
        if root.is_symlink():
            raise ValueError("Unexpected benchmark directory")
    raw = checked(root / "verified.json", digest)
    report = json.loads(raw)
    if root != ROOT:
        check_equivalent(report)
        root = root / "out/tables/differential/generic_matrix"
    return raw, report, root, digest


def check_equivalent(report):
    # A fresh run changes trace names and hashes of timestamped outputs.
    # It must still reproduce the reviewed inputs, software, checks and tables.
    reference = json.loads(checked(ROOT / "verified.json", DIGEST))

    def stable(data):
        return {k: v for k, v in data.items() if k != "outputs"}

    def outputs(data):
        return sorted(
            re.sub(r"_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.", "_DATE.", path) for path in data["outputs"]
        )

    if (
        not isinstance(report, dict)
        or not isinstance(report.get("outputs"), dict)
        or stable(report) != stable(reference)
        or outputs(report) != outputs(reference)
        or any(
            not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v)
            for v in report["outputs"].values()
        )
        or any(
            report["outputs"].get(c["table"]) != reference["outputs"][c["table"]]
            for c in reference["comparisons"].values()
        )
    ):
        raise ValueError("Results differ from the reviewed example")


def preview():
    _, report, _, digest = manifest()
    return {
        "digest": digest,
        "features": report["features"],
        "thresholds": report["thresholds"],
        "comparisons": [
            {"id": key, **{k: item[k] for k in ("reference", "target", "counts")}}
            for key, item in report["comparisons"].items()
        ],
    }


def resolve(selection):
    raw, report, root, digest = manifest()
    if selection.digest != digest:
        raise ValueError("Stale example")
    snapshot, _ = comparison(selection, raw, report, root)
    return snapshot


def archived(proof):
    """Rebuild an earlier chat result even after a catalog or development pin change."""
    raw = proof["record"]
    selection = Selection(digest=proof["digest"], comparison=proof["comparison"])
    if not isinstance(raw, str) or hashlib.sha256(raw.encode()).hexdigest() != selection.digest:
        raise ValueError("Changed verification record")
    report = json.loads(raw)
    check_equivalent(report)
    return comparison(selection, raw, report, ROOT)


def comparison(selection, raw, report, root):
    key = selection.comparison
    item = report["comparisons"][key]
    name = f"{key}_study.limma.results.tsv"
    if item["table"] != f"tables/differential/generic_matrix/{name}":
        raise ValueError("Wrong comparison table")
    table_hash = report["outputs"][item["table"]]
    table = checked(root / name, table_hash)
    genes = [
        dict(
            name=row["feature_id"],
            effect=float(row["logFC"]),
            p=float(row["P.Value"]),
            adjusted=float(row["adj.P.Val"]),
        )
        for row in csv.DictReader(io.StringIO(table), delimiter="\t")
    ]
    genes.sort(key=lambda g: (g["adjusted"], g["p"], g["name"]))
    alpha, minimum = report["thresholds"]["maxBH"], report["thresholds"]["minAbsLogFC"]
    higher = sum(g["adjusted"] <= alpha and g["effect"] >= minimum for g in genes)
    lower = sum(g["adjusted"] <= alpha and g["effect"] <= -minimum for g in genes)
    other = len(genes) - higher - lower
    counts = dict(higher=higher, lower=lower, other=other)
    if len(genes) != report["features"] or counts != item["counts"]:
        raise ValueError("Incomplete or inconsistent comparison")
    target, reference = item["target"], item["reference"]
    title = f"Differential expression · {target} vs {reference}"
    text = (
        f"Synthetic example · {report['pipeline']} {report['version']} · limma\n"
        f"{report['samples']} samples, {len(genes)} genes tested. "
        f"Positive log₂ fold change means higher in {target} relative to {reference}.\n"
        f"BH adjusted p ≤ {alpha} and |log₂ fold change| ≥ {minimum}. "
        f"{higher} higher, {lower} lower, {other} outside these thresholds.\n"
        "The interactive chart retains every gene. Only this summary and an optional "
        "selection are supplied for discussion. These are simulated measurements."
    )
    # Use the ordinary snapshot validators. Add provenance only on the server,
    # outside the client-writable attachment schema and the model projection.
    snapshot = Attachment(
        name="analysis.txt",
        text=text,
        chart=dict(
            title=title,
            axis="Genes by threshold classification",
            synthetic=True,
            rows=[
                dict(label="Higher", value=higher),
                dict(label="Lower", value=lower),
                dict(label="Outside thresholds", value=other),
            ],
        ),
        figure=dict(
            kind="volcano",
            baseline=reference,
            contrast=target,
            correction="BH",
            alpha=alpha,
            minimum=minimum,
            genes=genes,
            initial=0,
        ),
    )
    result = snapshot.model_dump(mode="json", exclude_none=True) | {
        "pipelineResult": {**selection.model_dump(), "record": raw}
    }
    return result, table.encode()
