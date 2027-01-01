"""What a generated program must return, and the checks that need no model call.

Everything here treats the program, its output and the model's reply as untrusted.
"""

import csv
import io
import json
import re
import struct
import tokenize
from collections import Counter
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, ValidationError

from .large_tables import (
    DATED,
    MAX_COLUMNS,
    MAX_SEEN,
    MISSING,
    NO_ROWS,
    NUMERAL,
    QUOTING,
    Unreadable,
    analysed,
    fact,
    separator,
    summed_up,
    tidy,
)

KINDS = (".csv", ".tsv")
BLANK = (*MISSING, "none")


def decoded(name, data):
    """Return the text of a table and the mark that separates its columns."""
    if not name.lower().endswith(KINDS):
        raise Unreadable("Use a CSV or TSV file.")
    if data.startswith(b"\x1f\x8b"):
        raise Unreadable("This file is compressed. Unpack it and attach the table inside.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    if "\0" in text:
        raise Unreadable("This file is not plain text.")
    return text, separator(name, text.lstrip("\r\n").split("\n", 1)[0])


def table(name, data):
    """Return the column names and an iterator over the rows that hold data."""
    text, mark = decoded(name, data)
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=mark)
    header = next((r for r in rows if any(c.strip() for c in r)), None)
    if not header:
        raise Unreadable("This file is empty.")
    if len(header) > MAX_COLUMNS:
        raise Unreadable(f"Use a table with up to {MAX_COLUMNS:,} columns.")
    return [tidy(label) for label in header], (
        r for r in rows if r and (len(r) > 1 or r[0].strip())
    )


