"""Inside the test container, exercise a real task failure and a fresh Nextflow JVM."""

import base64
import csv
import hashlib
import json
import re
import subprocess
from pathlib import Path
from uuid import UUID

# Independent expectations for the fixed fixture, including excluded positions.
WEEK_8 = [46, 42, 57, 31, None, 38, 44, 18, 61, 29, 76, 38, 49, None, 39, 56]
STAGES = ("PROJECT", "ESTIMATE", "HISTOGRAM")
EXPECTED = {
    "included": 14,
    "excluded": 2,
    "estimate": 44.57142857142857,
    "interval95": [37.214285714285715, 52.21607142857143],
}


def verify_trace(records, resume):
    expected = (
        [("CACHED", "0"), ("CACHED", "0"), ("COMPLETED", "0")]
        if resume
        else [("COMPLETED", "0"), ("COMPLETED", "0"), ("FAILED", "42")]
    )
    # Trace callbacks may arrive out of order even with one execution slot.
    tasks = {row["process"]: row for row in records}
    if len(records) != 3 or set(tasks) != set(STAGES):
        raise ValueError("Expected exactly one task per stage")
    for name, (status, code) in zip(STAGES, expected, strict=True):
        task = tasks[name]
        if (task["status"], task["exit"], task["attempt"]) != (status, code, "1"):
            raise ValueError(f"Unexpected {name} execution: {task}")
    return tasks


def invoke(name, session=None):
    trace = Path(name + ".tsv")
    args = ["nextflow", "run", "/rehearsal/main.nf", "-with-trace", str(trace)]
    if session:
        args.extend(["-resume", session])
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != (0 if session else 1) or not trace.is_file():
        raise RuntimeError(f"Unexpected Nextflow run: {result.stdout[-2000:]}")
    with trace.open() as stream:
        tasks = verify_trace(list(csv.DictReader(stream, delimiter="\t")), bool(session))
    history = Path(".nextflow/history").read_text().splitlines()[-1]
    match = re.search(r"\b[0-9a-f-]{36}\b", history)
    if not match:
        raise ValueError("Nextflow did not record a session ID")
    run_id = str(UUID(match[0]))
    if session and run_id != session:
        raise ValueError("Nextflow resumed a different session")
    return run_id, tasks


def checkpoint(tasks, rows):
    raw = (Path(tasks["PROJECT"]["workdir"]) / "rows.json").read_bytes()
    stats = (Path(tasks["ESTIMATE"]["workdir"]) / "estimate.json").read_bytes()
    if json.loads(raw) != rows or json.loads(stats) != EXPECTED:
        raise ValueError("Unexpected intermediate values")
    return {
        "projection": hashlib.sha256(raw).hexdigest(),
        "estimate": hashlib.sha256(stats).hexdigest(),
    }


def run():
    rows = [[value] for value in WEEK_8]
    marker = Path("interrupt-plot")
    marker.touch()
    session, first = invoke("first")
    saved = checkpoint(first, rows)
    figure = Path("results/figure.png")
    if figure.exists():
        raise ValueError("A failed plot published an artifact")

    marker.unlink()
    _, second = invoke("resume", session)
    if checkpoint(second, rows) != saved:
        raise ValueError("Intermediate bytes changed on resume")
    for name in STAGES:
        same = first[name]["workdir"] == second[name]["workdir"]
        if same != (second[name]["status"] == "CACHED"):
            raise ValueError(f"Unexpected cache reuse for {name}")
    summary = Path(second["ESTIMATE"]["workdir"]) / "estimate.json"
    return {
        "session": session,
        "first": first,
        "resume": second,
        "hashes": saved,
        "summary": json.loads(summary.read_bytes()),
        "figure": base64.b64encode(figure.read_bytes()).decode("ascii"),
    }


if __name__ == "__main__":
    print(json.dumps(run()))
