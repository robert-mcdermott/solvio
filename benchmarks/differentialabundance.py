"""Developer-only, offline comparison of the nf-core limma module with Solvio."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import subprocess
import tarfile
from pathlib import Path

from deploy.nextflow.runtime import VERSION, artifacts, retrieve
from solvio.podman_limits import LIMITS

ROOT = Path(__file__).resolve().parents[1]
REVISION = "30ed7741fc392127156c2fb10cfa3d69d216b54b"
IMAGE = "ccbd4038b848a9cfef276ca4a3cb9a7ce2fcd3d5939fbd0f2f8033b4b4cbb6e1"
MODULE = "modules/nf-core/limma/differential/"
PROFILE = "conf/profile/generic_matrix/generic_matrix.config"
PINS = {
    "nextflow_schema.json": "4def5ab6075ed08ea845f7a567a9c8d4a45fb96906ab44299080769dde274b5d",
    "assets/schema_input.json": "b3cce28b8483a16903868dba5c0fca9c79cd0aae2fd0af5d0dfc77205811ae2d",
    "assets/schema_contrasts.json": "a86a1c59a6eeb5a6a094050197c17ce37fc30a9004be23ae2e84acaa3685e9ad",
    "nextflow.config": "aad52586f8ada66404241bfa002ccb5a2b5f2fbe29d3ea92f1f3466ffcd7d7ec",
    "conf/modules.config": "1414ea97447d5c5aa29c0d412def4ff1e90a4c470be591c62b103838e676574a",
    PROFILE: "a6eb18fd4f857c9787712c4f9ba5cf957bb14cbacba084d4cb6a68ed21157f8c",
    MODULE + "main.nf": "e8001beaec35a67560e4ee3b52e31df8e30e043e90b0a171a0c5a3097b7e18bb",
    MODULE
    + "templates/limma_de.R": "ebc8753580db25694df269525312271a9b4879cbd67b38d5b54a6f12dd2fa246",
    MODULE + "environment.yml": "68b601ef2302c67826fde8210ed3ade86b60deef482c564250f14baec5fdceb4",
}
PARAMS = {
    "input": "samples.csv",
    "matrix": "matrix.tsv",
    "contrasts": "contrasts.csv",
    "outdir": "out",
}
CONTRASTS = {"forward": ("Luminal", "Basal"), "reverse": ("Basal", "Luminal")}


def release(archive):
    """Read only the reviewed files from the GitHub archive. Never extract paths."""
    files = {}
    if archive.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Unexpected release archive size")
    with tarfile.open(archive, "r:gz") as tar:
        for name, digest in PINS.items():
            member = tar.getmember(f"differentialabundance-{REVISION}/{name}")
            if not member.isfile() or member.size > 256_000:
                raise ValueError(f"Invalid release file {name}")
            content = tar.extractfile(member).read()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f"Release checksum mismatch for {name}")
            files[name] = content
    return files


def check_inputs(files, inputs):
    """Check the subset of the JSON schemas used by this two-group fixture."""
    definitions = json.loads(files["nextflow_schema.json"])["$defs"]
    fields = {k: v for d in definitions.values() for k, v in d["properties"].items()}
    for key, path in PARAMS.items():
        if key != "outdir" and (
            path not in inputs or not re.fullmatch(fields[key]["pattern"], path)
        ):
            raise ValueError(f"Invalid {key} path")
    for name, value in (("study_type", "generic_matrix"), ("differential_method", "limma")):
        if value not in fields[name]["enum"]:
            raise ValueError(f"Unsupported {name}")
    sample = json.loads(files[fields["input"]["schema"]])["items"]
    contrast = json.loads(files[fields["contrasts"]["schema"]])["anyOf"][0]["items"]["anyOf"][0]
    rows = list(csv.DictReader(io.StringIO(inputs["samples.csv"].decode())))
    labels = {r["sample"]: r["condition"] for r in rows}
    if (
        set(labels.values()) != {"Luminal", "Basal"}
        or len(labels) != len(rows)
        or any(
            not re.fullmatch(sample["properties"]["sample"]["pattern"], s)
            or s.split("_")[0] != group
            for s, group in labels.items()
        )
    ):
        raise ValueError("Invalid sample assignments")
    header = inputs["matrix.tsv"].decode().splitlines()[0].split("\t")
    if header[0] != "feature_id" or sorted(header[1:]) != sorted(labels):
        raise ValueError("Sample IDs do not match matrix")
    contrasts = list(csv.DictReader(io.StringIO(inputs["contrasts.csv"].decode())))
    if (
        len(contrasts) != 2
        or {r.get("id") for r in contrasts} != set(CONTRASTS)
        or any(
            not set(contrast["required"]).issubset(r)
            or r["variable"] != "condition"
            or (r["reference"], r["target"]) != CONTRASTS[r["id"]]
            or r.get("blocking") != ""
            for r in contrasts
        )
    ):
        raise ValueError("Unexpected comparison")


def compare(tsv, expected, sign):
    rows = csv.reader(io.StringIO(tsv), delimiter="\t")
    header = next(rows, [])
    fields = ["feature_id", "logFC", "P.Value", "adj.P.Val"]
    if len(set(header)) != len(header) or not set(fields).issubset(header):
        raise ValueError("Unexpected limma result columns")
    keys = [header.index(k) for k in fields]
    remaining = dict(expected)
    counts = {"higher": 0, "lower": 0, "other": 0}
    errors = [0.0, 0.0, 0.0]
    for row in rows:
        if len(row) != len(header):
            raise ValueError("Invalid limma result row")
        gene, *numbers = (row[i] for i in keys)
        if gene not in remaining:
            raise ValueError("Unexpected or duplicate feature")
        effect, p, bh = remaining.pop(gene)
        targets = [sign * effect, p, bh]
        values = list(map(float, numbers))
        for i, (v, ref) in enumerate(zip(values, targets, strict=True)):
            if (
                not math.isfinite(v)
                or not math.isfinite(ref)
                or (i and not (0 < v <= 1 and 0 < ref <= 1))
            ):
                raise ValueError("Invalid limma value")
            error = abs(v - ref) if i == 0 else abs(v - ref) / ref
            if error > (1e-10 if i == 0 else 1e-8):
                raise ValueError(f"{gene} {fields[i + 1]} mismatch ({v} vs {ref})")
            errors[i] = max(errors[i], error)
        if values[2] <= 0.05 and abs(values[0]) >= 1:
            counts["higher" if values[0] > 0 else "lower"] += 1
        else:
            counts["other"] += 1
    if remaining:
        raise ValueError("Incomplete feature set")
    return {
        "counts": counts,
        "maxAbsoluteLogFCError": errors[0],
        "maxRelativePError": errors[1],
        "maxRelativeBHError": errors[2],
    }


def module_files(files):
    # Use the pinned defaults and the exact module options without loading
    # the pipeline's plugins, external configs or unrelated process selectors.
    defaults = files["nextflow.config"].split(b"params {", 1)[1].split(b"\n}", 1)[0]
    selector = b"withName: LIMMA_DIFFERENTIAL {"
    options = files["conf/modules.config"].split(selector, 1)[1].split(b"\n    }", 1)[0]
    return {
        "main.nf": Path(__file__).with_name("limma.nf").read_bytes(),
        "nextflow.config": b"params {"
        + defaults
        + b"\n}\n"
        + files[PROFILE]
        + b"\nprocess {\n"
        + selector
        + options
        + b"\n publishDir = [path: 'out', mode: 'copy', pattern: '*.limma.results.tsv']\n }\n}\n",
        **{"limma/" + k[len(MODULE) :]: v for k, v in files.items() if k.startswith(MODULE)},
    }


def fixture(data):
    columns, rows = data["columns"], data["rows"]
    groups = {f"{g}_{i}": g for g in ("Luminal", "Basal") for i in range(1, 7)}
    if columns != list(groups):
        raise ValueError("Unexpected sample assignments")
    if hashlib.sha256(json.dumps(rows).encode()).hexdigest() != (
        "f6990543e104b4a0c1f3376a27b8ad5105e9dd12d66cfe881285844f7303db48"
    ):
        raise ValueError("Synthetic expression matrix changed")
    # Interleave the sample sheet so a positional match would give wrong results.
    samples = "sample,condition\n" + "".join(
        f"{s},{groups[s]}\n" for s in sorted(groups, key=lambda s: s[-1])
    )
    matrix = "\t".join(["feature_id", *columns]) + "\n"
    matrix += "".join("\t".join(row) + "\n" for row in rows)
    contrasts = "id,variable,reference,target,blocking\n" + "".join(
        f"{key},condition,{ref},{target},\n" for key, (ref, target) in CONTRASTS.items()
    )
    return {
        "samples.csv": samples.encode(),
        "matrix.tsv": matrix.encode(),
        "contrasts.csv": contrasts.encode(),
        "params.json": json.dumps(PARAMS).encode(),
    }


SCRIPT = """
set -eu
tar -xf -
mkdir java
tar -xzf jre.tar.gz -C java --strip-components=1
chmod +x nextflow
export JAVA_HOME=/work/java NXF_HOME=/work/nxf NXF_OFFLINE=true NXF_DISABLE_CHECK_LATEST=true
export HOME=/work TMPDIR=/work TZ=UTC NXF_ANSI_LOG=false OPENBLAS_NUM_THREADS=1
export NXF_OPTS="-Xms32m -Xmx224m -XX:TieredStopAtLevel=1 -XX:ActiveProcessorCount=1 -Djava.io.tmpdir=/work -Duser.home=/work"
./nextflow run main.nf -offline -params-file params.json >&2
cat out/forward.limma.results.tsv
echo ===REVERSE===
cat out/reverse.limma.results.tsv
"""


def execute(files, connection, download):
    pins = artifacts("x86_64")
    for name in ("nextflow", "jre.tar.gz"):
        files[name] = retrieve(*pins[name], download=download)
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    # The tmpfs holds the staged JRE and Nextflow, with no host mounts.
    limits = [s for s in LIMITS if not s.startswith(("--memory", "--timeout=", "--pids-limit="))]
    engine = ["podman", *(["--connection", connection] if connection else [])]
    return subprocess.run(
        [
            *engine,
            "run",
            *limits,
            "--timeout=360",
            "--memory=1g",
            "--memory-swap=1g",
            "--pids-limit=128",
            "--platform=linux/amd64",
            "--tmpfs=/work:rw,nosuid,nodev,exec,size=400m,mode=1777",
            "--workdir=/work",
            "--entrypoint=/bin/bash",
            IMAGE,
            "-c",
            SCRIPT,
        ],
        input=payload.getvalue(),
        check=True,
        stdout=subprocess.PIPE,
        timeout=390,
    ).stdout.decode()


def reference(files):
    data = json.loads(
        subprocess.check_output(
            [
                "node",
                "--experimental-strip-types",
                ROOT / "frontend/bench/differentialabundance.mjs",
            ],
            timeout=15,
        )
    )
    inputs = fixture(data)
    check_inputs(files, inputs)
    expected = {gene: values for gene, *values in data["expected"]}
    if (
        len(data["expected"]) != 600
        or len(expected) != 600
        or set(expected) != {row[0] for row in data["rows"]}
    ):
        raise ValueError("Invalid reference feature set")
    return inputs, expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--connection")
    parser.add_argument(
        "--download", action="store_true", help="Cache pinned Java and Nextflow if missing"
    )
    args = parser.parse_args()
    files = release(args.archive)
    inputs, expected = reference(files)
    result = execute(module_files(files) | inputs, args.connection, args.download)
    forward, reverse = result.split("===REVERSE===\n")
    report = {
        "module": "nf-core/differentialabundance 2.0.0 LIMMA_DIFFERENTIAL",
        "revision": REVISION,
        "profile": "generic_matrix",
        "image": IMAGE,
        "nextflow": VERSION,
        "parameterSchemaSHA256": PINS["nextflow_schema.json"],
        "thresholds": {"maxBH": 0.05, "minAbsLogFC": 1},
        "inputs": {name: hashlib.sha256(value).hexdigest() for name, value in inputs.items()},
        "features": len(expected),
        "samples": len(inputs["samples.csv"].splitlines()) - 1,
        "Basal minus Luminal": compare(forward, expected, 1),
        "Luminal minus Basal": compare(reverse, expected, -1),
        "fullPipelineTested": False,
    }
    if report["Basal minus Luminal"]["counts"] != {
        "higher": 38,
        "lower": 39,
        "other": 523,
    } or report["Luminal minus Basal"]["counts"] != {"higher": 39, "lower": 38, "other": 523}:
        raise ValueError("Unexpected calls at BH ≤ 0.05 and absolute log₂ fold change ≥ 1")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
