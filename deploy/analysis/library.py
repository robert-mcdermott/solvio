"""Closed, read-only inventory and single-field summaries inside the analysis image."""

import csv
import gzip
import hashlib
import json
import math
import os
import re
from contextlib import ExitStack

import numpy as np

BLOCK = 65536
MAX_BYTES = 256 << 20
MAX_VALUES = 64_000_000


class Unsupported(Exception):
    pass


def require(condition, reason="invalid"):
    if not condition:
        raise Unsupported(reason)


def check_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[\w .()+%:/-]{1,100}", name), "label")
    return name


def describe(name, shape, kind):
    return {"name": check_name(name), "shape": list(shape), "kind": kind}


def summary(blocks):
    """Merge block moments, then bin against fixed edges on a second pass."""
    n = missing = zeros = 0
    mean = m2 = 0.0
    low, high = math.inf, -math.inf
    for raw in blocks():
        require(raw.dtype.kind in "iuf" and raw.dtype.itemsize <= 8, "numeric")
        if raw.dtype.kind in "iu":
            require(np.all((raw >= -(2**53 - 1)) & (raw <= 2**53 - 1)), "numeric")
        values = raw.astype(np.float64, copy=False).ravel()
        values = values[~np.isnan(values)]
        missing += raw.size - values.size
        require(n + missing + values.size <= MAX_VALUES, "limit")
        if not values.size:
            continue
        require(np.max(np.abs(values)) <= 1e100, "numeric")
        low = min(low, float(values.min()))
        high = max(high, float(values.max()))
        zeros += values.size - int(np.count_nonzero(values))
        count = values.size
        center = float(values.mean())
        delta = center - mean
        m2 += float(np.sum((values - center) ** 2)) + delta**2 * n * count / (n + count)
        n += count
        mean += delta * count / n
    require(n, "empty")
    if low == high:
        mean, m2 = low, 0.0
    edges = [low, high]
    bins = [n]
    if low != high:
        edges = np.linspace(low, high, 9).tolist()
        require(len(set(edges)) == 9, "numeric")
        totals = np.zeros(8, dtype=np.int64)
        for raw in blocks():
            values = raw.astype(np.float64, copy=False).ravel()
            totals += np.histogram(values[~np.isnan(values)], bins=edges)[0]
        bins = totals.tolist()
        require(sum(bins) == n)
    return dict(
        observed=n,
        missing=missing,
        zeros=zeros,
        mean=mean,
        sd=math.sqrt(m2 / (n - 1)) if n > 1 else None,
        edges=edges,
        bins=bins,
    )


def child(group, name):
    import h5py

    require(isinstance(group, h5py.Group) and name not in ("", ".", ".."), "field")
    link = group.get(name, getlink=True)
    require(link is not None, "field")
    require(isinstance(link, h5py.HardLink), "link")
    node = group[name]
    if isinstance(node, h5py.Dataset):
        require(not node.is_virtual and not node.external, "link")
    return node


