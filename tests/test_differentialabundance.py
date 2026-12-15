"""Regression checks for the synthetic nf-core module benchmark, without a runner."""

import io
import json
import tarfile

import pytest

from benchmarks import differentialabundance as da

TABLE = "feature_id\tlogFC\tP.Value\tadj.P.Val\nB\t-1.2\t0.3\t0.3\nA\t2\t0.01\t0.02\n"
EXPECTED = {"A": (2, 0.01, 0.02), "B": (-1.2, 0.3, 0.3)}


def test_order_independent_compare_and_reverse():
    assert da.compare(TABLE, EXPECTED, 1)["counts"] == {"higher": 1, "lower": 0, "other": 1}
    reverse = TABLE.replace("-1.2", "1.2").replace("A\t2", "A\t-2")
    assert da.compare(reverse, EXPECTED, -1)["counts"]["lower"] == 1


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("A\t2", "A\t-2"),
        ("adj.P.Val", "P.Value"),
        ("A\t", "B\t"),
        ("B\t", "C\t"),
        ("0.02", "0.01"),
        ("0.3", "NaN"),
        ("0.01", "0"),
        ("0.01", "0.011"),
        ("A\t2\t0.01\t0.02\n", ""),
        ("B\t-1.2", "B\t"),
    ],
)
def test_rejects_wrong_family_direction_and_probabilities(old, new):
    with pytest.raises(ValueError):
        da.compare(TABLE.replace(old, new), EXPECTED, 1)


def test_modified_pinned_schema_stops_before_execution(tmp_path):
    archive = tmp_path / "wrong.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        file = tarfile.TarInfo(f"differentialabundance-{da.REVISION}/nextflow_schema.json")
        file.size = 2
        tar.addfile(file, io.BytesIO(b"{}"))
    with pytest.raises(ValueError, match="checksum mismatch"):
        da.release(archive)


def test_input_checks_require_matching_ids_and_explicit_contrasts():
    fields = {
        "input": {"pattern": r".*\.csv", "schema": "sample"},
        "contrasts": {"pattern": r".*\.csv", "schema": "contrast"},
        "matrix": {"pattern": r".*\.tsv"},
        "study_type": {"enum": ["generic_matrix"]},
        "differential_method": {"enum": ["limma"]},
    }
    files = {
        "nextflow_schema.json": json.dumps({"$defs": {"section": {"properties": fields}}}),
        "sample": json.dumps({"items": {"properties": {"sample": {"pattern": r"\S+"}}}}),
        "contrast": json.dumps(
            {
                "anyOf": [
                    {"items": {"anyOf": [{"required": ["id", "variable", "reference", "target"]}]}}
                ]
            }
        ),
    }
    inputs = {
        "samples.csv": b"sample,condition\nBasal_1,Basal\nLuminal_1,Luminal\n",
        "matrix.tsv": b"feature_id\tLuminal_1\tBasal_1\nA\t1.5\t2.5\n",
        "contrasts.csv": b"id,variable,reference,target,blocking\nforward,condition,Luminal,Basal,\nreverse,condition,Basal,Luminal,\n",
    }
    da.check_inputs(files, inputs)
    for name, old, new in (
        ("matrix.tsv", b"Basal_1", b"Luminal_1"),
        ("samples.csv", b",Basal", b",Luminal"),
        ("samples.csv", b"Basal_1,Basal", b"Luminal_1,Luminal"),
        ("contrasts.csv", b"Luminal,Basal", b"Basal,Luminal"),
        ("contrasts.csv", b"blocking\n", b"blocking\nforward,condition,Luminal,Basal,\n"),
    ):
        with pytest.raises(ValueError):
            da.check_inputs(files, inputs | {name: inputs[name].replace(old, new)})
