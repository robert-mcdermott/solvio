"""Optional format tests. Only parse synthetic files created by these tests."""

import hashlib
import io
import json

import anndata as ad
import h5py
import numpy as np
import pandas as pd
import pytest
from scipy import sparse

from deploy.analysis import h5ad


def example(tmp_path, matrix=np.asarray, annotated=True):
    x = np.arange(15).reshape(5, 3)
    obs = (
        pd.DataFrame(
            {
                "donor_id": pd.Categorical(["privateA", "privateA", "privateB", None, "privateC"]),
                "sample_id": ["s1", "s1", "s2", "s3", "s4"],
                "visit": pd.array([1, None, 2, 2, 3], dtype="Int32"),
                "score": [1.0, np.nan, 0.0, 2.0, 2.0],
                "note": ["a", "b", "c", " ", "d"],
            },
            index=[f"row{i}" for i in range(5)],
        )
        if annotated
        else None
    )
    file = tmp_path / "example.h5ad"
    ad.AnnData(X=matrix(x), obs=obs, layers={"counts": sparse.csr_matrix(x)}).write_h5ad(
        file, compression="gzip"
    )
    with h5py.File(file, "r+") as root:
        root["layers/counts"].attrs["units"] = "counts"
        if annotated:
            root["obs/visit"].attrs["unit"] = "week"
    return file


@pytest.mark.parametrize(
    ("matrix", "storage"),
    [(np.asarray, "dense"), (sparse.csr_matrix, "csr"), (sparse.csc_matrix, "csc")],
)
def test_real_writer_aggregate_only(tmp_path, monkeypatch, matrix, storage):
    file = example(tmp_path, matrix)
    data = file.read_bytes()
    get = h5py.Dataset.__getitem__

    def no_values(dataset, key, *args, **kwargs):
        assert dataset.name.startswith("/obs/") and "_index" not in dataset.name
        return get(dataset, key, *args, **kwargs)

    monkeypatch.setattr(h5py.Dataset, "__getitem__", no_values)
    report = h5ad.inspect_file(io.BytesIO(data))
    assert report["sha256"] == hashlib.sha256(data).hexdigest()
    assert report["observations"] == 5 and report["variables"] == 3
    assert report["X"] == {"storage": storage, "units": None}
    assert report["layers"]["counts"] == {"storage": "csr", "units": "counts"}
    assert report["fields"]["donor_id"] == {"distinct": 3, "missing": 1, "units": None}
    assert report["fields"]["sample_id"]["distinct"] == 4
    assert report["fields"]["visit"] == {
        "distinct": 3,
        "missing": 1,
        "units": "week",
        "numeric": True,
    }
    assert report["fields"]["score"]["missing"] == report["fields"]["note"]["missing"] == 1
    assert "privateA" not in json.dumps(report) and "row0" not in json.dumps(report)


def test_missing_annotations_and_x(tmp_path):
    file = example(tmp_path, annotated=False)
    with h5py.File(file, "r+") as root:
        del root["X"]
    report = h5ad.inspect_file(io.BytesIO(file.read_bytes()))
    assert report["fields"] == {} and report["X"] is None


@pytest.mark.parametrize(
    "problem", ["external", "soft", "traversal", "codes", "shape", "indptr", "huge", "encoding"]
)
def test_invalid_structure(tmp_path, problem):
    file = example(tmp_path)
    with h5py.File(file, "r+") as root:
        if problem in ("external", "soft"):
            del root["obs/score"]
            root["obs/score"] = (
                h5py.ExternalLink("other.h5ad", "/obs/score")
                if problem == "external"
                else h5py.SoftLink("/obs/visit")
            )
        elif problem == "traversal":
            root["obs"].attrs["_index"] = "/obs/_index"
        elif problem == "codes":
            root["obs/donor_id/codes"][0] = -2
        elif problem == "shape":
            root["layers/counts"].attrs["shape"] = [3, 5]
        elif problem == "indptr":
            del root["layers/counts/indptr"]
            root["layers/counts/indptr"] = [0, 1]
        elif problem == "huge":
            del root["obs/_index"]
            root["obs"].create_dataset("_index", shape=(100001,), dtype="i4")
        else:
            root.attrs["encoding-type"] = "other"
    assert set(h5ad.inspect_file(io.BytesIO(file.read_bytes()))) == {"error"}


