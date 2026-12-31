"""Read tables that are too large for the web server, in a container on a worker.

Solvio sends this file to a worker as an ordinary program. It describes a file before the first question
about it, as code_contract.profile does for small ones. After a generated program ends, it counts the
rows of each group that the program reported. It needs the packages of the analysis image.

The web server imports the rules at the top, so that both sides read a table the same way.
"""

import contextlib
import csv
import gzip
import io
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

MISSING = ("", "na", "nan", "null", "n/a")
NUMERAL = r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?"
DATED = r"\d{4}-\d{2}-\d{2}(\D|$)|\d{1,2}/\d{1,2}/\d{2,4}$"
MAX_COLUMNS = 60_000
# A table with more columns than this is described by its pattern.
LISTED = 400
# Entries kept while counting the different ones, for all columns together.
MAX_SEEN = 1_000_000
MARKED = re.compile(r"(?i)\.(csv|tsv)(\.gz)?$")
# A Parquet file up to this size goes back as CSV, so that every check can read it.
MAX_PLAIN = 50_000_000
MAX_PACKED = 10_000_000
BLOCK = 32 << 20
QUOTING = "This table could not be read. Check its quoting."
NO_ROWS = "This file has column names but no rows."
INDEX = re.compile(r"__index_level_\d+__")
CELLS = ".h5ad"
# Values of a label, such as cell types, that are listed with their number of cells and people.
MAX_LABELS = 40
IDENTIFIER = r"[ _.-]?(id|no|nr|number|name|code|label|identifier)?"
# Columns that say which donor, a person or an animal, a cell came from. A sample is the next best thing.
PATIENTS = (
    r"(donor|patient|subject|participant|individual|person|animal|mouse|rat)" + IDENTIFIER,
    r"(bio)?(sample|specimen|biopsy)" + IDENTIFIER + r"|orig[ _.]?ident|replicate" + IDENTIFIER,
)
# Columns of the genes that hold their symbols, the most usual first.
SYMBOLS = (
    "feature_name", "gene_symbols", "gene_symbol", "gene_name", "gene_names", "symbol", "symbols",
    "gene_short_name", "hgnc_symbol", "features",
)  # fmt: skip
NOT_CELLS = (
    "This isn’t a single-cell file that Solvio can read. Save it with a recent version of AnnData."
)
CUT_SHORT = "The end of this file is missing. Copy or download it again, then upload it."


class Unreadable(ValueError):
    pass


def tidy(label):
    return " ".join(label.split())[:120]


def separator(name, first):
    """The mark between columns, from the first line that isn't empty."""
    mark = "\t" if re.search(r"(?i)\.tsv(\.gz)?$", name) else ","
    if mark == "," and "," not in first:
        mark = next((m for m in ";\t" if m in first), ",")
    return mark


def analysed(result, group, header):
    """Columns whose blanks a group may leave out, one choice for each set that is used together.

    Two outcomes in one program can have different blanks, so a single number of excluded rows
    doesn't fit both. Only columns that the result names count, and the number must fit exactly. With
    any column of a wide table, some number would fit by chance.
    """
    if group.without_blanks_in:
        return [set(group.without_blanks_in)]

    def named(text):
        return {c for c in free if re.search(rf"(?<!\w){re.escape(c)}(?!\w)", text, re.I)}

    free = [c for c in header if c and c not in group.where]
    if own := named(group.label):
        return [own, *({c} for c in own)]
    found = [
        {c for c in e.shuffle if c in free} | named(f"{e.name} {e.how}") for e in result.estimates
    ]
    each = [{c} for c in sorted(set().union(*found))]
    return [s for i, s in enumerate(found + each) if s and s not in (found + each)[:i]]


def summed_up(count, columns, every=False):
    """The description of a table from the facts about its columns."""
    if every or len(columns) <= LISTED:
        return dict(rows=count, columns=columns)
    listed = [i for i, c in enumerate(columns) if i < 30 or c["type"] != "number"][:100]
    rest = [c for i, c in enumerate(columns) if i not in set(listed)]
    return dict(
        rows=count,
        columns=[columns[i] for i in listed],
        wide=dict(
            columns=len(columns),
            unlisted=len(rest),
            numeric=sum(c["type"] == "number" for c in rest),
            blank=sum(c["blank"] for c in rest),
            first=[c["name"] for c in rest[:6]],
            last=[c["name"] for c in rest[-3:]],
        ),
    )


