"""Bounded worksheet and table analysis in the private reader image."""

import math
import re
from array import array
from bisect import bisect_right
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from itertools import islice
from zipfile import ZipFile

import numpy as np

if __package__:
    from .library import (
        BLOCK,
        Unsupported,
        check_name,
        child,
        delimited_rows,
        describe,
        require,
        summary,
    )
else:
    from library import (
        BLOCK,
        Unsupported,
        check_name,
        child,
        delimited_rows,
        describe,
        require,
        summary,
    )

MISSING = {"", "na", "n/a", "null", "nan", "."}
NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def missing(v):
    return (
        v is None
        or (isinstance(v, str) and v.strip().lower() in MISSING)
        or (isinstance(v, float) and math.isnan(v))
    )


def number(v):
    if missing(v):
        return math.nan
    if isinstance(v, str):
        require(NUMBER.fullmatch(v.strip()), "numeric")
    else:
        require(type(v) in (int, float), "numeric")
    x = float(v)
    require(abs(x) <= 2**53 - 1, "numeric")
    return x


def identifier(value):
    require(not missing(value), "key")
    if type(value) in (int, float):
        require(abs(value) <= 2**53 - 1 and int(value) == value, "key")
        value = str(int(value))
    require(isinstance(value, str) and len(value) <= 120 and value == value.strip(), "key")
    return value


@contextmanager
def worksheets(file):
    from openpyxl import load_workbook
    from openpyxl.xml import DEFUSEDXML

    require(DEFUSEDXML, "workbook")
    with ZipFile(file) as archive:
        entries = archive.infolist()
        require(len(entries) <= 2048 and sum(e.file_size for e in entries) <= 128 << 20, "limit")
        require(len({e.filename for e in entries}) == len(entries), "workbook")
        for e in entries:
            name = e.filename.lower()
            require(
                not (
                    e.flag_bits & 1
                    or name.endswith(".bin")
                    or name.startswith(("xl/externallinks/", "xl/embeddings/"))
                ),
                "workbook",
            )
    # Do not load formula caches, resolve links, evaluate cells or trust sheet dimensions.
    book = load_workbook(file, read_only=True, data_only=False, keep_links=False)
    try:
        visible = [ws for ws in book.worksheets if ws.sheet_state == "visible"]
        require(0 < len(visible) <= 64, "workbook")
        yield visible
    finally:
        book.close()


@contextmanager
def workbook(file, sheet):
    with worksheets(file) as visible:
        if not sheet and len(visible) > 1:
            yield None, [ws.title for ws in visible]
            return
        ws = next((ws for ws in visible if not sheet or ws.title == sheet), None)
        require(ws is not None, "sheet")
        yield sheet_table(ws)


def sheet_table(ws):
    ws.reset_dimensions()

    def rows():
        scanned = 0
        for i, row in enumerate(ws.iter_rows()):
            scanned += len(row)
            require(i <= 200000 and len(row) <= 1024 and scanned <= 2000000, "limit")
            require(all(c.data_type not in ("f", "e") for c in row), "formula")
            yield [c.value for c in row]

    first = next(rows(), [])
    while first and first[-1] is None:
        first.pop()
    require(first and all(isinstance(h, str) and h.strip() for h in first), "label")
    names = [h.strip() for h in first]
    require(len(set(names)) == len(names), "label")

    def records(columns):
        ix = [names.index(c) for c in columns]
        it = rows()
        next(it)
        for row in it:
            if all(v is None for v in row):
                continue
            require(all(v is None for v in row[len(names) :]), "label")
            yield tuple(row[i] if i < len(row) else None for i in ix)

    return names, records


def unit_scale(unit):
    # Duration ratios are exact for elapsed offsets only. Months and years
    # cannot be assigned a fixed number of days.
    unit = unit.replace("μ", "u").replace("µ", "u")
    times = {"minutes": 1, "hours": 60, "days": 1440, "weeks": 10080}
    if unit in times:
        return "elapsed", Decimal(times[unit])
    match = re.fullmatch(r"(kg|g|mg|ug|ng|pg|mol|mmol|umol|nmol)/(L|dL|mL|uL)", unit)
    require(match, "mapping")
    amount, volume = match.groups()
    base = "mol" if amount.endswith("mol") else "g"
    powers = {"k": 3, "": 0, "d": -1, "m": -3, "u": -6, "n": -9, "p": -12}
    return base, Decimal(10) ** (powers[amount.removesuffix(base)] - powers[volume[:-1]])