def profile(name, data, *, every=False):
    """Describe a table without keeping any of its values.

    A wide table, such as one with a column for each gene, lists its first columns and those that
    don't hold numbers, and sums up the rest. every lists them all.
    """
    try:
        header, rows = table(name, data)
        blank, numeric, dated = ([0] * len(header) for _ in range(3))
        seen, nones = [set() for _ in header], [Counter() for _ in header]
        most = max(50, MAX_SEEN // len(header))
        count = 0
        for row in rows:
            count += 1
            for i in range(len(header)):
                cell = row[i].strip() if i < len(row) else ""
                if cell.lower() in MISSING:
                    blank[i] += 1
                    continue
                if cell.lower() == "none":
                    nones[i][cell] += 1
                    continue
                if len(seen[i]) <= most:
                    seen[i].add(cell)
                if re.fullmatch(NUMERAL, cell):
                    numeric[i] += 1
                elif re.match(DATED, cell):
                    dated[i] += 1
    except csv.Error as exc:
        raise Unreadable(QUOTING) from exc
    if not count:
        raise Unreadable(NO_ROWS)
    facts = zip(header, blank, numeric, dated, seen, nones, strict=True)
    return summed_up(count, [fact(label, count, *f, most) for label, *f in facts], every)


def shape(text):
    return re.sub(r"[^\W\d_]+", "a", re.sub(r"\d+", "9", text))


def headerless(name, data):
    """Whether the first row looks like data and not like column names.

    One label that can't be an entry of its column is enough to make it a header. Numbers alone are
    a header if they rise, such as the weeks or doses of a table with a column for each.
    """
    header, rows = table(name, data)
    rows = [row for row, _ in zip(rows, range(200), strict=False)]
    numbers, entry = [], False
    for i, label in enumerate(header):
        if re.fullmatch(NUMERAL, label):
            numbers.append(float(label))
        elif label.lower() in MISSING:
            # R leaves the name above row names blank.
            entry = entry or bool(label)
        else:
            cells = [row[i].strip() for row in rows if i < len(row) and row[i].strip()]
            alike = sum(shape(c) == shape(label) for c in cells) > len(cells) / 2
            if label not in cells and not (alike and re.search(r"\d", label)):
                return False
            entry = True
    return entry or not numbers or any(b <= a for a, b in pairwise(numbers))


def columns_of(file):
    """What a model is told about a file: its columns, how it was read and which step made it."""
    said = dict(notes=file["notes"]) if file.get("notes") else {}
    if file.get("mounted"):
        said["megabytes"] = round(file["size"] / 1e6)
    if about := file.get("cells"):
        said["single_cell"] = {k: v for k, v in about.items() if k != "loads"}
    if file.get("look"):
        said["data_problems"] = [f["text"] for f in file["look"]]
    if made := file.get("made"):
        where = "an earlier task in this chat" if made.get("before") else "this research"
        said["made_by"] = f"step {made['step']} of {where}, “{made['title']}”"
        if made["caption"]:
            said["holds"] = made["caption"]
    if not (wide := file.get("wide")):
        return dict(columns=file["columns"], **said)
    names = ", ".join(wide["first"]) + " … " + ", ".join(wide["last"])
    kind = "all numeric" if wide["numeric"] == wide["unlisted"] else f"{wide['numeric']} numeric"
    return dict(
        columns=file["columns"],
        more_columns=f"{wide['unlisted']:,} more, {kind}, {wide['blank']:,} blank entries: {names}",
        **said,
    )


def same(cell, value):
    """Compare a file's text with a value that a program may have parsed."""
    cell, value = cell.strip().casefold(), str(value).strip().casefold()
    if cell == value:
        return True
    try:
        return float(cell) == float(value)
    except ValueError:
        return False


def filled(cells):
    """The entries of a column that aren't blank.

    Among words, “none” names a group, such as a dose or a treatment. Among numbers it is a blank.
    """
    held = {c for c in cells if c.strip().casefold() not in MISSING}
    others = [c for c in held if c.strip().casefold() != "none"]
    return held if any(not numeral(c) for c in others) else {*others}


def numeral(cell):
    return bool(re.fullmatch(NUMERAL, cell.strip()))


def spellings(cells, value):
    """The entries of a column that mean this value. Never guess between two spellings.

    “bb” and “Bb” can be different genotypes, so case only gives way where one entry fits.
    """
    names, value = {c.strip() for c in cells}, str(value).strip()
    exact = {n for n in names if n == value or n.casefold() != value.casefold() and same(n, value)}
    loose = {n for n in names if same(n, value)}
    return exact or (loose if len(loose) == 1 else set())


def count_groups(name, data, groups):
    """Count the rows behind each group. None means a condition matches no column."""
    header, rows = table(name, data)
    wanted, found, exact = [], [0] * len(groups), [0] * len(groups)
    for g in groups:
        known = all(column in header for column in g.where)
        wanted.append(
            [(header.index(column), value) for column, value in g.where.items()] if known else None
        )
    for row in rows:
        for i, conditions in enumerate(wanted):
            if conditions and all(c < len(row) and same(row[c], v) for c, v in conditions):
                found[i] += 1
                exact[i] += all(row[c].strip() == str(v).strip() for c, v in conditions)
    # Entries that differ only in case may be one group or several. Accept either reading.
    return [
        None if w is None else e if e == g.n else n
        for w, g, n, e in zip(wanted, groups, found, exact, strict=True)
    ]


def count_filled(name, data, groups, choices):
    """For each group and each choice of columns, the rows where none of these columns is blank."""
    header, rows = table(name, data)
    wanted = {c for sets in choices for chosen in sets for c in chosen}
    at = {column: header.index(column) for column in wanted.union(*(g.where for g in groups))}
    seen = {column: set() for column in wanted}
    for row in rows:
        for column in wanted:
            if at[column] < len(row):
                seen[column].add(row[at[column]])
    held = {column: filled(cells) for column, cells in seen.items()}
    counts = [[0] * len(sets) for sets in choices]
    for row in table(name, data)[1]:
        full = {c for c in wanted if at[c] < len(row) and row[at[c]] in held[c]}
        for g, sets, sizes in zip(groups, choices, counts, strict=True):
            if all(at[c] < len(row) and same(row[at[c]], v) for c, v in g.where.items()):
                for i, chosen in enumerate(sets):
                    sizes[i] += chosen <= full
    return counts


def count_units(name, data, group):
    """The different values of a column among the rows of a group, such as its patients."""
    header, rows = table(name, data)
    if not {*group.where, group.each} <= set(header):
        return None
    at, found = header.index(group.each), Counter()
    wanted = [(header.index(c), v) for c, v in group.where.items()]
    for row in rows:
        if at < len(row) and all(c < len(row) and same(row[c], v) for c, v in wanted):
            found[row[at].strip()] += 1
    return sum(n >= group.least for unit, n in found.items() if unit.casefold() not in BLANK)


def cut(limit):
    def apply(value):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        return " ".join(value.split())[:limit] if isinstance(value, str) else value

    return BeforeValidator(apply)


def scalar(value):
    """R writes a missing value as {} or "NA", and sometimes one value as a list of one."""
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    return None if value in ([], {}) or value in ("NA", "NaN", "") else value


def several(value):
    """R writes a list of one name as the name."""
    return [value] if isinstance(value, str) else [] if value in ({}, None) else value


Number = Annotated[float, Field(allow_inf_nan=False), BeforeValidator(scalar)]
Optional = Annotated[float | None, Field(allow_inf_nan=False), BeforeValidator(scalar)]
Count = Annotated[int, Field(ge=0, le=10**12), BeforeValidator(scalar)]


class Loose(BaseModel):
    # Extra keys are harmless. Missing or mistyped ones are not.
    model_config = {"extra": "ignore"}


class Excluded(Loose):
    reason: Annotated[str, cut(200)] = Field(min_length=1)
    n: Count


class Rows(Loose):
    file: Annotated[str, cut(120)]
    read: Count
    used: Count
    excluded: list[Excluded] = Field(default_factory=list, max_length=20)


class Statistic(Loose):
    name: Annotated[str, cut(24)]
    value: Number


FEW, VISITS = 6, 60
UNIT = r"(?:hours?|hrs?|h|days?|d|weeks?|wks?|w|months?|mo|m|years?|yrs?|y|visits?|v|time|t)"
MOMENT = re.compile(
    rf"(?<![a-z])(?:baseline|screening|pre|post|{UNIT}[ _.-]?\d+|\d+[ _.-]?{UNIT}|\d+)(?![a-z0-9])"
    r"|\d+"
)


def one_measurement(columns):
    """Whether the names differ only in a number or a point in time, such as pain_1h and pain_24h."""
    names = {" ".join(c.casefold().split()) for c in columns}
    stems = {MOMENT.sub("#", name) for name in names}
    return len(names) > 1 and len(stems) == 1 and "#" in min(stems)


def over_time(columns):
    """Whether these names also mention time. S1 to S12 or T001 to T012 can be samples."""
    names = [" ".join(c.casefold().split()) for c in columns]
    if not one_measurement(names):
        return False
    alone = MOMENT.sub("", names[0]).strip(" _.-") == ""
    kinds = [m[0] for name in names for m in MOMENT.finditer(name) if not m[0].isdigit()]
    return any(not alone or len(re.sub(r"[^a-z]", "", kind)) > 1 for kind in kinds)


def few(columns):
    if len(columns) > (VISITS if one_measurement(columns) else FEW):
        raise ValueError(
            f"names {len(columns):,} columns. If many features were tested together, list the group "
            "column instead."
        )
    return columns


class Estimate(Loose):
    name: Annotated[str, cut(200)] = Field(min_length=1)
    value: Number
    low: Optional = None
    high: Optional = None
    level: Optional = None
    p: Optional = None
    # The value that means no effect. 0 for a difference, 1 for a ratio.
    null: Optional = None
    statistic: Statistic | None = None
    unit: Annotated[str | None, cut(40)] = None
    # The outcome columns that Solvio may shuffle to make this effect disappear.
    shuffle: Annotated[
        list[Annotated[str, cut(120)]], AfterValidator(few), BeforeValidator(several)
    ] = Field(default_factory=list)
    # The same number with the rows kept that the program removed as duplicates.
    with_duplicates: Optional = None
    # What the number means, where its name leaves that open.
    how: Annotated[str, cut(500)] = ""


class Group(Loose):
    label: Annotated[str, cut(120)] = Field(min_length=1)
    file: Annotated[str, cut(120)] = ""
    # Column values that define the group. Empty when it can't be stated this way.
    where: dict[Annotated[str, cut(120)], Annotated[str, cut(200)]] = Field(
        default_factory=dict, max_length=6
    )
    # A column whose different values n counts instead of rows, such as the patients of these cells,
    # and the fewest rows that each of them has.
    each: Annotated[str, cut(120)] = ""
    least: Annotated[int, Field(ge=1, le=10**9), BeforeValidator(lambda v: scalar(v) or 1)] = 1
    # Columns whose blank rows were left out for this group.
    without_blanks_in: Annotated[
        list[Annotated[str, cut(120)]], Field(max_length=200), BeforeValidator(several)
    ] = Field(default_factory=list)
    n: Count


class Requirement(Loose):
    asked: Annotated[str, cut(200)] = Field(min_length=1)
    done: bool
    how: Annotated[str, cut(400)] = ""


class Item(Loose):
    path: Annotated[str, cut(120)]
    caption: Annotated[str, cut(400)] = ""


class Result(Loose):
    status: Literal["answered", "cannot_answer"]
    reason: Annotated[str | None, cut(1000)] = None
    method: Annotated[str, cut(1500)] = ""
    rows: list[Rows] = Field(default_factory=list, max_length=10)
    groups: list[Group] = Field(default_factory=list, max_length=60)
    estimates: list[Estimate] = Field(default_factory=list, max_length=80)
    requirements: list[Requirement] = Field(default_factory=list, max_length=30)
    assumptions: Annotated[
        list[Annotated[str, cut(400)]], Field(max_length=20), BeforeValidator(several)
    ] = Field(default_factory=list)
    files: list[Item] = Field(default_factory=list, max_length=20)
    # Estimates that the data gave no value for. Solvio fills this in.
    missing: list[Annotated[str, cut(200)]] = Field(default_factory=list, max_length=80)


def strict(text):
    def constant(name):
        raise ValueError(name + " is not allowed in result.json. Use null for a missing value.")

    return json.loads(text, parse_constant=constant)


def set_aside(data):
    """Name estimates without a value, such as a median that was not reached.

    One that comes with a p-value or an interval is a mistake, which the program must correct.
    """
    rows = data.get("estimates") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(e, dict) for e in rows):
        return
    facts = ("value", "p", "low", "high", "statistic")
    empty = [e for e in rows if all(scalar(e.get(k)) is None for k in facts)]
    if empty and len(empty) < len(rows):
        data["estimates"] = [e for e in rows if e not in empty]
        data["missing"] = [str(e.get("name", "an estimate")) for e in empty][:80]