def hdf5(file, field):
    import h5py

    with h5py.File(file, "r", rdcc_nbytes=2 << 20) as root:

        def describe_node(path, node):
            numeric = (
                node.dtype.kind in "iuf"
                and node.dtype.itemsize <= 8
                and node.ndim in (1, 2)
                and node.shape is not None
            )
            return describe(path, node.shape or (), "numeric" if numeric else "other")

        if field is None:
            fields = []
            seen = set()

            def visit(group, path, depth):
                require(depth <= 8 and len(group) <= 512, "limit")
                key = h5py.h5o.get_info(group.id).addr
                if key in seen:
                    return
                seen.add(key)
                require(len(seen) <= 128, "limit")
                for name in group:
                    target = check_name(path + "/" + name)
                    node = child(group, name)
                    if isinstance(node, h5py.Group):
                        visit(node, target, depth + 1)
                    elif isinstance(node, h5py.Dataset):
                        require(len(fields) < 64, "limit")
                        fields.append(describe_node(target, node))

            visit(root, "", 0)
            require(fields, "empty")
            return fields, None

        node = root
        parts = field.removeprefix("/").split("/")
        require(len(parts) <= 9, "limit")
        for part in parts:
            node = child(node, part)
        require(isinstance(node, h5py.Dataset), "field")
        info = describe_node(field, node)
        require(info["kind"] == "numeric", "numeric")
        require(0 < math.prod(node.shape) <= MAX_VALUES, "limit")
        if node.chunks:
            require(math.prod(node.chunks) * node.dtype.itemsize <= 16 << 20, "limit")

        def blocks():
            if node.ndim == 1:
                for start in range(0, len(node), BLOCK):
                    yield node[start : start + BLOCK]
            else:
                height = max(1, BLOCK // node.shape[1])
                for i in range(0, len(node), height):
                    for j in range(0, node.shape[1], BLOCK):
                        yield node[i : i + height, j : j + BLOCK]

        return [info], summary(blocks)


def parquet(file, field):
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.ParquetFile(
        file,
        read_dictionary=[],
        thrift_string_size_limit=4 << 20,
        thrift_container_size_limit=100000,
        arrow_extensions_enabled=False,
    )
    schema = table.schema_arrow
    n = table.metadata.num_rows
    require(len(schema) <= 4096 and len(set(schema.names)) == len(schema), "limit")

    def info(col):
        numeric = pa.types.is_integer(col.type) or pa.types.is_floating(col.type)
        return describe(col.name, [n], "numeric" if numeric else "other")

    if field is None:
        require(0 < len(schema) <= 64, "limit")
        return [info(col) for col in schema], None
    require(field in schema.names, "field")
    column = info(schema.field(field))
    require(column["kind"] == "numeric", "numeric")
    require(n <= MAX_VALUES, "limit")

    def blocks():
        for batch in table.iter_batches(batch_size=BLOCK, columns=[field], use_threads=False):
            require(batch.num_columns == 1 and batch.schema.names == [field], "field")
            a = batch.column(0)
            if a.null_count:
                yield a.drop_null().to_numpy(zero_copy_only=False)
                yield np.full(a.null_count, np.nan)
            else:
                yield a.to_numpy(zero_copy_only=False)

    return [column], summary(blocks)


def delimited_rows(file, fmt):
    def rows():
        file.seek(0)
        stream = gzip.GzipFile(fileobj=file) if fmt.endswith(".gz") else file
        size = 0
        while line := stream.readline((1 << 20) + 1):
            size += len(line)
            require(len(line) <= 1 << 20 and size <= 512 << 20, "limit")
            yield line.decode("utf-8-sig" if size == len(line) else "utf-8")

    def reader():
        return csv.reader(rows(), delimiter="\t" if fmt.startswith("tsv") else ",", strict=True)

    header = [x.strip() for x in next(reader())]
    require(0 < len(header) <= 4096 and all(header) and len(set(header)) == len(header), "label")

    def records():
        parser = reader()
        next(parser)
        for record in parser:
            if not record:
                continue
            require(len(record) == len(header))
            yield record

    return header, records


def delimited(file, fmt, field):
    header, records = delimited_rows(file, fmt)
    if field is None:
        require(len(header) <= 64, "limit")
        n = sum(1 for _ in records())
        return [describe(name, [n], "column") for name in header], None
    require(field in header, "field")
    index = header.index(field)
    number = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")

    def blocks():
        values = []
        for record in records():
            value = record[index].strip()
            if value.lower() in ("", "na", "n/a", "nan", "null", "."):
                values.append(math.nan)
            else:
                require(number.fullmatch(value), "numeric")
                x = float(value)
                require(abs(x) <= 2**53 - 1, "numeric")
                values.append(x)
            if len(values) == BLOCK:
                yield np.array(values)
                values.clear()
        if values:
            yield np.array(values)

    stats = summary(blocks)
    return [describe(field, [stats["observed"] + stats["missing"]], "numeric")], stats


def run(stream):
    try:
        plan = json.loads(stream.readline(16384))
        specs = [plan] + ([plan["other"]] if plan.get("other") else []) + plan.get("additional", [])
        require(1 <= len(specs) <= 4, "limit")
        require(0 < sum(spec["size"] for spec in specs) <= MAX_BYTES, "limit")
        with ExitStack() as stack:
            files = []
            for spec in specs:
                file = stack.enter_context(os.fdopen(os.memfd_create("input"), "w+b"))
                remaining = spec["size"]
                digest = hashlib.sha256()
                while remaining > 0:
                    block = stream.read(min(remaining, 512 << 10))
                    require(block)
                    digest.update(block)
                    file.write(block)
                    remaining -= len(block)
                require(remaining == 0 and digest.hexdigest() == spec["sha256"])
                file.seek(0)
                files.append(file)
            require(not stream.read(1))
            file = files[0]
            fmt, field = plan["format"], plan["field"]
            if plan.get("method") or plan.get("discover") or fmt == "xlsx":
                if __package__:
                    from .stored import analyze
                else:
                    from stored import analyze

                return analyze(plan, files)
            if fmt == "hdf5":
                fields, stats = hdf5(file, field)
            elif fmt == "parquet":
                fields, stats = parquet(file, field)
            else:
                fields, stats = delimited(file, fmt, field)
        return {"plan": plan, "fields": fields, "stats": stats}
    except Unsupported as exc:
        return {"error": str(exc)}
    except Exception:
        # No exception content, malformed records or local paths cross the boundary.
        return {"error": "invalid"}