def mapped_value(value, unit, target):
    if missing(value) or not target:
        return value
    require(not missing(unit), "mapping")
    if unit == target:
        return value
    dimension, scale = unit_scale(unit)
    other, result = unit_scale(target)
    require(dimension == other, "mapping")
    text = value.strip()
    require(len(text) <= 48 and NUMBER.fullmatch(text), "mapping")
    numeric = Decimal(text)
    require(numeric.is_finite() and -100 <= numeric.adjusted() <= 16, "mapping")
    return format(numeric * scale / result, "f")


def mapped_reader(names, reader, bindings):
    # Expose the same virtual columns to discovery, matching and every fit.
    # Never parse participant identifiers as numbers or change the source bytes.
    mapping = {b["column"]: b for b in bindings}
    require(len(mapping) == len(bindings) and mapping.keys() <= set(names), "mapping")
    index = {name: i for i, name in enumerate(names)}
    aliases = {}
    for name in names:
        b = mapping.get(name)
        alias = b["field"] if b else name
        require(alias not in aliases and (alias == name or alias not in names), "mapping")
        if b:
            units = b.get("unitColumn")
            require(not units or (units in index and units not in mapping), "mapping")
            if PERSON.fullmatch(name) or PERSON.fullmatch(alias):
                require(PERSON.fullmatch(alias) and not b.get("target"), "mapping")
            if units:
                unit_scale(b["target"])
            if b.get("target") and not units:
                mapped_value("1", b["unit"], b["target"])
        aliases[alias] = name

    def records(columns):
        selected = []
        for column in columns:
            require(column in aliases, "field")
            name = aliases[column]
            b = mapping.get(name, {})
            selected.append(
                (index[name], b.get("unit"), index.get(b.get("unitColumn")), b.get("target"))
            )
        for row in reader():
            yield tuple(
                mapped_value(row[i], row[j] if j is not None else unit, target)
                if target
                else row[i]
                for i, unit, j, target in selected
            )

    return list(aliases), records


def input_specs(plan):
    specs = [plan, plan["other"], *plan.get("additional", [])] if plan.get("other") else [plan]
    bindings = plan.get("bindings")
    if not bindings:
        return specs
    require(all(0 <= b["source"] < len(specs) for b in bindings), "mapping")
    return [
        dict(spec, _bindings=[b for b in bindings if b["source"] == i])
        for i, spec in enumerate(specs)
    ]


@contextmanager
def table(file, spec, selected):
    fmt = spec["format"]
    if fmt == "xlsx":
        with workbook(file, spec.get("sheet")) as data:
            yield data
    elif fmt == "parquet":
        import pyarrow.parquet as pq

        data = pq.ParquetFile(
            file,
            thrift_string_size_limit=4 << 20,
            thrift_container_size_limit=100000,
            arrow_extensions_enabled=False,
        )
        names = data.schema_arrow.names
        require(len(names) <= 4096 and len(names) == len(set(names)), "label")

        def records(columns):
            for batch in data.iter_batches(batch_size=8192, columns=columns, use_threads=False):
                require(batch.schema.names == columns, "field")
                yield from zip(*(c.to_pylist() for c in batch.columns), strict=True)

        yield names, records
    elif fmt == "hdf5":
        import h5py

        with h5py.File(file, "r", rdcc_nbytes=2 << 20) as root:
            nodes = []
            for path in selected:
                node = root
                for part in path.removeprefix("/").split("/"):
                    node = child(node, part)
                require(
                    isinstance(node, h5py.Dataset)
                    and node.ndim == 1
                    and node.dtype.kind in "iuf"
                    and node.dtype.itemsize <= 8
                    and not h5py.check_enum_dtype(node.dtype),
                    "numeric",
                )
                require(
                    not node.chunks or node.chunks[0] * node.dtype.itemsize <= 16 << 20, "limit"
                )
                nodes.append(node)
            require(len({len(node) for node in nodes}) == 1, "align")

            def records(columns):
                for i in range(0, len(nodes[0]), BLOCK):
                    yield from zip(*(node[i : i + BLOCK].tolist() for node in nodes), strict=True)

            yield selected, records
    else:
        names, reader = delimited_rows(file, fmt)
        if spec.get("_bindings"):
            yield mapped_reader(names, reader, spec["_bindings"])
            return

        def records(columns):
            ix = [names.index(c) for c in columns]
            for row in reader():
                yield tuple(row[i] for i in ix)

        yield names, records


