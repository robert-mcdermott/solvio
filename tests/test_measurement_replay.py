import json
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from solvio.bootstrap_contract import TEMPLATE
from solvio.management.commands.replay_measurement import Record, replay
from solvio.measurement_contract import method
from solvio.project_measurements import INPUT, Input, LongitudinalInput
from solvio.visit_contract import digest

MEAN = {"column": "Diameter", "unit": "mm", "values": [8, None, 8]}
PAIRS = {
    "baseline": "Before",
    "followup": "After",
    "unit": "mm",
    "pairs": [[10, 9], [13, 16], "missingBoth"],
    "confirmed": True,
}
VISITS = {
    "schedule": {"endpoint": "Diameter", "days": [0, 10, 20], "tolerance": 1, "target": 20},
    "tracks": [
        [{"day": 1, "score": 10}, {"day": 9, "score": 11}, {"day": 20, "score": 9}],
        [{"day": 0, "score": 13}, None, {"day": 21, "score": 16}],
        [None, {"day": 10, "score": 8}, None],
    ],
    "outside": 1,
    "unit": "mm",
    "confirmed": True,
}


def fixture(data):
    obj = INPUT.validate_python(data)
    record = {
        "schema": "solvio.measurement-methods.v1",
        "method": method(),
        "title": "Synthetic study",
        "version": 1,
        "column": obj.column,
        "unit": obj.unit,
        "included": 2,
        "excluded": 1,
        "input": digest(obj.projection().data()),
        "paired": None,
        "bootstrap": {"resamples": 2000, "seed": 42, "confidence": 0.95, "quantiles": "inclusive"},
        "runtime": None,
        "result": None,
    }
    export = obj.model_dump()
    if not isinstance(obj, Input):
        long = isinstance(obj, LongitudinalInput)
        pairs = obj.contrast() if long else obj
        export["pairDigest"] = digest(
            json.dumps({"method": record["method"], "data": obj.model_dump()})
        )
        record["paired"] = {
            "baseline": pairs.baseline,
            "followup": pairs.followup,
            "digest": export["pairDigest"],
            "missingBaseline": 0,
            "missingFollowup": 0,
            "missingBoth": 1,
            "outside": 1 if long else None,
            "complete": 1 if long else None,
            "schedule": data.get("schedule"),
        }
    return record, export


@pytest.mark.parametrize("data", [MEAN, PAIRS, VISITS])
def test_offline_plan_and_result_replay(tmp_path, data):
    record, export = fixture(data)
    result = replay(Record.model_validate(record), export)
    assert result["status"] == "calculated from plan"
    assert result["estimate"] == (8 if data is MEAN else 1)
    assert result["interval95"] == (None if data is MEAN else [-1, 3])
    record["runtime"] = {
        "engine": "nextflow",
        "image": "b" * 64,
        "session": str(uuid4()),
        "histogram": "c" * 64,
    }
    record["result"] = {k: result[k] for k in ("estimate", "interval95")}
    files = [tmp_path / "methods.json", tmp_path / "measurement.json"]
    for path, content in zip(files, [record, export], strict=True):
        path.write_text(json.dumps(content))
    out = StringIO()
    call_command("replay_measurement", *map(str, files), stdout=out)
    assert json.loads(out.getvalue()) == {**result, "status": "matched"}
    record["result"]["estimate"] = -100
    with pytest.raises(CommandError, match="differs"):
        replay(Record.model_validate(record), export)


def test_check_original_pair_values_even_when_changes_are_identical():
    record, export = fixture(PAIRS)
    export["pairs"][0] = [80, 79]
    with pytest.raises(CommandError, match="Pairing"):
        replay(Record.model_validate(record), export)


def test_check_schedule_missingness_and_browser_method():
    record, export = fixture(VISITS)
    record["runtime"] = {
        "engine": "pyodide",
        "version": "preview",
        "python": "3.14",
        "profile": "a" * 64,
        "bootstrap": digest(TEMPLATE.read_text()),
    }
    record["result"] = {"estimate": 1, "interval95": [-1, 3]}
    assert replay(Record.model_validate(record), export)["status"] == "matched"
    for patch in [{"outside": 0}, {"complete": 2}, {"missingBoth": 0}, {"schedule": None}]:
        bad = record | {"paired": record["paired"] | patch}
        with pytest.raises(CommandError):
            replay(Record.model_validate(bad), export)
    record["runtime"]["bootstrap"] = "b" * 64
    with pytest.raises(CommandError, match="method"):
        replay(Record.model_validate(record), export)