def test_broken_input_and_size_limit(monkeypatch):
    assert h5ad.inspect_file(io.BytesIO(b"bad")) == {"error": "invalid"}
    monkeypatch.setattr(h5ad, "LIMIT", 2)
    assert h5ad.inspect_file(io.BytesIO(b"bad")) == {"error": "limit"}


def run_coverage(path, pair=None, **changes):
    data = path.read_bytes()
    mapping = {
        "donor": "donor_id",
        "sample": "sample_id",
        "condition": "condition",
        "visit": "visit",
        **changes,
    }
    plan = {
        "operation": "anndata.donor_summary.v1"
        if "measurement" in mapping
        else "anndata.coverage.v1",
        "sha256": hashlib.sha256(data).hexdigest(),
        "mapping": mapping,
        "image": "a" * 64,
    }
    if pair:
        plan.update(operation="anndata.paired_change.v1", pair=pair)
    return h5ad.inspect_file(io.BytesIO(data), plan)


def cohort(tmp_path):
    obs = pd.DataFrame(
        {
            "donor_id": [
                "hiddenA",
                "hiddenA",
                "hiddenA",
                "hiddenB",
                None,
                "hiddenB",
                "hiddenC",
                "hiddenC",
            ],
            "sample_id": [
                "private1",
                "private1",
                "private2",
                "private1",
                None,
                "private3",
                "private4",
                "private5",
            ],
            "condition": ["A", "A", "A", "A", "A", "B", "B", None],
            "visit": pd.array([0, 0, 4, 0, 4, 0, None, 4], dtype="Int32"),
        },
        index=[f"private-{i}" for i in range(8)],
    )
    path = tmp_path / "cohort.h5ad"
    ad.AnnData(X=sparse.csr_matrix((8, 3)), obs=obs).write_h5ad(path)
    return path


def test_group_counts_preserve_missing_and_empty_strata(tmp_path):
    data = run_coverage(cohort(tmp_path))
    assert data["counts"] == {
        "observations": 8,
        "donor": {"missing": 1, "distinct": 3},
        "sample": {"missing": 1, "distinct": 5},
    }
    assert data["shared_donors"] == 1 and data["conflicting_samples"] == 1
    a, b, missing = data["groups"]
    assert [g["condition"] for g in data["groups"]] == ["A", "B", None]
    assert a["at_all_visits"] == 1 and b["at_all_visits"] == 0
    assert [v["visit"] for v in a["visits"]] == ["0", "4", None]
    assert [v["counts"]["observations"] for v in a["visits"]] == [3, 2, 0]
    assert a["visits"][0]["counts"]["donor"]["distinct"] == 2
    assert a["visits"][1]["counts"]["donor"]["missing"] == 1
    assert b["visits"][1]["counts"]["observations"] == 0
    assert b["visits"][2]["counts"]["observations"] == 1
    assert missing["counts"]["observations"] == 1
    assert "hidden" not in json.dumps(data) and "private" not in json.dumps(data)


def test_optional_dimensions_and_limits(tmp_path):
    path = cohort(tmp_path)
    data = run_coverage(path, condition="", sample="")
    assert len(data["groups"]) == 1 and data["counts"]["sample"] is None
    assert data["groups"][0]["at_all_visits"] == 1
    data = run_coverage(path, visit="")
    assert all(g["at_all_visits"] is None for g in data["groups"])
    for changes in [
        {"donor": ""},
        {"condition": "", "visit": ""},
        {"donor": "visit"},
        {"sample": "absent"},
    ]:
        assert run_coverage(path, **changes) == {"error": "mapping"}
    obs = pd.DataFrame(
        {"donor_id": ["masked"] * 9, "visit": list(range(9))}, index=[str(i) for i in range(9)]
    )
    ad.AnnData(X=np.zeros((9, 1)), obs=obs).write_h5ad(path)
    assert run_coverage(path, condition="", sample="") == {"error": "groups"}


