"""Independent checks with uv run --with scipy pytest benchmarks/release_replay.py."""

import csv
import hashlib
import json
import random
import subprocess
from pathlib import Path

import numpy as np
import pytest

from deploy.analysis.investigate import Linear, matrix
from deploy.analysis.outcomes import Cox, Logistic

SCRIPT = Path(__file__).parents[1] / "frontend/src/releaseReplay.R"


@pytest.mark.parametrize("family,engine", [(None, Linear), ("logistic", Logistic), ("cox", Cox)])
def test_release_replay(tmp_path, family, engine):
    # Exact text IDs include both '01' and '1'. Drop participants with missing covariates.
    rng = random.Random(912)
    folder = tmp_path / "inputs"
    folder.mkdir()
    settings = dict(
        field="measurement",
        predictors=["group", "age"],
        key="participant",
        categorical=["group"],
        family=family,
        event="status" if family == "cox" else None,
    )
    fields = ["measurement", "group", "age"] + (["status"] if family == "cox" else [])
    rows = []
    for i in range(180):
        event = rng.choice(("YES", "no"))
        key = str(i) if i != 0 else "01"
        value = event if family == "logistic" else rng.randint(1, 30)
        age = "N/A" if i % 13 == 4 else rng.randint(35, 85)
        rows.append([key, value, rng.choice(("arm B", "arm A")), age, event])

    def record(index, subset):
        sources = []
        for side, (extension, columns) in enumerate([("csv", [0, 1, 4]), ("tsv", [0, 2, 3])], 1):
            path = folder / f"{index}-{side}.{extension}"
            with path.open("w", newline="") as stream:
                writer = csv.writer(stream, delimiter="," if side == 1 else "\t")
                header = ["participant", "measurement", "group", "age", "status"]
                writer.writerow([header[i] for i in columns])
                for row in subset if side == 1 else reversed(subset):
                    writer.writerow([row[i] for i in columns])
            sources.append(
                dict(name=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            )
        values, coding = matrix([r[1 : len(fields) + 1] for r in subset], fields, ["group"], family)
        complete = values[~np.isnan(values).any(axis=1)]
        return dict(sources=sources, n=len(complete), term=engine(complete).term("group")), coding

    original, coding = record(0, rows[:120])
    latest, _ = record(1, rows[15:])
    latest.update(label="second", delta=latest["term"]["value"] - original["term"]["value"])
    plan = dict(version=1, settings=settings, coding=coding, original=original, releases=[latest])

    def verify():
        (tmp_path / "study.json").write_text(json.dumps(plan))
        return subprocess.run(
            ["Rscript", "--vanilla", str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True
        )

    output = verify()
    assert output.returncode == 0, output.stderr
    assert "Verified input hashes" in output.stdout
    latest["term"]["high"] *= 1.1
    failed = verify()
    assert failed.returncode and "Reproduction mismatch" in failed.stderr
    assert "Verified input hashes" not in failed.stdout
