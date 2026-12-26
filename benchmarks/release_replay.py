"""Independent checks with uv run --with scipy pytest benchmarks/release_replay.py."""

import csv
import hashlib
import json
import random
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from deploy.analysis.investigate import Linear, matrix
from deploy.analysis.outcomes import Cox, Logistic, Repeated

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
    # Check the rule engine with the independent R fits, including odds and hazard ratios.
    from solvio.study_releases import change_rules

    threshold = abs(latest["delta"]) / 2 if rescale else None
    triggered = list(
        change_rules(
            family,
            SimpleNamespace(**original["term"]),
            SimpleNamespace(**latest["term"]),
            threshold,
            review_scale=rescale,
        )
    )
    plan.update(threshold=threshold, alertChecks=[True])
    latest.update(alert=bool(triggered), alertReview={"recorded": triggered})
    reviewed = verify()
    assert reviewed.returncode == 0, reviewed.stderr
    assert "Verified recorded alert rules for second" in reviewed.stdout
    latest["alertReview"]["recorded"] = [] if triggered else ["threshold"]
    assert "Alert decision mismatch" in verify().stderr
    latest["alertReview"]["recorded"] = triggered
    latest["term"]["high"] *= 1.1
    failed = verify()
    assert failed.returncode and "Reproduction mismatch" in failed.stderr
    assert "Verified input hashes" not in failed.stdout


@pytest.mark.parametrize("visit_side", [0, 1])
def test_repeated_release_replay(tmp_path, visit_side):
    """Preserve irregular visit times, text IDs, unequal cluster sizes and missing data."""
    folder = tmp_path / "inputs"
    folder.mkdir()
    rng = random.Random(91)
    settings = dict(
        field="score",
        predictors=["week", "arm"],
        key="id",
        participant="id",
        categorical=["arm"],
        family="repeated",
        unit="visit",
        visit="week",
    )
    names = ["01", *map(str, range(1, 25))]
    roster = {name: ("A" if i % 2 else "B") for i, name in enumerate(names)}

    def record(index):
        visits = []
        for i, name in enumerate(names):
            for j in range(2 + i % 3):
                time = j * (2 + i % 4)
                score = (
                    "NA"
                    if i == 4 or (index and i == 6 and j == 1)
                    else 0.2 * time + rng.gauss(0, 1)
                )
                visits.append([name, time, score])
        rng.shuffle(visits)
        pins = []
        rows = []
        for side in (0, 1):
            payload = (
                [["id", "week", "score"], *visits]
                if side == visit_side
                else [["id", "arm"], *reversed(list(roster.items()))]
            )
            path = folder / f"{index}-{side + 1}.tsv"
            with path.open("w", newline="") as out:
                csv.writer(out, delimiter="\t").writerows(payload)
            pins.append(dict(name=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            rows.append(len(payload) - 1)
        records = [[y, t, roster[key], key] for key, t, y in visits]
        data, coding = matrix(records, ["score", "week", "arm", "id"], ["arm"], "repeated")
        complete = data[~np.isnan(data).any(axis=1)]
        fit = Repeated(complete)
        panel = dict(
            key="id",
            visit="week",
            many=[visit_side],
            rows=rows,
            people=[25, 25],
            matched=len(visits),
            participants=25,
            common=25,
            baseline=25,
            origins=[visit_side, visit_side, 1 - visit_side],
        )
        result = dict(
            sources=pins,
            n=len(complete),
            term=fit.term("week"),
            repeated=dict(panel=panel, **fit.diagnostics),
        )
        return result, coding

    original, coding = record(0)
    latest, _ = record(1)
    latest.update(label="new", delta=latest["term"]["value"] - original["term"]["value"])
    plan = dict(version=2, settings=settings, coding=coding, original=original, releases=[latest])

    def verify():
        (tmp_path / "study.json").write_text(json.dumps(plan))
        return subprocess.run(
            ["Rscript", "--vanilla", str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True
        )

    result = verify()
    assert result.returncode == 0, result.stderr
    assert "from 24 participants (1 singletons)" in result.stdout
    latest["repeated"]["singletons"] = 0
    assert "participant clusters" in verify().stderr
    latest["repeated"]["singletons"] = 1
    latest["term"]["low"] += 0.02
    assert "Reproduction mismatch" in verify().stderr
    latest["term"]["low"] -= 0.02
    pin = latest["sources"][visit_side]
    path = folder / pin["name"]
    text = path.read_text()
    assert "01\t2\t" in text
    path.write_text(text.replace("01\t2\t", "01\t0.00\t"))
    pin["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert "Duplicate participant visit" in verify().stderr