def fact(label, count, blank, numeric, dated, seen, nones, most):
    """What is told about one column. nones counts each spelling of “none” in it."""
    note, none = {}, sum(nones.values())
    filled = count - blank - none
    if none and numeric < filled:
        filled += none
        word = next(iter(nones))
        seen = seen | set(nones)
        note["note"] = f"{word} is an entry here and not a blank." + (
            " pandas.read_csv needs keep_default_na=False to keep it." * (word == "None")
        )
    else:
        blank += none
    kind = "empty" if not filled else "text"
    if filled and numeric == filled:
        kind = "number"
    elif filled and dated == filled:
        kind = "date"
    elif numeric and numeric > filled / 2:
        kind = f"mixed, {filled - numeric} of {filled} entries are not plain numbers"
    distinct = len(seen)
    return dict(
        name=label,
        type=kind,
        blank=blank,
        distinct=distinct if distinct <= most else f"over {most:,}",
        **note,
    )


# From here on, everything runs on a worker.


class Column:
    """The running facts about one column of text."""

    def __init__(self, most):
        self.most, self.seen, self.nones = most, set(), Counter()
        self.blank = self.numeric = self.dated = 0

    def add(self, cells):
        import pyarrow as pa
        import pyarrow.compute as pc

        self.blank += cells.null_count
        cells = pc.utf8_trim_whitespace(cells.drop_null())
        numeric = pc.match_substring_regex(cells, f"^(?:{NUMERAL})$")
        self.numeric += pc.sum(numeric).as_py() or 0
        words = cells.filter(pc.invert(numeric))
        if len(words):
            low = pc.utf8_lower(words)
            blank, none = pc.is_in(low, value_set=pa.array(MISSING)), pc.equal(low, "none")
            self.blank += pc.sum(blank).as_py()
            self.nones.update(words.filter(none).to_pylist())
            words = words.filter(pc.invert(pc.or_(blank, none)))
            self.dated += pc.sum(pc.match_substring_regex(words, f"^(?:{DATED})")).as_py() or 0
            if len(self.seen) <= self.most:
                cells = pa.concat_arrays([cells.filter(numeric), words])
        self.keep(cells)

    def keep(self, cells):
        if len(self.seen) <= self.most:
            self.seen.update(cells.unique()[: self.most + 1].to_pylist())

    def fact(self, label, count):
        facts = self.blank, self.numeric, self.dated, self.seen, self.nones
        return fact(label, count, *facts, self.most)


class Typed(Column):
    """A column of a Parquet file that isn't text."""

    def __init__(self, most, kind):
        super().__init__(most)
        self.kind = kind

    def add(self, cells):
        import pyarrow as pa
        import pyarrow.compute as pc

        self.blank += cells.null_count
        cells = cells.drop_null()
        if pa.types.is_floating(cells.type):
            empty = pc.is_nan(cells)
            self.blank += pc.sum(empty).as_py() or 0
            cells = cells.filter(pc.invert(empty))
        if self.kind != "list of values":
            self.keep(cells)

    def fact(self, label, count):
        found = super().fact(label, count)
        found["type"] = "empty" if self.blank == count else self.kind
        if self.kind == "list of values":
            found["distinct"] = "not counted"
        return found


def packed(path):
    with open(path, "rb") as f:
        return f.read(2) == b"\x1f\x8b"


def opened(path, name):
    """The labels, the mark between columns, the lines above the labels and the encoding."""
    csv.field_size_limit(1 << 30)
    for encoding in ("utf-8-sig", "latin-1"):
        source = gzip.open(path) if packed(path) else open(path, "rb")
        with source, io.TextIOWrapper(source, encoding=encoding, newline="") as text:
            try:
                first = next((line for line in text if line.strip("\r\n")), "")
                mark = separator(name, first)
                text.seek(0)
                skipped = 0
                for row in csv.reader(text, delimiter=mark):
                    if any(c.strip() for c in row):
                        break
                    skipped += 1
                else:
                    raise Unreadable("This file is empty.")
            except UnicodeDecodeError:
                continue
        if len(row) > MAX_COLUMNS:
            raise Unreadable(f"Use a table with up to {MAX_COLUMNS:,} columns.")
        if any("\0" in label for label in row):
            raise Unreadable("This file is not plain text.")
        return [tidy(label) for label in row], mark, skipped, encoding
    raise Unreadable(QUOTING)