class Coverage:
    """Streaming numeric summaries for selection checks. Never retain labels or identifiers."""

    def __init__(self, numeric):
        self.numeric = numeric
        self.n = 0
        self.mean = self.m2 = 0.0

    def add(self, value):
        if missing(value):
            return
        self.n += 1
        if self.numeric:
            try:
                x = number(value)
            except Unsupported:
                # Unmatched records may contain text outside the model's coding.
                self.numeric = False
                return
            delta = x - self.mean
            self.mean += delta / self.n
            self.m2 += delta * (x - self.mean)

    def summary(self):
        if not self.numeric or self.n < 10:
            return dict(n=self.n, mean=None, sd=None)
        return dict(n=self.n, mean=self.mean, sd=math.sqrt(max(0, self.m2) / (self.n - 1)))


def joined(tables, columns, key, counts, *, refit=False, audit=None):
    (left, read_left), (right, read_right) = tables
    require(key in left and key in right and key not in columns, "key")
    require(all((n in left) != (n in right) for n in columns), "ambiguous")
    a = [c for c in columns if c in left]
    b = [c for c in columns if c in right]
    # A later revision can drop every predictor from one side. Keep the matched population.
    require(refit or (a and b), "ambiguous")

    def record(names, values, matched):
        if audit:
            for name, value in zip(names, values, strict=True):
                if name in audit:
                    audit[name][matched].add(value)

    lookup = {}
    for raw, *values in read_right([key, *b]):
        id_ = identifier(raw)
        require(id_ not in lookup, "key")
        require(len(lookup) < 100000 and all(len(str(v)) <= 120 for v in values), "limit")
        lookup[id_] = values
    seen = set()
    for raw, *values in read_left([key, *a]):
        id_ = identifier(raw)
        require(id_ not in seen, "key")
        require(len(seen) < 100000, "limit")
        seen.add(id_)
        if id_ not in lookup:
            record(a, values, False)
            counts["left_only"] += 1
            continue
        row = dict(zip(a + b, values + lookup.pop(id_), strict=True))
        record(row.keys(), row.values(), True)
        yield tuple(row[n] for n in columns)
    if audit:
        for values in lookup.values():
            record(b, values, False)
    counts["right_only"] = len(lookup)
    require(len(seen) > counts["left_only"], "align")


def estimate(label, value, se, df):
    from scipy.special import stdtrit

    span = float(stdtrit(df, 0.975)) * se
    return dict(label=label, value=float(value), low=float(value - span), high=float(value + span))


def fit(method, columns, records, counts):
    data = array("d")
    groups = {}
    for i, row in enumerate(records):
        require(i < 1000000 and (i + 1) * len(columns) <= 4000000, "limit")
        if method == "groups":
            y = number(row[0])
            if missing(row[1]) or math.isnan(y):
                counts["missing"] += 1
                continue
            group = str(row[1])
            require(re.fullmatch(r"[\w .()+%:/-]{1,48}", group) and group == group.strip(), "label")
            index = groups.setdefault(group, len(groups))
            require(index < 2, "groups")
            data.extend((y, index))
        else:
            values = [number(v) for v in row]
            if any(math.isnan(v) for v in values):
                counts["missing"] += 1
                continue
            data.extend(values)
    matrix = np.frombuffer(data, dtype=float).reshape(-1, len(columns))
    n = len(matrix)
    require(n >= max(4, len(columns) + 1), "few")
    y = matrix[:, 0]
    output = dict(**counts, used=n, groups=[], r2=None)
    if method == "groups":
        require(len(groups) == 2, "groups")
        means = []
        variances = []
        denom = 0.0
        for label in sorted(groups):
            v = y[matrix[:, 1] == groups[label]]
            require(len(v) >= 2, "few")
            mean = float(v.mean())
            var = float(v.var(ddof=1)) / len(v)
            denom += var**2 / (len(v) - 1)
            means.append(mean)
            variances.append(var)
            output["groups"].append(dict(label=label, count=len(v), mean=mean))
        total = sum(variances)
        require(total > 0 and denom > 0, "variation")
        first, last = output["groups"]
        terms = [
            estimate(
                last["label"] + " − " + first["label"],
                means[1] - means[0],
                math.sqrt(total),
                total**2 / denom,
            )
        ]
    elif method == "correlation":
        x = matrix[:, 1]
        require(x.std() > 0 and y.std() > 0, "variation")
        r = float(np.clip(np.dot((x - x.mean()) / x.std(), (y - y.mean()) / y.std()) / n, -1, 1))
        require(abs(r) < 1 - 1e-14, "perfect")
        half = 1.959963984540054 / math.sqrt(n - 3)
        t = math.atanh(r)
        terms = [
            dict(label="Pearson r", value=r, low=math.tanh(t - half), high=math.tanh(t + half))
        ]
    else:
        if __package__:
            from .investigate import Linear
        else:
            from investigate import Linear
        model = Linear(matrix)
        terms = [model.term(name, i) for i, name in enumerate(columns[1:])]
        output["r2"] = model.r2
        output["intercept"] = model.intercept
    return dict(**output, terms=terms)


