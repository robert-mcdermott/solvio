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
@pytest.mark.parametrize("rescale", [False, True])
def test_release_replay(tmp_path, family, engine, rescale):
    # Exact text IDs include both '01' and '1'. Drop participants with missing covariates.
    rng = random.Random(912)
    folder = tmp_path / "inputs"
    folder.mkdir()
    settings = dict(
        field="measurement",
        predictors=["exposure" if rescale else "group", "age"],
        key="participant",
        categorical=[] if rescale else ["group"],
        family=family,
        event="status" if family == "cox" else None,
    )
    primary = settings["predictors"][0]
    fields = ["measurement", primary, "age"] + (["status"] if family == "cox" else [])
    rows = []
    for i in range(180):
        event = rng.choice(("YES", "no"))
        key = str(i) if i != 0 else "01"
        value = event if family == "logistic" else rng.randint(1, 30)
        age = "N/A" if i % 13 == 4 else rng.randint(35, 85)
        x = rng.randint(1, 70) if rescale else rng.choice(("arm B", "arm A"))
        rows.append([key, value, x, age, event])

    def record(index, subset):
        sources = []
        for side, (extension, columns) in enumerate([("csv", [0, 1, 4]), ("tsv", [0, 2, 3])], 1):
            path = folder / f"{index}-{side}.{extension}"
            with path.open("w", newline="") as stream:
                writer = csv.writer(stream, delimiter="," if side == 1 else "\t")
                header = ["participant", "measurement", primary, "age", "status"]
                writer.writerow([header[i] for i in columns])
                for row in subset if side == 1 else reversed(subset):
                    writer.writerow([row[i] for i in columns])
            sources.append(
                dict(name=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            )
        values, coding = matrix(
            [r[1 : len(fields) + 1] for r in subset], fields, settings["categorical"], family
        )
        complete = values[~np.isnan(values).any(axis=1)]
        return dict(sources=sources, n=len(complete), term=engine(complete).term(primary)), coding

    original, coding = record(0, rows[:120])
    if rescale:
        from types import SimpleNamespace

        from solvio.release_sensitivity import original_scale

        latest, _ = record(
            1, [[key, y, 160 - 2 * x, age, event] for key, y, x, age, event in rows[:120]]
        )
        patterns = [dict(field=primary, multiplier=-2, offset=160)]
        aligned = original_scale(
            SimpleNamespace(**settings), patterns, original["term"], latest["term"]
        )
        assert aligned and aligned["value"] == pytest.approx(original["term"]["value"])
        latest.update(
            common=original["n"],
            scaleCheck=dict(n=original["n"], patterns=patterns, onOriginalScale=aligned),
        )
    else:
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
    if rescale:
        assert "Verified paired measurement scales" in output.stdout
        patterns[0]["multiplier"] = -3
        assert "Measurement scale mismatch" in verify().stderr
        patterns[0]["multiplier"] = -2
        aligned["low"] += 0.1
        assert "Reproduction mismatch" in verify().stderr
        aligned["low"] -= 0.1
    latest["term"]["high"] *= 1.1
    failed = verify()
    assert failed.returncode and "Reproduction mismatch" in failed.stderr
    assert "Verified input hashes" not in failed.stdout