def test_reject_untrusted_inputs(tmp_path):
    record, export = fixture(MEAN)
    for patch in [{"method": "0" * 64}, {"unit": "cm"}, {"excluded": 2}, {"column": "Other"}]:
        with pytest.raises(CommandError):
            replay(Record.model_validate(record | patch), export)
    path = tmp_path / "invalid.json"
    for raw in [
        '{"unit":"mm","unit":"mm"}',
        " " * 1_000_001,
        "[]",
        json.dumps(record | {"script": "unused"}),
        json.dumps(record | {"bootstrap": record["bootstrap"] | {"seed": 0}}),
    ]:
        path.write_text(raw)
        with pytest.raises(CommandError, match="Invalid"):
            call_command("replay_measurement", str(path), str(path))


def comparison_files(tmp_path, kind, cohorts, inputs):
    report = {
        "schema": "solvio.comparison-methods.v1",
        "kind": kind,
        "reference": cohorts[-1]["label"],
        "snapshot": "d" * 64,
        "cohorts": cohorts,
    }
    if kind == "visits":
        report["day"] = 10
    paths = []
    for i, payload in enumerate(reversed(inputs)):
        path = tmp_path / f"cohort{i}.json"
        path.write_text(json.dumps(payload))
        paths.append(str(path))

    def run(*files):
        path = tmp_path / "report.json"
        path.write_text(json.dumps(report))
        stream = StringIO()
        call_command("replay_comparison", str(path), *(files or paths), stdout=stream)
        return json.loads(stream.getvalue())

    return report, paths, run


def test_replay_verified_differences_by_checksum(tmp_path):
    rows = []
    inputs = []
    for i in range(2):
        m, payload = fixture(MEAN | {"values": [8 + i, None, 8 + i]})
        m.update(
            runtime={
                "engine": "nextflow",
                "image": "b" * 64,
                "session": str(uuid4()),
                "histogram": "c" * 64,
            },
            result={"estimate": 8 + i, "interval95": None},
        )
        rows.append(
            {"label": str(i), "methods": m, "meanDifference": i - 1, "missingDifferencePoints": 0}
        )
        inputs.append(payload)
    report, files, run = comparison_files(tmp_path, "verified", rows, inputs)
    assert run()["status"] == "matched"
    for args in ((files[0],), (files[0], files[0])):
        with pytest.raises(CommandError):
            run(*args)
    for patch in (
        {"meanDifference": 0},
        {"missingDifferencePoints": 1},
        {"label": "1"},
        {"script": "ignore"},
    ):
        previous = rows[0]
        rows[0] = previous | patch
        with pytest.raises(CommandError):
            run()
        rows[0] = previous
    report["reference"] = "0"
    with pytest.raises(CommandError, match="differences"):
        run()
    report["reference"] = "1"
    rows[0]["methods"]["unit"] = "cm"
    with pytest.raises(CommandError, match="Incompatible"):
        run()


def test_replay_visits_checks_all_days_and_suppression(tmp_path):
    m, payload = fixture(VISITS)
    visits = [
        {
            "day": day,
            "absent": 1,
            "missingScore": 0,
            "paired": count,
            "baseline": 2,
            "completeCount": 1,
            "available": mean,
            "complete": None,
            "shift": None,
            "reversal": False,
            "availableDifference": None if mean is None else 0,
            "completeDifference": None,
            "retentionDifferencePoints": 0,
        }
        for day, count, mean in [(0, 2, 0), (10, 1, None), (20, 2, 1)]
    ]
    report, _, run = comparison_files(
        tmp_path, "visits", [{"label": "East", "methods": m, "visits": visits}], [payload]
    )
    assert run() == {
        "kind": "visits",
        "status": "matched",
        "cohorts": 1,
        "reference": "East",
        "day": 10,
    }
    for index, patch in (
        (1, {"available": 1}),
        (2, {"reversal": True}),
        (2, {"complete": 0}),
        (0, {"absent": 0}),
        (2, {"availableDifference": -1}),
    ):
        previous = visits[index]
        visits[index] = previous | patch
        with pytest.raises(CommandError, match="Visit counts"):
            run()
        visits[index] = previous
    report["day"] = 15
    with pytest.raises(CommandError, match="scheduled"):
        run()