class Text:
    """A CSV or TSV file, compressed or not, in blocks of rows. Each row is as wide as the labels."""

    def __init__(self, path, name):
        self.path = path
        self.header, self.mark, self.skipped, self.encoding = opened(path, name)

    def column(self, i, most):
        return Column(most)

    def blocks(self, wanted=None):
        """Read quickly, and more slowly if the file needs it. Say which row stops both."""
        import pyarrow as pa

        # None says that a reader gave up, so that the caller starts again with the next one.
        for way in (self.fast, self.quoted, self.padded):
            for encoding in dict.fromkeys((self.encoding, "latin-1")):
                self.encoding = encoding
                try:
                    yield from way(wanted)
                    return
                except (pa.ArrowInvalid, UnicodeDecodeError) as exc:
                    if way == self.padded and encoding == "latin-1":
                        raise Unreadable(QUOTING) from exc
                    yield None
                    if "UTF" not in str(exc) and not isinstance(exc, UnicodeDecodeError):
                        break

    def fast(self, wanted, newlines=False):
        import pyarrow as pa
        import pyarrow.csv as pv

        names = [str(i) for i in range(len(self.header))]
        source = pa.OSFile(str(self.path))
        if packed(self.path):
            source = pa.CompressedInputStream(source, "gzip")
        with source:
            reader = pv.open_csv(
                source,
                read_options=pv.ReadOptions(
                    column_names=names,
                    skip_rows=self.skipped,
                    skip_rows_after_names=1,
                    block_size=BLOCK,
                    encoding="latin-1" if self.encoding == "latin-1" else "utf8",
                ),
                parse_options=pv.ParseOptions(delimiter=self.mark, newlines_in_values=newlines),
                convert_options=pv.ConvertOptions(
                    column_types=dict.fromkeys(names, pa.string()),
                    include_columns=[str(i) for i in wanted] if wanted is not None else None,
                    strings_can_be_null=False,
                ),
            )
            for block in reader:
                yield block.columns

    def quoted(self, wanted):
        """The same for a file with line breaks inside its cells."""
        yield from self.fast(wanted, newlines=True)

    def padded(self, wanted):
        """Python's own reader. It is slow, but takes rows that are shorter or longer."""
        import pyarrow as pa

        width = len(self.header)
        source = gzip.open(self.path) if packed(self.path) else open(self.path, "rb")
        with source, io.TextIOWrapper(source, encoding=self.encoding, newline="") as text:
            rows = csv.reader(text, delimiter=self.mark)
            try:
                for _ in range(self.skipped + 1):
                    next(rows)
                held = []
                for row in rows:
                    if not row or (len(row) == 1 and not row[0].strip()):
                        continue
                    held.append((row + [""] * (width - len(row)))[:width])
                    if len(held) * width >= 500_000:
                        yield self.block(held, wanted)
                        held = []
                if held:
                    yield self.block(held, wanted)
            except csv.Error as exc:
                raise pa.ArrowInvalid(str(exc)) from exc

    def block(self, rows, wanted):
        import pyarrow as pa

        columns = list(zip(*rows, strict=True))
        chosen = range(len(columns)) if wanted is None else wanted
        return [pa.array(columns[i], pa.string()) for i in chosen]


