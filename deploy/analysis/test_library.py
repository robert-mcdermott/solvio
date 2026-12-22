"""Optional tests of the closed readers on synthetic files only."""

import gzip
import io

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from deploy.analysis import library as reader


def test_chunked_inventory_and_measurements():
    buf = io.BytesIO()
    x = np.arange(210000, dtype=float).reshape(3, -1)
    x[1, 40000] = np.nan
    with h5py.File(buf, "w") as file:
        file.create_dataset("assay/score", data=x, compression="gzip")
        file.create_dataset("assay/name", data=[b"secret"])
    fields, stats = reader.hdf5(buf, None)
    assert len(fields) == 2 and stats is None and "secret" not in str(fields)
    fields, stats = reader.hdf5(buf, "/assay/score")
    assert fields[0]["shape"] == [3, 70000]
    assert stats["zeros"] == 1 and stats["missing"] == 1
    assert stats["mean"] == pytest.approx(np.nanmean(x))
    assert stats["sd"] == pytest.approx(np.nanstd(x, ddof=1))
    assert stats["bins"] == np.histogram(x[np.isfinite(x)], bins=8)[0].tolist()
    with pytest.raises(reader.Unsupported, match="numeric"):
        reader.hdf5(buf, "/assay/name")


def test_hard_links_only():
    buf = io.BytesIO()
    with h5py.File(buf, "w") as file:
        file["alias"] = h5py.SoftLink("/assay")
        file["external"] = h5py.ExternalLink("missing.h5", "/assay")
    for name in (None, "/alias", "/external"):
        with pytest.raises(reader.Unsupported, match="link"):
            reader.hdf5(buf, name)


def test_parquet_and_delimited():
    buf = io.BytesIO()
    pq.write_table(
        pa.table({"value": [None, 1, 0, 2], "label": ["unused"] * 4}), buf, row_group_size=2
    )
    fields, stats = reader.parquet(buf, "value")
    assert fields[0]["shape"] == [4] and stats["observed"] == 3 and stats["missing"] == 1
    assert stats["sd"] == stats["mean"] == 1
    data = gzip.compress(b'value\tlabel\nNA\t"a\nb"\n1\tb\n0\tc\n2\td\n')
    assert reader.delimited(io.BytesIO(data), "tsv.gz", "value") == (fields, stats)
    with pytest.raises(reader.Unsupported, match="numeric"):
        reader.parquet(buf, "label")
    with pytest.raises(reader.Unsupported):
        reader.delimited(io.BytesIO(b"a,b\n1,2\n3"), "csv", "a")
