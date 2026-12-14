"""Read a bounded AnnData subset inside the isolated analysis image only."""

import hashlib
import io
import math
import re

import h5py
import numpy as np

LIMIT = 32 * 1024**2


class Invalid(Exception):
    pass


def require(ok, reason="invalid"):
    if not ok:
        raise Invalid(reason)


def label(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[\w .()+%:-]{1,80}", value)
        and value.strip()
        and value not in (".", ".."),
        "label",
    )
    return str(value)


def child(group, name):
    # Never follow paths supplied through attributes, soft links or external links.
    require(isinstance(group, h5py.Group))
    label(name)
    require(isinstance(group.get(name, getlink=True), h5py.HardLink))
    node = group[name]
    if isinstance(node, h5py.Dataset):
        require(not node.is_virtual and not node.external)
    else:
        require(isinstance(node, h5py.Group))
    return node


def vector(node, length=None, kinds="biufOS"):
    require(isinstance(node, h5py.Dataset) and node.ndim == 1 and node.dtype.kind in kinds)
    if length is not None:
        require(len(node) == length)
    return node


def series_length(node):
    # Only read shapes for index arrays, including nullable string indices.
    if isinstance(node, h5py.Dataset):
        return len(vector(node))
    if node.attrs.get("encoding-type") == "categorical":
        return len(vector(child(node, "codes"), kinds="iu"))
    require(
        node.attrs.get("encoding-type")
        in ("nullable-integer", "nullable-boolean", "nullable-string-array"),
        "encoding",
    )
    size = len(vector(child(node, "values")))
    vector(child(node, "mask"), size, "b")
    return size


def frame(root, key):
    table = child(root, key)
    require(
        isinstance(table, h5py.Group)
        and table.attrs.get("encoding-type") == "dataframe"
        and table.attrs.get("encoding-version") == "0.2.0",
        "encoding",
    )
    index = label(table.attrs["_index"])
    length = series_length(child(table, index))
    require(0 < length <= 100_000, "limit")
    columns = table.attrs["column-order"]
    require(columns.ndim == 1 and len(columns) <= 64, "limit")
    names = [label(name) for name in columns]
    require(len(table) == len(names) + 1 and index not in names and len(set(names)) == len(names))
    for name in names:
        require(series_length(child(table, name)) == length, "shape")
    return table, length, names


def units(node):
    values = [label(node.attrs[key]) for key in ("units", "unit") if key in node.attrs]
    require(len(set(values)) <= 1)
    return values[0] if values else None


def matrix(node, shape):
    if isinstance(node, h5py.Dataset):
        require(
            node.attrs.get("encoding-type") == "array" and node.dtype.kind in "biuf", "encoding"
        )
        require(node.shape == shape, "shape")
        storage = "dense"
    else:
        encoding = node.attrs.get("encoding-type")
        require(encoding in ("csr_matrix", "csc_matrix"), "encoding")
        dims = node.attrs["shape"]
        require(dims.dtype.kind in "iu" and tuple(dims) == shape, "shape")
        storage = encoding[:3]
        count = len(vector(child(node, "data"), kinds="biuf"))
        vector(child(node, "indices"), count, "iu")
        vector(child(node, "indptr"), shape[0 if storage == "csr" else 1] + 1, "iu")
    return {"storage": storage, "units": units(node)}


def values(node, length):
    data = vector(node, length)
    require(data.dtype.itemsize <= 256, "limit")
    if h5py.check_string_dtype(data.dtype):
        return data.asstr()[:]
    require(data.dtype.kind in "biuf", "encoding")
    return data[:]


def normalized(value):
    if isinstance(value, str):
        require(len(value) <= 256, "limit")
        return value if value.strip() else None
    if isinstance(value, np.floating) and not math.isfinite(value):
        return None
    return value


def plain_values(node, length):
    if isinstance(node, h5py.Dataset):
        return values(node, length)
    raw = values(child(node, "values"), length)
    mask = vector(child(node, "mask"), length, "b")[:]
    return [None if hidden else v for v, hidden in zip(raw, mask, strict=True)]


def annotation(node, length):
    if node.attrs.get("encoding-type") == "categorical":
        labels = child(node, "categories")
        size = series_length(labels)
        require(size <= 100_000, "limit")
        categories = plain_values(labels, size)
        codes = vector(child(node, "codes"), length, "iu")[:]
        require(int(codes.min()) >= -1 and int(codes.max()) < size)
        items = (None if code == -1 else categories[code] for code in codes)
    else:
        items = plain_values(node, length)
    distinct = set()
    missing = 0
    for item in items:
        value = normalized(item)
        if value is None:
            missing += 1
        else:
            distinct.add(value)
    return {"missing": missing, "distinct": len(distinct), "units": units(node)}


def inspect_file(stream):
    try:
        data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, "limit")
        with h5py.File(io.BytesIO(data), "r") as root:
            require(
                root.attrs.get("encoding-type") == "anndata"
                and root.attrs.get("encoding-version") == "0.1.0",
                "encoding",
            )
            obs, rows, fields = frame(root, "obs")
            _, columns, _ = frame(root, "var")
            require(rows * len(fields) <= 2_000_000, "limit")
            shape = (rows, columns)
            x = matrix(child(root, "X"), shape) if "X" in root else None
            layers = {}
            if "layers" in root:
                group = child(root, "layers")
                require(isinstance(group, h5py.Group) and len(group) <= 16, "limit")
                for name in group:
                    layers[name] = matrix(child(group, name), shape)
            return {
                "sha256": hashlib.sha256(data).hexdigest(),
                "observations": rows,
                "variables": columns,
                "X": x,
                "layers": layers,
                "fields": {name: annotation(child(obs, name), rows) for name in fields},
            }
    except Invalid as exc:
        return {"error": str(exc)}
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, AttributeError, OverflowError):
        return {"error": "invalid"}