def id_name(name):
    return bool(
        re.fullmatch(
            r"(?:id|[\w .-]+[ ._-]id|(?:person|subject|patient|sample|record|participant|study|case|donor|visit)id)",
            name,
            re.I,
        )
    )


def extreme_values(values):
    """Exploratory outer fences. A constant central range gives no scale."""
    observed = values[~np.isnan(values)]
    if len(observed) >= 12:
        q1, q3 = np.quantile(observed, [0.25, 0.75])
        fence = 3 * (q3 - q1)
        if fence > 0:
            return (values < q1 - fence) | (values > q3 + fence)
    return np.zeros(len(values), dtype=bool)


def profile(names, read, budget, paired, explicit):
    # Keep identifiers in the isolated process only, and only for candidate keys.
    budget["columns"] -= len(names)
    require(budget["columns"] >= 0, "limit")
    keys = {name: set() for name in names if id_name(name) or name == explicit}
    # Detect clustered rows without disclosing participant labels or retaining unbounded ID sets.
    subjects = {
        name: set()
        for name in names
        if not paired
        and re.fullmatch(r"(?:person|subject|patient|participant)[ ._-]?id", name, re.I)
    }
    columns = [dict(name=check_name(name), missing=0) for name in names]
    numeric = [True] * len(names)
    levels = [set() for _ in names]
    schemes = [set() for _ in names]
    # Paired discovery is bounded to four million cells across all tables.
    measures = [array("d") for _ in names]
    rows = 0
    for row in read(names):
        rows += 1
        budget["cells"] -= len(row)
        require(budget["cells"] >= 0 and rows <= (100000 if paired else 1000000), "limit")
        for i, v in enumerate(row):
            name = names[i]
            if paired and name in keys and keys[name] is not None:
                try:
                    key = identifier(v)
                    require(key not in keys[name], "key")
                except Unsupported:
                    keys[name] = None
                else:
                    budget["ids"] -= 1
                    require(budget["ids"] >= 0, "limit")
                    keys[name].add(key)
            if missing(v):
                columns[i]["missing"] += 1
                continue
            if name in subjects and rows <= 100000 and not columns[i].get("repeated"):
                value = str(v)
                if len(value) <= 120:
                    if value in subjects[name]:
                        columns[i]["repeated"] = True
                        subjects[name].clear()
                    elif budget["ids"] > 0:
                        budget["ids"] -= 1
                        subjects[name].add(value)
            if name in keys:
                continue
            if paired:
                text = str(v).strip().lower()
                if text in {"yes", "no", "true", "false"}:
                    schemes[i].add("yn" if text in {"yes", "no"} else "tf")
                elif re.fullmatch(r"[01](?:\.0+)?", text):
                    schemes[i].add("01")
                else:
                    schemes[i].add("number" if NUMBER.fullmatch(text) else "text")
            if numeric[i]:
                try:
                    value = number(v)
                    if paired:
                        measures[i].append(value)
                except Unsupported:
                    numeric[i] = False
            if len(levels[i]) < 3:
                levels[i].add(str(v)[:121])
    for i, col in enumerate(columns):
        name = col["name"]
        if name in keys:
            col["kind"] = (
                "identifier" if paired and keys[name] is not None and rows else "blocked_id"
            )
            if not paired:
                col["kind"] = "identifier"
        elif len(levels[i]) < 2:
            col["kind"] = "constant"
        elif len(levels[i]) == 2 and all(
            re.fullmatch(r"[\w .()+%:/-]{1,48}", v) and v.strip() == v for v in levels[i]
        ):
            col["kind"] = "binary_numeric" if numeric[i] else "binary"
        else:
            col["kind"] = "numeric" if numeric[i] else "other"
        if paired and name not in keys:
            if col["kind"] == "numeric" and not VISIT.fullmatch(name):
                count = int(extreme_values(np.asarray(measures[i])).sum())
                if count:
                    col["extreme"] = count
            kinds = schemes[i]
            if len(kinds & {"01", "yn", "tf"}) > 1:
                col["issue"] = "mixed_codes"
            elif len(levels[i]) > len({v.strip().casefold() for v in levels[i]}):
                col["issue"] = "label_variants"
            elif "text" in kinds and kinds & {"number", "01"}:
                col["issue"] = "mixed_type"
            elif numeric[i] and len(levels[i]) == 2 and min(measures[i]) == max(measures[i]):
                col["issue"] = "label_variants"
    return dict(rows=rows, columns=columns), keys


