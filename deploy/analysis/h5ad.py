"""Read a bounded AnnData subset inside the isolated analysis image only."""

import hashlib
import io
import math
import re
import statistics
from collections import defaultdict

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


def annotation_values(node, length):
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
    return (normalized(item) for item in items)


def annotation(node, length):
    distinct = set()
    missing = 0
    for value in annotation_values(node, length):
        if value is None:
            missing += 1
        else:
            distinct.add(value)
    result = {"missing": missing, "distinct": len(distinct), "units": units(node)}
    if numeric(node):
        result["numeric"] = True
    return result


def numeric(node):
    if isinstance(node, h5py.Dataset):
        return node.dtype.kind in "iuf" and node.dtype.itemsize <= 8
    return (
        node.attrs.get("encoding-type") == "nullable-integer"
        and child(node, "values").dtype.kind in "iu"
    )


def donor_summary(indices, donors, measurements):
    # Each donor contributes once per stratum, even with unequal observations per sample.
    by_donor = defaultdict(list)
    missing = used = 0
    for i in indices:
        value = measurements[i]
        if value is None:
            missing += 1
        elif donors[i] is not None:
            require(abs(float(value)) <= 1e100, "measurement")
            if isinstance(value, np.integer):
                require(abs(int(value)) <= 2**53 - 1, "measurement")
            by_donor[donors[i]].append(float(value))
            used += 1
    medians = {donor: statistics.median(rows) for donor, rows in by_donor.items()}
    return {
        "donors": len(medians),
        "used": used,
        "missing": missing,
        "statistics": describe(medians.values()),
    }, medians


def describe(measurements):
    values = sorted(measurements)
    stats = None
    if len(values) >= 2:
        q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
        stats = {
            "q1": q1,
            "median": median,
            "q3": q3,
            "mean": statistics.mean(values),
            "sd": statistics.stdev(values),
        }
        # Normalize signed zero before the JSON round trip through the browser.
        stats = {key: value or 0.0 for key, value in stats.items()}
    return stats


def paired_change(baseline, followup):
    before_ids, before = baseline
    after_ids, after = followup
    paired = before.keys() & after.keys()
    return {
        "both_visits": len(before_ids & after_ids),
        "donors": len(paired),
        "statistics": describe(after[d] - before[d] for d in paired),
    }


def levels(values):
    unique = set(values)
    ordered = sorted(unique - {None})
    require(len(ordered) <= 8, "groups")
    if None in unique:
        ordered.append(None)
    return ordered


def display(value):
    if value is None:
        return None
    text = label(str(value))
    require(text == text.strip() and len(text) <= 40, "label")
    return text


def coverage(obs, rows, fields, plan):
    mapping = plan["mapping"]
    names = [name for name in mapping.values() if name]
    require(mapping["donor"] and (mapping["condition"] or mapping["visit"]), "mapping")
    require(len(set(names)) == len(names) and set(names) <= set(fields), "mapping")
    measure = mapping.get("measurement")
    pair = plan.get("pair")
    operation = plan["operation"]
    require(bool(pair) == (operation == "anndata.paired_change.v1"), "mapping")
    require(
        bool(measure) == (operation in ("anndata.donor_summary.v1", "anndata.paired_change.v1")),
        "mapping",
    )
    if measure:
        require(numeric(child(obs, measure)), "measurement")
    columns = {}
    for role, name in mapping.items():
        values = list(annotation_values(child(obs, name), rows)) if name else [None] * rows
        require(not name or any(value is not None for value in values), "mapping")
        columns[role] = values

    conditions = levels(columns["condition"])
    visits = levels(columns["visit"])
    if pair:
        labels = {display(v) for v in visits if v is not None}
        require(len({pair["baseline"], pair["followup"]} & labels) == 2, "mapping")
    by_group = defaultdict(list)
    donor_groups = defaultdict(set)
    sample_donors = defaultdict(set)
    for i, (donor, sample, condition, visit) in enumerate(
        zip(
            columns["donor"], columns["sample"], columns["condition"], columns["visit"], strict=True
        )
    ):
        by_group[condition, visit].append(i)
        if donor is not None:
            if condition is not None:
                donor_groups[donor].add(condition)
            if sample is not None:
                sample_donors[sample].add(donor)

    def counts(indices):
        result = {"observations": len(indices)}
        for role in ("donor", "sample"):
            if not mapping[role]:
                result[role] = None
                continue
            values = [columns[role][i] for i in indices]
            result[role] = {"missing": values.count(None), "distinct": len(set(values) - {None})}
        return result

    groups = []
    for condition in conditions:
        slices = []
        common = None
        endpoints = {}
        within = []
        for visit in visits:
            indices = by_group[condition, visit]
            within.extend(indices)
            item = {"visit": display(visit), "counts": counts(indices)}
            if measure:
                item["summary"], medians = donor_summary(
                    indices, columns["donor"], columns["measurement"]
                )
            slices.append(item)
            if visit is not None:
                donors = {columns["donor"][i] for i in indices} - {None}
                if pair and item["visit"] in pair.values():
                    endpoints[item["visit"]] = donors, medians
                common = donors if common is None else common & donors
        groups.append(
            {
                "condition": display(condition),
                "counts": counts(within),
                "at_all_visits": len(common) if len(set(visits) - {None}) >= 2 else None,
                "visits": slices,
            }
        )
        if pair and (not mapping["condition"] or condition is not None):
            groups[-1]["change"] = paired_change(
                endpoints[pair["baseline"]], endpoints[pair["followup"]]
            )
    return {
        "plan": plan,
        "counts": counts(range(rows)),
        "groups": groups,
        "shared_donors": sum(len(groups) > 1 for groups in donor_groups.values()),
        "conflicting_samples": sum(len(ids) > 1 for ids in sample_donors.values()),
    }


def inspect_file(stream, plan=None):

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
            fingerprint = hashlib.sha256(data).hexdigest()
            if plan is not None:
                require(plan["sha256"] == fingerprint, "mapping")
                return coverage(obs, rows, fields, plan)
            return {
                "sha256": fingerprint,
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