def test_weight_donors_equally_with_missing_and_nonfinite_measurements(tmp_path):
    obs = pd.DataFrame(
        {
            "donor_id": ["private-A"] * 5
            + ["private-B", "private-C", "private-D", None, "private-A"],
            "condition": ["First"] * 9 + ["Second"],
            "score": [0, 2, 4, 6, np.nan, 12, -3, np.inf, 90, 5],
        },
        index=[str(i) for i in range(10)],
    )
    file = tmp_path / "measure.h5ad"
    ad.AnnData(X=sparse.csr_matrix((10, 1)), obs=obs).write_h5ad(file)
    result = run_coverage(file, measurement="score", sample="", visit="")
    first, second = (g["visits"][0] for g in result["groups"])
    # Per-donor medians are 3, 12, -3. The 4th recorded donor has no finite score.
    expected = obs.iloc[:9].replace([np.inf], np.nan).groupby("donor_id").score.median().dropna()
    summary = first["summary"]
    assert first["counts"]["donor"] == {"distinct": 4, "missing": 1}
    assert (summary["donors"], summary["used"], summary["missing"]) == (3, 6, 2)
    assert summary["statistics"] == pytest.approx(
        {"median": 3, "q1": 0, "q3": 7.5, "mean": 4, "sd": expected.std()}
    )
    assert second["summary"] == {"donors": 1, "used": 1, "missing": 0, "statistics": None}
    assert "private-" not in json.dumps(result)


def test_nullable_numeric_measurement_and_empty_combinations(tmp_path):
    path = cohort(tmp_path)
    with h5py.File(path, "r+") as root:
        obs = root["obs"]
        obs.copy("visit", "measurement")
        obs.attrs["column-order"] = [*obs.attrs["column-order"], "measurement"]
    result = run_coverage(path, measurement="measurement")
    a, b, _ = result["groups"]
    assert a["visits"][0]["summary"]["statistics"] == dict.fromkeys(
        ("mean", "median", "sd", "q1", "q3"), 0
    )
    assert b["visits"][1]["summary"] == {"donors": 0, "used": 0, "missing": 0, "statistics": None}
    assert b["visits"][2]["summary"] == {"donors": 0, "used": 0, "missing": 1, "statistics": None}


@pytest.mark.parametrize("kind", ["string", "category", "bool", "extreme", "integer", "same"])
def test_reject_nonmeasurement_fields(tmp_path, kind):
    path = example(tmp_path)
    if kind in ("extreme", "integer", "bool"):
        with h5py.File(path, "r+") as root:
            del root["obs/score"]
            root["obs/score"] = [{"extreme": 1e250, "integer": 2**53 + 1, "bool": True}[kind]] * 5
    field = {"string": "note", "category": "sample_id", "same": "visit"}.get(kind, "score")
    result = run_coverage(path, condition="", sample="", measurement=field)
    assert result == {"error": "mapping" if kind == "same" else "measurement"}


def test_paired_change_matches_medians_within_recorded_group_only(tmp_path):
    # A donor can appear more than once at a visit, or use the same ID in another group.
    obs = pd.DataFrame(
        [
            ("alpha", "pre", "A", 0),
            ("alpha", "pre", "A", 4),
            ("alpha", "post", "A", 6),
            ("beta", "pre", "A", 12),
            ("beta", "post", "A", 10),
            ("gamma", "pre", "A", 1000),
            ("gamma", "post", "A", np.nan),
            ("gamma", "post", "B", 9),
            ("delta", "pre", "B", 1),
            ("delta", "post", "B", 2),
            ("beta", None, "A", 999),
            (None, "post", "A", 500),
            ("epsilon", "pre", None, 3),
            ("epsilon", "post", None, 1),
        ],
        columns=["donor_id", "visit", "condition", "score"],
    )
    obs.index = obs.index.astype(str)
    path = tmp_path / "pairs.h5ad"
    ad.AnnData(X=sparse.csr_matrix((len(obs), 1)), obs=obs).write_h5ad(path)

    def run(a, b):
        return run_coverage(
            path, sample="", measurement="score", pair={"baseline": a, "followup": b}
        )

    result = run("pre", "post")
    a, b, gap = result["groups"]
    assert a["change"]["both_visits"] == 3
    assert a["change"]["donors"] == 2
    # Differences are +4 and -2. Subtracting unpaired visit medians would give -4.
    assert a["change"]["statistics"] == pytest.approx(
        dict(mean=1, median=1, q1=-0.5, q3=2.5, sd=np.sqrt(18))
    )
    assert b["change"] == dict(both_visits=1, donors=1, statistics=None)
    assert "change" not in gap and "alpha" not in json.dumps(result)
    reverse = run("post", "pre")["groups"][0]["change"]["statistics"]
    assert reverse["median"] == -1 and reverse["q1"] == -2.5 and reverse["q3"] == 0.5
    assert run("pre", "pre") == run("unknown", "post") == {"error": "mapping"}