PERSON = re.compile(r"(?:person|subject|patient|participant)[ ._-]?id", re.I)
VISIT = re.compile(
    r"(?:visit[ ._-]?(?:id|number|day|week|month)|visit|time[ ._-]?point|days?|weeks?|months?|years?)",
    re.I,
)
OFFSET = re.compile(r"(?:visit[ ._-]?)?(?:days?|weeks?|months?|years?)", re.I)


def visit_label(visit, value):
    if not OFFSET.fullmatch(visit):
        return identifier(value)
    # Offsets are quantities. Numeric equivalents like 0 and 0.0 must never
    # introduce two visits at baseline, even across different file formats.
    text = str(value)
    require(len(text) <= 48 and re.fullmatch(r"[+-]?[0-9]+(?:[.][0-9]+)?", text), "panel")
    return Decimal(text)


def past_labs(window, headers, many, visit, common, records, schedule):
    """Align on the outcome clock. A lab can inform more than one visit."""
    require(len(many) == 2 and re.fullmatch(r"(?:visit[ ._-]?)?days?", visit, re.I), "window")

    def norm(name):
        return re.sub("[ _-]+", " ", name.lower())

    hits = [
        i for i, names in enumerate(headers) for c in names if norm(c) == norm(window["exposure"])
    ]
    require(len(hits) == 1 and hits[0] in many, "window")
    source = hits[0]
    anchor = next(i for i in many if i != source)
    times = defaultdict(list)
    for pid, day in records[source]:
        if pid in common:
            times[pid].append(day)
    for days in times.values():
        days.sort()
    aligned, extra = {}, {}
    no_prior = stale = 0
    limit = window["days"]
    prior = 0
    oldest = 0
    for pid, day in records[anchor]:
        days = times.get(pid)
        if not days:
            continue
        index = bisect_right(days, day) - 1
        if index < 0:
            no_prior += 1
            continue
        age = day - days[index]
        if age > limit:
            stale += 1
            if schedule is not None and age <= min(365, 2 * limit):
                extra[pid, day] = (pid, days[index])
        else:
            aligned[pid, day] = (pid, days[index])
            prior += int(age > 0)
            oldest = max(oldest, age)
    require(aligned, "no_recent_lab")
    if schedule is not None:
        schedule.update(no_prior=no_prior, stale=stale, extra=extra, short=array("B"))
    return aligned, dict(
        lab=source,
        anchor=anchor,
        days=window["days"],
        prior=prior,
        distinct=len(set(aligned.values())),
        oldest=float(oldest),
    )


