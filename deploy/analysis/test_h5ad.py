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
    assert report["fields"]["visit"] == {"distinct": 3, "missing": 1, "units": "week"}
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