def read_result(raw, contents=None, files=()):
    """Return the result, or say what the program must change.

    files are those of the plan. The large ones among them have no contents here.
    """
    try:
        if len(raw) > 400_000:
            raise ValueError(
                "result.json is too large. Put long tables in CSV files, and don't list every feature "
                "in shuffle."
            )
        data = strict(raw.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        return None, ["out/result.json is not valid: " + str(exc)[:200]]
    set_aside(data)
    try:
        result = Result.model_validate(data)
        headers = [table(n, d)[0] for n, d in (contents or {}).items()]
        headers += [[c["name"] for c in f["columns"]] for f in large(files)]
        problems = numbered(result, headers)
        return None if problems else result, problems
    except ValidationError as exc:
        lines = [
            "result.json " + ".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()
        ]
        return None, [line[:200] for line in lines[:8]]


def png_size(data):
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return (width, height) if 0 < width <= 12000 and 0 < height <= 12000 else None


def rounded(value):
    """Four digits, but never fewer than the whole number has. A count must stay exact."""
    if 1000 <= abs(value) < 1e9:
        return round(value)
    return float(f"{value:.4g}")


def number(value):
    if value == int(value) and abs(value) < 1e9 or 1000 <= abs(value) < 1e9:
        return f"{round(value):,}"
    return f"{value:.4g}"


def words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def covered(phrase, item):
    """Match on words, so “Mann-Whitney” finds “Mann–Whitney U test”."""
    wanted = set(words(phrase))
    return wanted <= set(words(item.asked)) or wanted <= set(words(item.asked + " " + item.how))


def large(files):
    """The files that only the worker holds."""
    return [f for f in files if f.get("mounted")]


def recounted(name, data, result, groups, out):
    """For each group: its rows, those without blanks for each choice of columns, and unknown columns."""
    header = table(name, data)[0]
    counts = count_groups(name, data, groups)
    counts = [
        count_units(name, data, g) if g.each else n for g, n in zip(groups, counts, strict=True)
    ]
    # Most sizes fit at once. Look at the blanks only for the others.
    odd = [
        (g, analysed(result, g, header))
        for g, n in zip(groups, counts, strict=True)
        if n and not g.each and not n - out <= g.n <= n
    ]
    odd = [(g, sets) for g, sets in odd if all(s <= set(header) for s in sets)]
    kept = {}
    if odd:
        fits = count_filled(name, data, *map(list, zip(*odd, strict=True)))
        kept = {id(g): sizes for (g, _), sizes in zip(odd, fits, strict=True)}
    return [
        (n, kept.get(id(g), []), [c for c in g.without_blanks_in if c not in header])
        for g, n in zip(groups, counts, strict=True)
    ]


def on_worker(groups, counted):
    """The same, as Solvio's reader counted a large file on the worker."""
    found = []
    for g in groups:
        mine = (g.where, g.each, g.least)
        seen = next((c for c in counted if (c.where, c.each, c.least) == mine), None)
        if not seen:
            return None
        n = seen.exact if seen.exact == g.n and seen.alike is not None else seen.alike
        found.append((n, [size for _, size in seen.filled], seen.unknown))
    return found


def too_few_cells(name, contents, counts, group):
    """How many donors a group can have, if it is about those with enough cells in a large file.

    A list of donors has one row for each, so "at least 10" can't mean the rows of that list. The
    confirmed samples have one for each sample of a donor, and never one for a cell.
    """
    if name not in contents or not counts or not group.each or group.least < 2:
        return 0
    if (
        name != GROUPS
        and count_units(name, contents[name], group.model_copy(update={"least": 2})) != 0
    ):
        return 0
    return count_units(name, contents[name], group.model_copy(update={"least": 1}))


def check_groups(result, contents, counts=None):
    """Recount each group in the file. This catches a table read the wrong way around.

    counts holds what a worker counted in the large files, by name, or None if it had no time.
    """
    problems, counts = [], counts or {}
    if not result.groups and any(e.p is not None or e.null is not None for e in result.estimates):
        problems.append("groups is empty. List the size of each group behind the estimates.")
    excluded = {r.file.rsplit("/", 1)[-1]: sum(e.n for e in r.excluded) for r in result.rows}
    names = [*contents, *counts]
    by_file = {}
    for g in result.groups:
        name = g.file.rsplit("/", 1)[-1] or (names[0] if len(names) == 1 else "")
        if (g.where or g.each) and name in names:
            by_file.setdefault(name, []).append(g)
        elif g.where or g.each:
            problems.append(f"groups: “{g.label}” names no input file.")
    for name, groups in by_file.items():
        out = excluded.get(name, 0)
        if name in contents:
            sizes_of = recounted(name, contents[name], result, groups, out)
        elif not (sizes_of := on_worker(groups, counts[name] or [])):
            continue
        for g, (n, sizes, unknown) in zip(groups, sizes_of, strict=True):
            if most := too_few_cells(name, contents, counts, g):
                if g.n <= most:
                    continue
                n = most
            rule = " and ".join(f"{c} is {v}" for c, v in g.where.items()) or "any value"
            if n is None:
                problems.append(f"groups: “{g.label}” uses a column that {name} does not have.")
            elif not n:
                problems.append(f"groups: no row of {name} has {rule}. Use the file’s own values.")
            elif n - out <= g.n <= n or (
                name == GROUPS and name in contents and g.n == people_in(contents[name], g)
            ):
                continue
            elif g.each and not g.where and g.n < n and any(o.where for o in groups):
                # An extra part of the groups, such as “without the person in both”. No condition on a
                # column can say that, so there is nothing to count.
                continue
            elif g.each:
                at_least = f" with at least {g.least} rows" if g.least > 1 else ""
                problems.append(
                    f"groups: “{g.label}” has {g.n}. {name} has {n} different values of {g.each}"
                    f"{at_least} where {rule}. Correct the count and anything computed from it, or the "
                    "conditions in where."
                )
            elif unknown:
                problems.append(
                    f"groups: “{g.label}” has “{unknown[0]}” in without_blanks_in, which {name} does "
                    "not have. Name the file’s own columns." + elsewhere(unknown[0], name, contents)
                )
            elif g.without_blanks_in and sizes:
                if sizes[0] - out <= g.n <= sizes[0]:
                    continue
                problems.append(
                    f"groups: “{g.label}” has {g.n} rows. {name} has {sizes[0]} where {rule} and "
                    f"{', '.join(g.without_blanks_in)[:200]} is filled in, and {out} rows were "
                    "excluded. Correct the count and anything computed from it, or the columns."
                )
            elif g.n not in sizes:
                problems.append(
                    f"groups: “{g.label}” has {g.n} rows. {name} has {n} where {rule}, and {out} "
                    "rows were excluded. Correct the count and anything computed from it, or add the "
                    "missing conditions to where. If rows were left out only because of blanks, list "
                    "the columns in without_blanks_in. "
                    + (PEOPLE if name == GROUPS else OTHER)
                    + (PART if name == GROUPS and len(contents) > 1 else "")
                )
    return problems


# The file with the samples that a researcher confirmed for a public study.
GROUPS = "groups.csv"
PEOPLE = 'If n counts people and some gave several samples, keep where and add each="person".'
OTHER = (
    "If n counts something other than rows of this file, such as patients with several rows each, "
    "leave where empty."
)
PART = (
    " If this is only a part of a confirmed group, such as the people with a mutation, give in file the "
    "table with the column that divides it, and in where that column."
)


def people_in(data, group):
    """How many people a confirmed group has, if it doesn't say that it counts them."""
    if group.each:
        return None
    return count_units(GROUPS, data, group.model_copy(update={"each": "person", "least": 1}))


def elsewhere(column, name, contents):
    """Where a column is that a group needs, if another file has it."""
    for other, data in contents.items():
        if other != name and column in table(other, data)[0]:
            return f" {other} has it. Give that file if its columns define the group."
    return ""


def not_in_files(result, files, contents=None):
    """Estimates whose outcome is a column that the program made, so that Solvio can't shuffle it."""
    listed = files if contents is None else large(files)
    if any(f.get("wide") for f in listed):
        # A wide table lists only some of its columns.
        return []
    known = {c for name, data in (contents or {}).items() for c in table(name, data)[0]}
    known |= {c["name"] for f in listed for c in f.get("columns", [])}
    return [
        (e, c)
        for e in result.estimates
        if (c := next((c for c in e.shuffle if c not in known), ""))
    ]


def people(result, header):
    """Whether values in the rows of this table define the groups, so that a row is no gene."""
    return any(column in header for g in result.groups for column in g.where)


def numbered(result, headers):
    """Long lists of columns that could be samples, such as S1 to S12, with a gene in each row."""
    for e in result.estimates:
        if len(e.shuffle) <= FEW or over_time(e.shuffle):
            continue
        holds = [h for h in headers if set(e.shuffle) & set(h)]
        if holds and not any(people(result, h) for h in holds):
            return [
                f"“{e.name[:60]}”: shuffle names {len(e.shuffle)} numbered columns. If they are samples, "
                "leave shuffle out. If they are repeated measurements of one person, define the "
                "groups in where."
            ]
    return []


def same_names(result):
    """Names that stand for two results, such as those of two models."""
    values = {}
    for e in result.estimates:
        values.setdefault(" ".join(e.name.casefold().split()), []).append(e)
    found = [v for v in values.values() if len({e.value for e in v}) > 1]
    if not found:
        return []
    more = f" and {len(found) - 1} more" if len(found) > 1 else ""
    return [
        f"“{found[0][0].name}”{more}: several estimates share a name and have different values. A "
        "reader can't tell them apart. Give each one a name that says which model, group or scale it "
        "comes from, such as “…, adjusted for batch” and “…, not adjusted for batch”."
    ]


def advice(result, files, contents=None):
    """What would let a later check run. The numbers can be right without it."""
    if large(files):
        # Solvio doesn't shuffle these.
        return same_names(result)
    return same_names(result) + [
        f"{e.name}: shuffle names “{column}”, which is not a column of the file, so Solvio can’t test "
        "this estimate by shuffling. Name the file’s own column that it was made from. If it was made "
        "from several columns, or from clusters, leave shuffle out."
        for e, column in not_in_files(result, files, contents)
    ]


INTERVALS = "Intervals contain their estimates and p-values are valid"


def check(result, files, requirements, produced, contents=None, counted=None):
    """Compare a result with the files it came from. Order matters for display.

    counted holds the group sizes that a worker found in large files, by name.
    """
    rows, sums, numbers, direction, parts, outputs = ([] for _ in range(6))
    by_name = {r.file.rsplit("/", 1)[-1]: r for r in result.rows}
    confirmed = any(f.get("groups") for f in files)
    for f in files:
        row = by_name.get(f["name"])
        if not row and f.get("groups"):
            # Solvio's own list of the confirmed samples. Its groups are counted instead.
            continue
        if not row and f.get("study") and confirmed:
            # The other table of the study, which Solvio sent along. The question may not need it.
            if any(o.get("study") == f["study"] and o["name"] in by_name for o in files):
                continue
        if not row:
            rows.append(
                f"rows has no entry for {f['name']}. If the program has no use for it, say so: read "
                f"{f['rows']}, used 0, and one reason for all of them."
            )
            continue
        if row.read != f["rows"]:
            rows.append(
                f"rows says {row.read} rows were read from {f['name']}. It has {f['rows']}."
            )
        left = sum(e.n for e in row.excluded)
        if row.used + left != row.read:
            sums.append(
                f"{f['name']}: {row.used} used plus {left} excluded is not {row.read} read."
            )
    for e in result.estimates:
        if (e.low is None) != (e.high is None):
            numbers.append(f"{e.name}: give both ends of the interval or neither.")
        if e.p is not None and not 0 <= e.p <= 1:
            numbers.append(f"{e.name}: p must lie between 0 and 1.")
        if e.low is None or e.high is None:
            interval = None
        else:
            interval = (e.low, e.high)
            slack = 1e-9 * max(1, abs(e.low), abs(e.high))
            if not e.low - slack <= e.value <= e.high + slack:
                numbers.append(f"{e.name}: {e.value:g} is outside its interval.")
        if e.null is None:
            continue
        if e.statistic and re.fullmatch(
            r"(?i)[tz]([- ]?(value|stat(istic)?|score))?", e.statistic.name
        ):
            if (e.value - e.null) * e.statistic.value < 0:
                direction.append(
                    f"{e.name}: the estimate and its {e.statistic.name} statistic point in opposite directions."
                )
        if interval and e.p is not None and (e.level or 95) == 95:
            apart = not interval[0] <= e.null <= interval[1]
            # Different methods can disagree near the threshold. Flag clear conflicts only.
            if (apart and e.p > 0.2) or (not apart and e.p < 0.01):
                direction.append(f"{e.name}: the p-value and the interval disagree.")
    for phrase in requirements:
        if not any(covered(phrase, item) for item in result.requirements):
            parts.append(f"requirements does not say how “{phrase}” was handled.")
    if not result.requirements:
        parts.append("requirements is empty. List each part of the question.")
    for item in result.requirements:
        if not item.how:
            parts.append(f"requirements: say how “{item.asked}” was handled, or why not.")
    for item in result.files:
        if item.path.rsplit("/", 1)[-1] not in produced:
            outputs.append(f"files lists {item.path}, which was not written to out/.")
    if result.status == "answered" and not result.estimates:
        outputs.append(NO_NUMBERS)
    counts = {f["name"]: (counted or {}).get(f["name"]) for f in large(files)}
    return [
        dict(name="Rows read match the file", problems=rows),
        dict(name="Rows used and excluded add up", problems=sums),
        # The upload may have expired, so an old result can't be recounted.
        *([group_sizes(result, contents, counts)] if contents is not None else []),
        dict(name=INTERVALS, problems=numbers),
        dict(name="Estimates, statistics and intervals agree in direction", problems=direction),
        dict(name="Each part of the question is accounted for", problems=parts),
        dict(name="Reported numbers and files exist", problems=outputs),
    ]


def group_sizes(result, contents, counts):
    found = dict(name="Group sizes match the file", problems=check_groups(result, contents, counts))
    missed = [name for name, seen in counts.items() if seen is None]
    if missed and not found["problems"] and any(g.where for g in result.groups):
        why = "There was no time left to count the rows of each group in "
        return dict(found, skipped=True, note=why + " and ".join(missed) + ".")
    return found


NO_NUMBERS = "estimates is empty. Report the numbers that answer the question."
NUMBER = re.compile(
    r"(?<![\w.])([<>≤≥]?\s?)([-−–+]?)(\d[\d,]*(?:\.\d+)?|\.\d+)"
    r"(?:\s?[×x]\s?10\s?\^?\s?([-−–]?\d+|[⁻⁰¹²³⁴-⁹]+)|[eE]([-+]?\d+))?(%?)(?![\w])"
)
SUPER = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")


def known_numbers(result):
    found = []
    for r in result.rows:
        found += [r.read, r.used, r.read - r.used, *(e.n for e in r.excluded)]
    found += [g.n for g in result.groups]
    for e in result.estimates:
        said = (e.value, e.low, e.high, e.p, e.level, e.null, e.with_duplicates)
        found += [v for v in said if v is not None]
        if e.statistic:
            found.append(e.statistic.value)
    return [abs(v) for v in found]


def quoted_text(result):
    parts = [result.method, *result.assumptions, *(e.name for e in result.estimates)]
    parts += [e.how for e in result.estimates] + [g.label for g in result.groups]
    for item in result.requirements:
        parts += [item.asked, item.how]
    return " ".join(parts + [e.reason for r in result.rows for e in r.excluded])


# Small numbers that count things in a sentence rather than report a result.
COUNTED = re.compile(
    r"\s*(?:[a-z-]+\s+)?(?:steps?|(?:sub)?groups?|arms?|analys[ei]s|models?|tests?|checks?|"
    r"comparisons?|interactions?|terms?|p-values?|estimates?|files?|columns?|outcomes?|"
    r"variables?|covariates?|markers?|compounds?|doses?|visits?|sites?|batches|genotypes?|"
    r"categories|programs?|methods?|questions?|papers?|studies|reviews?|ways?)\b",
    re.I,
)
REFERRED = re.compile(r"\b(?:steps?|figure|table|file)\s+(?:\d+(?:,| and|, and| or)\s+)*$", re.I)


def counts(answer, m):
    """Whether a small whole number is a count or a reference, such as “two of 3 models”."""
    return bool(
        m[3] in ("0", "1")
        or COUNTED.match(answer, m.end())
        or REFERRED.search(answer[: m.start(3)])
    )


def stray_numbers(answer, result, context="", *, strict=False):
    """Numbers in the prose that the program did not report.

    Small whole numbers pass, or with strict only those that count things.
    """
    values = known_numbers(result)
    # A ratio of 0.72 may be described as 28% lower.
    changes = [
        abs(1 - v)
        for e in result.estimates
        if e.null == 1 or re.search(r"\b(?:ratio|fold)\b", e.name, re.I)
        for v in (e.value, e.low, e.high)
        if v is not None
    ]
    quoted = list(NUMBER.finditer(context + " " + quoted_text(result)))
    spoken = {m[3].replace(",", "") for m in quoted}
    percentages = {m[3] for m in quoted if m[6]}
    strays = []
    for m in NUMBER.finditer(answer):
        sign, digits, power, exponent, percent = m[1].strip(), m[3], m[4], m[5], m[6]
        plain = digits.replace(",", "")
        value = float(plain)
        places = len(plain.split(".")[1]) if "." in plain else 0
        small = not places and value <= 10 and not power and not exponent
        if plain in (percentages if strict and percent and small else spoken):
            continue
        if small and (not strict or not percent and counts(answer, m)):
            continue
        if percent and plain in ("90", "95", "99"):
            continue
        shift = int((power or exponent or "0").translate(SUPER).replace("−", "-").replace("–", "-"))
        if not places and not shift:
            # “About 11,000” is a fair reading of 11,290.
            places = -(len(plain) - len(plain.rstrip("0")))
        scale = 10.0**shift
        value *= scale
        slack = 0.5 * 10.0**-places * scale * (1 + 1e-6)
        if percent and any(abs(v * 100 - value) <= slack for v in changes):
            continue
        # A percentage may restate a proportion.
        if any(
            abs(v * k - value) <= slack or (sign in ("<", "≤") and v * k <= value)
            for v in values
            for k in ((1, 100) if percent else (1,))
        ):
            continue
        strays.append(m[0].strip())
    return list(dict.fromkeys(strays))


def sentences_of(text):
    return re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", text.strip())


LONG_DECIMAL = re.compile(
    r"(?<![\w./])(?<!\d,)(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{7,}(?:[eE][-+]?\d+)?(?![\w/])"
)


def shortened(answer):
    """The prose with numbers such as 0.17952541633609737 rounded as in the table below it."""
    return LONG_DECIMAL.sub(lambda m: number(float(m[0].replace(",", ""))), answer)


def without_strays(answer, result, context="", strays=stray_numbers):
    """Drop each sentence that quotes a number the program did not report."""
    sentences = sentences_of(answer)
    kept = [s for s in sentences if not strays(s, result, context)]
    if kept[:1] != sentences[:1]:
        # Later sentences lean on the finding. Without it they mislead.
        kept = []
    return " ".join(kept), len(sentences) - len(kept)


class BadReply(ValueError):
    pass


FENCE = re.compile(r"^```[ \t]*([\w+-]*)[^\n]*\n(.*?)^```[ \t]*$", re.S | re.M)
# The prompts show JSON on the same line as its fence, and models copy that.
INLINE = re.compile(r"^```[ \t]*json[ \t]*(\{.*?\})\s*```[ \t]*$", re.S | re.M | re.I)
# Some models leave the end of a tool call behind their program, which is a syntax error.
STRAY = re.compile(r"(\s*^[ \t]*</(?:\w+:)?(?:parameter|invoke|function_calls)>[ \t]*)+\s*\Z", re.M)
# Some models end a program as if it were inside a JSON string, with \" for a quote and \n for a line.
JSON_END = re.compile(r"^```[ \t]*([\w+-]+)[^\n]*\n(.*)\\n```\s*\Z", re.S | re.M)
ESCAPE = re.compile(r'\\(["\\nt/])')
# Some models open the program right behind a sentence, without a new line.
GLUED = re.compile(r"(?<=[^\s`])[ \t]*(```[ \t]*(?:python3?|py|r)[ \t]*\n)", re.I)
LANGUAGES = {"python": "python", "py": "python", "python3": "python", "r": "r"}


BRACKETS = {")": "(", "]": "[", "}": "{"}


def unreadable(code):
    """The first line that Python can't split into words, or whose bracket closes another kind, or 0.

    It says nothing else about the grammar.
    """
    opened = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            if token.type != tokenize.OP:
                continue
            if token.string in BRACKETS.values():
                opened.append(token.string)
            elif opener := BRACKETS.get(token.string):
                if not opened or opened.pop() != opener:
                    return token.start[0]
    except tokenize.TokenError as exc:
        return exc.args[1][0]
    except SyntaxError as exc:
        return exc.lineno or 1
    return 0


def slip(language, code):
    """What to tell a model whose program can't be read, so that no run is spent on it."""
    if language != "python" or not (bad := unreadable(code)):
        return ""
    line = (code.split("\n")[bad - 1 : bad] or [""])[0].strip()[:200]
    return (
        f"Python can't read line {bad} of your program: {line}\nA bracket or a quote is wrong there or "
        "before it. Nothing ran. Reply with the whole corrected program."
    )


def unescaped(code):
    """A Python program whose end was written like a JSON string, as it was meant.

    Nothing changes unless the program can't be read as it is and can be read afterwards.
    """
    if not ESCAPE.search(code) or not (bad := unreadable(code)):
        return code
    lines, plain = code.split("\n"), {"n": "\n", "t": "\t"}
    end = ESCAPE.sub(lambda m: plain.get(m[1], m[1]), "\n".join(lines[bad - 1 :]))
    fixed = "\n".join([*lines[: bad - 1], end])
    return code if unreadable(fixed) else fixed


def json_blocks(text):
    """Every fenced block that may hold JSON, or the whole reply if there is none."""
    blocks = [code for tag, code in FENCE.findall(text) if tag.casefold() in ("json", "")]
    return blocks + INLINE.findall(text) or [text]


def parse_reply(raw, language="auto"):
    """Read one model reply as a program, an answer or a refusal."""
    text = raw.strip()
    blocks = [(tag.casefold(), code) for tag, code in FENCE.findall(text)]
    if not any(tag in LANGUAGES for tag, _ in blocks) and GLUED.search(text):
        text = GLUED.sub(r"\n\1", text)
        blocks = [(tag.casefold(), code) for tag, code in FENCE.findall(text)]
    if not blocks and (end := JSON_END.search(text)):
        blocks = [(end[1].casefold(), end[2])]
    programs = [(LANGUAGES[tag], code) for tag, code in blocks if tag in LANGUAGES]
    if programs:
        chosen, code = max(programs, key=lambda item: len(item[1]))
        code = STRAY.sub("\n", code)
        if chosen == "python":
            code = unescaped(code)
        if language != "auto" and chosen != language:
            raise BadReply(f"Write the program in {'R' if language == 'r' else 'Python'}.")
        if len(code) > 200_000:
            raise BadReply("Shorten the program to under 200,000 characters.")
        return "program", (chosen, code.strip() + "\n")
    for item in json_blocks(text):
        try:
            data = json.loads(item)
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict):
            for key in ("answer", "cannot_answer"):
                if isinstance(data.get(key), str) and data[key].strip():
                    return key, data[key].replace("\0", "").strip()[:4000]
    raise BadReply(
        "Reply with one fenced block: a python or r program, or json with answer or cannot_answer."
    )