def align_panel(tables, plan, columns, schedule=None):
    """Inspect and execute the same participant and visit alignment.

    A visit is a compound key, never a row position or a cross product.
    All labels and values stay in this process.
    """
    headers = [set(names) for names, _ in tables]
    keys = {c for names in headers for c in names if PERSON.fullmatch(c)}
    require(len(keys) == 1, "panel")
    key = keys.pop()
    require(all(key in names for names in headers) and plan.get("key") in (None, key), "panel")
    people, sizes, many = [], [], []
    for i, (_, read) in enumerate(tables):
        ids = set()
        n = 0
        for (pid,) in read([key]):
            n += 1
            require(n <= 100000, "limit")
            ids.add(identifier(pid))
        if n > len(ids):
            many.append(i)
        people.append(ids)
        sizes.append(n)
    if any(any(VISIT.fullmatch(c) for c in names) for names in headers):
        require(all(any(VISIT.fullmatch(c) for c in headers[i]) for i in many), "duplicate_person")
    require(0 < len(many) <= 3, "panel")
    common = set.intersection(*people)
    shared = set.intersection(*(headers[i] for i in many))
    visits = [c for c in shared if VISIT.fullmatch(c)]
    require(common and len(visits) == 1, "panel")
    visit = visits[0]
    require(plan.get("visit") in (None, visit), "panel")
    # A single observed visit per person is not necessarily a static attribute.
    require(
        all(
            i in many or not any(VISIT.fullmatch(c) for c in names)
            for i, names in enumerate(headers)
        ),
        "panel",
    )
    owners = {}
    for c in columns:
        if c == key:
            continue
        candidates = [i for i, names in enumerate(headers) if c in names]
        require(len(candidates) == 1 or (c == visit and candidates == many), "ambiguous")
        owners[c] = candidates[0]

    if columns and not plan.get("previous"):
        require(set(owners.values()) == set(range(len(tables))), "ambiguous")
    records = []
    pairs = None
    for i, (_, read) in enumerate(tables):
        selected = [c for c in owners if owners[c] == i and c != visit]
        index = {}
        repeated = i in many
        for row in read([key, *([visit] if repeated else []), *selected]):
            pid = identifier(row[0])
            label = (pid, visit_label(visit, row[1])) if repeated else pid
            require(label not in index, "duplicate_visit")
            index[label] = (
                dict(zip(selected, row[2 if repeated else 1 :], strict=True)) if selected else None
            )
        if repeated:
            if pairs is None:
                pairs = {k for k in index if k[0] in common}
            else:
                pairs.intersection_update(index)
        records.append(index)
    timing = None
    if plan.get("window"):
        aligned, timing = past_labs(plan["window"], headers, many, visit, common, records, schedule)
        pairs = set(aligned)
        if columns:
            require(
                plan["unit"] == "visit"
                and owners[plan["field"]] == timing["anchor"]
                and owners[plan["predictors"][0]] == timing["lab"]
                and plan["window"]["exposure"] == plan["predictors"][0],
                "window",
            )
        if visit in owners:
            owners[visit] = timing["anchor"]
    require(pairs, "panel")
    # Accept explicit zero offsets only. Never substitute the first available follow-up.
    baseline = {k for k in pairs if OFFSET.fullmatch(visit) and k[1] == 0}
    info = dict(
        key=key,
        visit=visit,
        many=many,
        rows=sizes,
        people=list(map(len, people)),
        common=len(common),
        matched=len(pairs),
        participants=len({p for p, _ in pairs}),
        baseline=len(baseline),
    )
    if timing:
        info["timing"] = timing
    if not columns:
        return info, None
    repeated = plan["unit"] == "visit"
    require((owners[plan["field"]] in many) == repeated and plan["field"] != visit, "panel")
    if not repeated:
        require(
            baseline
            and visit not in owners
            and any(i in many for i in owners.values())
            and (not plan.get("event") or owners[plan["event"]] not in many),
            "panel",
        )
    fields = [plan["field"], *plan["predictors"], *([plan["event"]] if plan.get("event") else [])]
    info["origins"] = [owners[c] for c in fields]

    if plan["unit"] == "updated":
        # One time-varying numeric exposure. Adjustments must be fixed at entry.
        clock = re.sub(r"^visit[ ._-]?", "", visit.lower()).rstrip("s")
        exposure = plan["predictors"][0]
        require(
            len(many) == 1
            and owners[exposure] in many
            and all(owners[name] not in many for name in plan["predictors"][1:])
            and exposure not in plan["categorical"]
            and re.search(r"[ ._-]" + clock + r"s?$", plan["field"], re.I)
            and not plan.get("previous"),
            "updated",
        )
        updates = defaultdict(list)
        for pid, time in sorted(pairs):
            if time > 0 and (pid, 0) in baseline:
                updates[pid].append((float(time), records[many[0]][pid, time][exposure]))
        schedule["updates"] = [updates[pid] for pid, _ in sorted(baseline)]

    track = schedule is not None and repeated and OFFSET.fullmatch(visit)
    if track:
        anchor = records[owners[plan["field"]]]
        incomplete = {pid for pid, t in anchor if (pid, t) not in pairs}
        schedule.update(
            times=array("d"),
            prior=array("B"),
            incomplete=array("B"),
            varying=owners[plan["predictors"][0]] in many and plan["predictors"][0] != visit,
        )

    def aligned_rows(matches, primary=True):
        # Revisions can contain prior-only columns in the primary matrix.
        fields = columns if primary else [plan["field"], *plan["predictors"], key]
        keys = matches if matches is not None else (pairs if repeated else baseline)
        for pair in sorted(keys):
            pid, time = pair
            values = {key: pid, visit: format(time, "f") if isinstance(time, Decimal) else time}
            if not primary:
                schedule["wide_times"].append(float(time))
            elif track:
                if timing:
                    schedule["short"].append(time - matches[pair][1] <= timing["days"] // 2)
                schedule["times"].append(float(time))
                schedule["prior"].append(bool(timing and aligned[pair] != pair))
                schedule["incomplete"].append(pid in incomplete)
            for i, index in enumerate(records):
                label = pair if i in many else pid
                if timing and i == timing["lab"]:
                    label = matches[pair]
                if record := index[label]:
                    values.update(record)
            yield tuple(values[c] for c in fields)

    if timing and track:
        extra = schedule.pop("extra")
        if extra:
            schedule["wide_count"] = len(aligned) + len(extra)
            schedule["wide_times"] = array("d")
            schedule["wide_rows"] = aligned_rows(aligned | extra, False)
    return info, aligned_rows(aligned if timing else None)


def discover(plan, files):
    specs = input_specs(plan)
    budget = dict(columns=128, cells=4000000, ids=400000)
    tables, keys = [], []
    for index, (spec, file) in enumerate(zip(specs, files, strict=True)):
        if spec["format"] == "xlsx":
            with worksheets(file) as visible:
                require(len(visible) <= 8, "limit")
                for ws in visible:
                    sheet = check_name(ws.title)
                    try:
                        data, ids = profile(
                            *sheet_table(ws), budget, len(files) > 1, plan.get("key")
                        )
                    except Unsupported as exc:
                        if str(exc) not in ("label", "formula"):
                            raise
                        data, ids = dict(rows=0, columns=[], skipped=str(exc)), {}
                    tables.append(dict(source=index, sheet=sheet, **data))
                    keys.append(ids)
        else:
            with table(file, spec, []) as pair:
                data, ids = profile(*pair, budget, len(files) > 1, plan.get("key"))
                tables.append(dict(source=index, sheet=None, **data))
                keys.append(ids)
    links = []
    for i, left in enumerate(tables if len(files) == 2 else []):
        if left["source"]:
            break
        for j, right in enumerate(tables):
            if right["source"] != 1:
                continue
            for key in keys[i]:
                if keys[i][key] and keys[j].get(key):
                    matched = len(keys[i][key].intersection(keys[j][key]))
                    if matched:
                        require(len(links) < 128, "limit")
                        links.append(dict(left=i, right=j, key=key, matched=matched))
    keys.clear()
    discovery = dict(tables=tables, links=links)
    if (
        len(files) > 1
        and len(tables) == len(files)
        and not any(t.get("skipped") for t in tables)
        and any(
            c["kind"] == "blocked_id" and PERSON.fullmatch(c["name"])
            for t in tables
            for c in t["columns"]
        )
    ):
        try:
            with ExitStack() as stack:
                for file in files:
                    file.seek(0)
                readers = [
                    stack.enter_context(table(file, spec, []))
                    for file, spec in zip(files, specs, strict=True)
                ]
                discovery["panel"], _ = align_panel(readers, plan, [])
                discovery["links"] = []
        except Unsupported as exc:
            if str(exc) not in ("panel", "key"):
                raise
            discovery["links"] = []
    require(not plan.get("window") or discovery.get("panel", {}).get("timing"), "window")
    return dict(plan=plan, fields=[], stats=None, discovery=discovery)


def analyze(plan, files):
    if plan.get("discover"):
        return discover(plan, files)
    field = plan["field"]
    method = plan.get("method")
    columns = [field, *plan.get("predictors", [])] if field else []
    if plan.get("previous"):
        columns.extend(c for c in plan["previous"]["predictors"] if c not in columns)
    if plan.get("event") or plan.get("participant"):
        columns.append(plan.get("event") or plan["participant"])
    specs = input_specs(plan)
    if plan.get("site"):
        columns.append(plan["site"])
    with ExitStack() as stack:
        tables = [
            stack.enter_context(table(file, spec, columns))
            for file, spec in zip(files, specs, strict=True)
        ]
        names, read = tables[0]
        if not field:
            if names is None:
                fields = [describe(sheet, [], "sheet") for sheet in read]
            else:
                require(len(names) <= 64, "limit")
                n = sum(1 for _ in read([]))
                fields = [describe(name, [n], "column") for name in names]
            return dict(plan=plan, fields=fields, stats=None)
        require(all(names is not None for names, _ in tables), "sheet")
        if len(tables) == 1:
            require(all(c in names for c in columns), "field")
        if method == "pipeline":
            if __package__:
                from .storage_pipeline import investigate as pipeline
            else:
                from storage_pipeline import investigate as pipeline
            require(len(tables) == 1 and len(columns) == 2)

            def projection():
                yield from read(columns)
                # Release the input memfd before the R subprocess needs its workspace.
                stack.close()
                files[0].close()

            result = pipeline(projection(), plan)
            fields = [describe(c, [result["used"] + result["missing"]], "numeric") for c in columns]
            return dict(plan=plan, fields=fields, stats=None, pipeline=result)
        if not method:

            def blocks():
                it = read([field])
                while rows := list(islice(it, BLOCK)):
                    yield np.array([number(row[0]) for row in rows])

            stats = summary(blocks)
            fields = [describe(field, [stats["observed"] + stats["missing"]], "numeric")]
            return dict(plan=plan, fields=fields, stats=stats)
        counts = dict(left_only=0, right_only=0, missing=0)
        audit = {}
        if method == "investigation" and len(tables) == 2 and not plan.get("unit"):
            # Only summarize model measures, excluding old predictors, grouping fields and IDs.
            for name in [
                field,
                *plan["predictors"],
                *([plan["event"]] if plan.get("event") else []),
            ]:
                numeric = name not in plan["categorical"]
                audit[name] = (Coverage(numeric), Coverage(numeric))
        panel = None
        schedule = {}
        if plan.get("unit"):
            panel, rows = align_panel(tables, plan, columns, schedule)
        else:
            require(len(tables) <= 2, "panel")
            rows = (
                joined(
                    tables,
                    columns,
                    plan["key"],
                    counts,
                    refit=bool(plan.get("previous")),
                    audit=audit,
                )
                if len(tables) == 2
                else read(columns)
            )
        if method == "investigation":
            if __package__:
                from .investigate import investigate
            else:
                from investigate import investigate
            model = investigate(plan, columns, rows, counts, schedule)
            if panel:
                model["panel"] = panel
            if audit:
                model["linkage"] = [
                    dict(
                        field=name,
                        source=0 if name in names else 1,
                        matched=matched.summary(),
                        unmatched=unmatched.summary(),
                    )
                    for name, (unmatched, matched) in audit.items()
                ]
            # Report the revised model's input fields. Prior-only columns are for refits.
            columns = [
                c
                for c in columns
                if c
                in (
                    field,
                    *plan["predictors"],
                    plan.get("event"),
                    plan.get("participant"),
                    plan.get("site"),
                )
            ]
        else:
            model = fit(method, columns, rows, counts)
        fields = [describe(c, [model["used"] + model["missing"]], "column") for c in columns]
        return dict(plan=plan, fields=fields, stats=None, fit=model)