class Parquet:
    def __init__(self, path, name):
        import pyarrow.parquet as pq

        self.file = pq.ParquetFile(path)
        self.fields = [f for f in self.file.schema_arrow if not INDEX.fullmatch(f.name)]
        self.header = [tidy(f.name) for f in self.fields]
        if not self.fields:
            raise Unreadable("This file is empty.")
        if len(self.fields) > MAX_COLUMNS:
            raise Unreadable(f"Use a table with up to {MAX_COLUMNS:,} columns.")

    def kind(self, i):
        import pyarrow.types as pt

        kind = self.fields[i].type
        kind = kind.value_type if pt.is_dictionary(kind) else kind
        if pt.is_integer(kind) or pt.is_floating(kind) or pt.is_decimal(kind):
            return "number"
        if pt.is_date(kind) or pt.is_timestamp(kind):
            return "date"
        if pt.is_string(kind) or pt.is_large_string(kind):
            return ""
        if pt.is_boolean(kind) or pt.is_time(kind) or pt.is_duration(kind):
            return "text"
        return "list of values"

    def column(self, i, most):
        kind = self.kind(i)
        return Typed(most, kind) if kind else Column(most)

    def blocks(self, wanted=None, text=False):
        import pyarrow as pa
        import pyarrow.types as pt

        places = range(len(self.fields)) if wanted is None else wanted
        names = [self.fields[i].name for i in places]
        rows = max(1000, min(200_000, 20_000_000 // max(1, len(names))))
        for block in self.file.iter_batches(batch_size=rows, columns=names):
            found = {f.name: c for f, c in zip(block.schema, block.columns, strict=True)}
            columns = []
            for i, name in zip(places, names, strict=True):
                cells = found[name]
                if pt.is_dictionary(cells.type):
                    cells = cells.dictionary_decode()
                if (text or not self.kind(i)) and self.kind(i) != "list of values":
                    cells = cells.cast(pa.string())
                columns.append(cells)
            yield columns


def said(value):
    """A label as a program would write it. pandas turns the cluster 1 into 1.0 beside a blank."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def matrix_kind(node):
    """What the numbers of a matrix look like, from a sample of its entries that aren't zero."""
    import numpy as np

    values = node["data"] if hasattr(node, "keys") else node
    count = values.shape[0]
    step = 25_000 if values.ndim == 1 else max(1, 25_000 // max(1, values.shape[1]))
    starts = sorted({int(i * max(0, count - step) / 7) for i in range(8)})
    found = (
        np.concatenate([np.ravel(values[s : s + step]) for s in starts]) if count else np.zeros(0)
    )
    found = found[found != 0]
    if not len(found):
        return "empty"
    if not np.isfinite(found).all():
        return "holds blanks"
    if (found < 0).any():
        return "scaled"
    if (found == np.round(found)).all():
        return "raw counts" if found.max() > 1 else "zeros and ones"
    return "log-normalized" if found.max() <= 25 else "not whole numbers"


class Cells:
    """The table of cells of an AnnData file. Its genes stay in the file, however many there are."""

    def __init__(self, path, name):
        import h5py

        try:
            self.file = h5py.File(path)
        except OSError as exc:
            raise Unreadable(CUT_SHORT if "truncated" in str(exc) else NOT_CELLS) from exc
        if not {"obs", "var"} <= set(self.file):
            raise Unreadable(NOT_CELLS)
        self.path = path
        self.table = self.frame("obs")
        self.header = [tidy(str(c)) for c in self.table]

    def frame(self, part):
        import anndata
        import pandas as pd

        try:
            found = anndata.io.read_elem(self.file[part])
            if isinstance(found, pd.DataFrame):
                return found
        except Exception as exc:
            print(f"{part}: {type(exc).__name__}: {str(exc)[:300]}")
        # Older versions of AnnData stored their tables another way.
        try:
            found = anndata.read_h5ad(self.path, backed="r")
        except Exception as exc:
            raise Unreadable(NOT_CELLS) from exc
        return found.raw.var if part == "raw/var" else getattr(found, part)

    def numeric(self, i):
        import pandas as pd

        kind = self.table.dtypes.iloc[i]
        return pd.api.types.is_numeric_dtype(kind) and not pd.api.types.is_bool_dtype(kind)

    def column(self, i, most):
        return Typed(most, "number") if self.numeric(i) else Column(most)

    def cells(self, i, text=False):
        """One column for pyarrow, as text unless it holds numbers."""
        import pandas as pd
        import pyarrow as pa

        values = self.table.iloc[:, i]
        if self.numeric(i) and not text:
            return pa.array(values, from_pandas=True)
        if not isinstance(values.dtype, pd.CategoricalDtype):
            values = values.astype("category")
        names = pa.array([said(c) for c in values.cat.categories], pa.string())
        codes = pa.array(values.cat.codes.to_numpy("int64"), mask=(values.cat.codes < 0).to_numpy())
        return pa.DictionaryArray.from_arrays(codes, names).cast(pa.string())

    def blocks(self, wanted=None, text=False):
        if len(self.table):
            yield [
                self.cells(i, text) for i in (range(len(self.header)) if wanted is None else wanted)
            ]

    def matrices(self):
        found = ["X", "raw/X"] + ["layers/" + k for k in self.file.get("layers", ())]
        return {path: self.file[path] for path in found[:20] if path in self.file}

    def patient(self, distinct):
        """The column that names the person of each cell, or the sample if there is none."""
        for rule in PATIENTS:
            for name in self.table:
                plain = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(name)).lower()
                if re.fullmatch(rule, plain) and 1 < distinct[name] <= len(self.table) / 2:
                    return name
        return None

    def facts(self):
        """What a table does not have: genes, matrices, maps, and which labels describe people."""
        import pandas as pd

        obs, var = self.table, self.frame("var")
        distinct = {c: obs[c].nunique() for c in obs}
        patient = self.patient(distinct)
        people = distinct.get(patient, 0)
        fixed = []
        if patient is not None:
            rows = obs.groupby(patient, observed=True)
            fixed = [
                c for c in obs if c != patient and distinct[c] > 1 and rows[c].nunique().max() < 2
            ]
        labels = {}
        for i, c in enumerate(obs):
            # A label that few people share, such as an exact age, can tell who they are.
            named = c == patient or c in fixed and distinct[c] > people / 2 and people > 4
            plain = (
                not self.numeric(i) or distinct[c] <= 12 and pd.api.types.is_integer_dtype(obs[c])
            )
            if named or not plain or not 1 < distinct[c] <= MAX_LABELS or "ontology_term" in str(c):
                continue
            rows = obs.groupby(c, observed=True)
            sizes = rows.size().sort_values(ascending=False, kind="stable")
            who = rows[patient].nunique() if patient is not None else {}
            labels[tidy(str(c))] = [
                [tidy(said(k)), int(n), int(who[k]) if len(who) else 0]
                for k, n in sizes.items()
                if n and said(k).strip().lower() not in MISSING
            ]
        matrices, loads = [], 0
        for path, node in self.matrices().items():
            sparse = hasattr(node, "keys")
            shape = (
                node.attrs.get("shape", node.attrs.get("h5sparse_shape")) if sparse else node.shape
            )
            parts = [node[k] for k in ("data", "indices")] if sparse else [node]
            loads += sum(p.size * p.dtype.itemsize for p in parts)
            matrices.append(
                dict(
                    path=path,
                    kind=matrix_kind(node),
                    genes=int(shape[1]),
                    filled=int(parts[0].size),
                )
            )
        whole = [m["path"] for m in matrices if m["kind"] == "raw counts"]
        named = [p for p in whole if re.search(r"(?i)count|raw|umi", p)]
        own = self.frame("raw/var") if "raw/var" in self.file else var
        lower = {str(c).lower(): str(c) for c in own}
        kept = {k: self.file[k] for k in ("obsm", "uns") if k in self.file}
        return dict(
            genes=len(var),
            gene_ids=[tidy(str(g)) for g in own.index[:3]],
            symbols=next((lower[s] for s in SYMBOLS if s in lower), ""),
            matrices=matrices,
            counts=(named or whole or [""])[0],
            loads=loads,
            maps=[
                tidy(str(k))
                for k, v in kept.get("obsm", {}).items()
                if len(getattr(v, "shape", ())) == 2
            ][:12],
            results=[
                tidy(str(k))
                for k, v in kept.get("uns", {}).items()
                if hasattr(v, "keys") and len(v)
            ][:12],
            patient=tidy(str(patient)) if patient is not None else "",
            patients=int(people),
            of_patient=[tidy(str(c)) for c in fixed][:60],
            labels=labels,
        )


def table(path, name):
    kinds = {".parquet": Parquet, CELLS: Cells}
    return kinds.get(Path(name.lower()).suffix, Text)(path, name)


def threads():
    return ThreadPoolExecutor(max(1, int(os.environ.get("OMP_NUM_THREADS", "2"))))


def describe(path, name):
    """The same facts as code_contract.profile, for a file of any size."""
    source = table(path, name)
    width = len(source.header)
    most = max(50, MAX_SEEN // width)

    def fresh():
        return 0, [source.column(i, most) for i in range(width)]

    count, columns = fresh()
    with threads() as pool:
        for block in source.blocks():
            if block is None:
                # Another way of reading starts again from the first row.
                count, columns = fresh()
                continue
            count += len(block[0])
            list(pool.map(lambda c, cells: c.add(cells), columns, block))
    if not count:
        raise Unreadable(NO_ROWS)
    facts = [c.fact(label, count) for c, label in zip(columns, source.header, strict=True)]
    more = dict(cells=source.facts()) if isinstance(source, Cells) else {}
    return dict(summed_up(count, facts), **more)


def to_text(path, target):
    """Write a small Parquet file as compressed CSV. False if it is too large or holds lists."""
    import pyarrow as pa
    import pyarrow.csv as pv

    source = Parquet(path, "")
    if any(source.kind(i) == "list of values" for i in range(len(source.fields))):
        return False
    schema = pa.schema([(label, pa.string()) for label in source.header])
    size = 0

    class Out(io.RawIOBase):
        def writable(self):
            return True

        def write(self, data):
            nonlocal size
            size += len(data)
            if size > MAX_PLAIN:
                raise OverflowError
            return file.write(data)

    try:
        with gzip.GzipFile(target, "wb", compresslevel=6, mtime=0) as file:
            with pv.CSVWriter(pa.PythonFile(Out(), "w"), schema) as writer:
                for block in source.blocks(text=True):
                    writer.write_batch(pa.record_batch(block, schema=schema))
    except (OverflowError, pa.ArrowInvalid, pa.ArrowNotImplementedError):
        Path(target).unlink()
        return False
    if Path(target).stat().st_size > MAX_PACKED:
        Path(target).unlink()
        return False
    return True


def equal(cells, value):
    """Rows that hold this value, and those that spell it the same way. See code_contract.same."""
    import pyarrow as pa
    import pyarrow.compute as pc

    value = value.strip()
    alike = pc.equal(pc.utf8_lower(cells), value.lower())
    with contextlib.suppress(ValueError):
        wanted = float(value)
        numeric = pc.match_substring_regex(cells, f"^(?:{NUMERAL})$")
        numbers = pc.if_else(numeric, cells, pa.scalar(None, pa.string())).cast(pa.float64())
        alike = pc.or_(alike, pc.fill_null(pc.equal(numbers, wanted), False))
    return alike, pc.equal(cells, value)


class Entry:
    """One group or estimate of result.json, as far as the counts need it."""

    def __init__(self, entry):
        def text(key, limit):
            return " ".join(str(entry.get(key) or "").split())[:limit]

        def several(key):
            value = entry.get(key) or []
            return [tidy(str(v)) for v in ([value] if isinstance(value, str) else value)]

        self.label, self.name, self.how = text("label", 120), text("name", 200), text("how", 500)
        self.file = text("file", 120).rsplit("/", 1)[-1]
        self.shuffle, self.without_blanks_in = several("shuffle"), several("without_blanks_in")
        where = entry.get("where") or {}
        self.where = {tidy(str(k)): " ".join(str(v).split())[:200] for k, v in where.items()}
        self.n = entry.get("n")
        self.each, self.least = text("each", 120), entry.get("least") or 1


def count(path, name, groups, result):
    """Count the rows behind each group of one file."""
    import pyarrow.compute as pc

    source = table(path, name)
    at = {label: i for i, label in reversed(list(enumerate(source.header)))}
    groups = [g for g in groups if g.where or g.each]
    known = [g for g in groups if {*g.where, *filter(None, [g.each])} <= set(at)]
    other = [
        dict(where=g.where, each=g.each, least=g.least, alike=None)
        for g in groups
        if g not in known
    ]
    choices = [
        [] if g.each else [s for s in analysed(result, g, source.header) if s <= set(at)][:60]
        for g in known
    ]
    asked = {c for sets in choices for s in sets for c in s}
    units = {g.each for g in known if g.each}
    wanted = sorted({at[c] for c in asked.union(units, *(g.where for g in known))})
    if not wanted:
        return other

    def read():
        """Each block as cells by label, without the spaces around them."""
        text = {} if isinstance(source, Text) else dict(text=True)
        for block in source.blocks(wanted, **text):
            yield block and {
                source.header[i]: pc.utf8_trim_whitespace(pc.fill_null(cells, ""))
                for i, cells in zip(wanted, block, strict=True)
            }

    def rows_of(group, cells):
        alike = exact = None
        for column, value in group.where.items():
            a, e = equal(cells[column], value)
            alike = a if alike is None else pc.and_(alike, a)
            exact = e if exact is None else pc.and_(exact, e)
        return alike, exact

    def add_units(group, sizes, cells):
        """Count the rows of each unit, such as the cells of each patient."""
        names = cells[group.each]
        parts = rows_of(group, cells) if group.where else (None, None)
        for size, rows in zip(sizes, parts, strict=True):
            for item in pc.value_counts(names if rows is None else names.filter(rows)):
                name = item["values"].as_py()
                if name.lower() not in (*MISSING, "none"):
                    size[name] += item["counts"].as_py()

    def fresh():
        return [[Counter(), Counter()] if g.each else [0, 0] for g in known], set()

    found, words = fresh()
    for cells in read():
        if cells is None:
            found, words = fresh()
            continue
        for g, n in zip(known, found, strict=True):
            if g.each:
                add_units(g, n, cells)
                continue
            for i, rows in enumerate(rows_of(g, cells)):
                n[i] += pc.sum(rows).as_py() or 0
        for column in asked - words:
            others = cells[column].filter(
                pc.invert(pc.match_substring_regex(cells[column], f"^(?:{NUMERAL})$"))
            )
            low = pc.utf8_lower(others)
            if pc.any(pc.invert(pc.is_in(low, value_set=blanks("none")))).as_py():
                words.add(column)
    for g, n in zip(known, found, strict=True):
        if g.each:
            n[:] = [sum(size >= g.least for size in units.values()) for units in n]
    # Most sizes fit at once. Look at the blanks only for the others.
    odd = [i for i, (g, n) in enumerate(zip(known, found, strict=True)) if g.n not in n]
    filled = {i: [0] * len(choices[i]) for i in odd}
    for cells in read() if any(filled.values()) else ():
        if cells is None:
            filled = {i: [0] * len(choices[i]) for i in odd}
            continue
        full = {
            c: pc.invert(
                pc.is_in(
                    pc.utf8_lower(cells[c]), value_set=blanks() if c in words else blanks("none")
                )
            )
            for c in asked
        }
        for i in odd:
            inside, _ = rows_of(known[i], cells)
            for j, chosen in enumerate(choices[i]):
                rows = inside
                for c in chosen:
                    rows = pc.and_(rows, full[c])
                filled[i][j] += pc.sum(rows).as_py() or 0
    return other + [
        dict(
            where=g.where,
            each=g.each,
            least=g.least,
            unknown=[c for c in g.without_blanks_in if c not in at],
            alike=n[0],
            exact=n[1],
            filled=[[sorted(s), k] for s, k in zip(choices[i], filled[i], strict=True)]
            if i in filled
            else [],
        )
        for i, (g, n) in enumerate(zip(known, found, strict=True))
    ]


def blanks(*more):
    import pyarrow as pa

    return pa.array([*MISSING, *more])


def count_groups(files):
    """Read what a generated program reported, and save the counts for each of its large files."""
    result = json.loads(Path("out/result.json").read_bytes())
    asked = [Entry(g) for g in result.get("groups") or [] if isinstance(g, dict)][:60]
    named = SimpleNamespace(
        estimates=[Entry(e) for e in result.get("estimates") or [] if isinstance(e, dict)][:80]
    )
    found = {}
    for name, path in files.items():
        groups = [g for g in asked if g.file == name or (not g.file and len(files) == 1)]
        found[name] = count(path, name, groups, named) if groups else []
    Path("out/solvio_counts.json").write_text(json.dumps(found))


def describe_all(files):
    """Describe each file. One that is damaged doesn't stop the others."""
    found = {}
    for key, (name, path) in files.items():
        try:
            found[key] = describe(path, name)
            if name.lower().endswith(".parquet"):
                found[key]["plain"] = to_text(path, f"out/{key}.csv.gz")
        except Unreadable as exc:
            found[key] = dict(unreadable=str(exc))
        except Exception as exc:
            print(f"{type(exc).__name__}: {str(exc)[:500]}")
            found[key] = dict(unreadable="This file could not be read. It may be damaged.")
        # Kept after each file, in case the time runs out.
        Path("out/files.json").write_text(json.dumps(found))
        print(f"{name}: {found[key].get('rows', 'not read')}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["count"]:
        count_groups(json.loads(sys.argv[2]))
    else:
        describe_all(json.loads(Path("in/solvio_describe.json").read_text()))
