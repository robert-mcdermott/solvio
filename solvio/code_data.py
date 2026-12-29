"""Notice problems in a table that a sound program and a sound check both pass over.

Two programs that read the wrong column agree with each other. So Solvio looks at the file itself, before
anything is planned, for four patterns:
- a time of an event that stands apart from the time of follow-up
- blanks that are far more common in one of two groups than in the other
- features that jump from zero to very high values, with nothing between
- values that a person can't have, such as an age below zero, and codes for a missing value

The models are told what was found. If a program still passes over it, the reader is told too.
"""

import csv
import re
from array import array
from math import erfc, sqrt

from .code_contract import MISSING, NUMERAL, Unreadable, number, profile, table
from .code_tables import words

NAME = "Problems in the data"
# Larger tables are left alone, so that an upload stays quick.
MAX_ROWS = 200_000
MAX_CELLS = 30_000_000
PAIRED = 300
SHOWN = 6
# Entries that say that nothing is known.
UNKNOWN = {*MISSING, "none", "unknown", "missing", "not known", "not recorded", "not reported"}
TIME = re.compile(r"(?i)(day|week|month|year|time|durat|follow|surviv)")
# What a living person can have. A measurement is only judged if its middle value is usual for these
# units, so that grams per decilitre aren't taken for grams per litre, or a mouse for a person.
POSSIBLE = (
    ("age", {"age"}, (18, 100), (0, 120)),
    ("BMI", {"bmi", "body mass index"}, (15, 45), (7, 200)),
    ("heart rate", {"heart rate", "pulse", "pulse rate", "hr"}, (50, 150), (10, 350)),
    ("systolic blood pressure", {"systolic", "sbp"}, (90, 180), (20, 350)),
    ("diastolic blood pressure", {"diastolic", "dbp"}, (50, 110), (5, 250)),
    ("oxygen saturation", {"oxygen saturation", "spo", "sao"}, (80, 100), (10, 100)),
    ("body temperature", {"temperature", "temp"}, (35, 39.5), (20, 46)),
    ("height", {"height"}, (140, 200), (40, 260)),
    ("height", {"height"}, (1.4, 2), (0.4, 2.6)),
    ("weight", {"weight"}, (45, 110), (1, 650)),
    ("sodium", {"sodium", "na"}, (125, 155), (80, 220)),
    ("potassium", {"potassium", "k"}, (3, 6), (1, 15)),
    ("haemoglobin", {"haemoglobin", "hemoglobin", "hb", "hgb"}, (80, 180), (15, 260)),
    ("haemoglobin", {"haemoglobin", "hemoglobin", "hb", "hgb"}, (8, 18), (1.5, 26)),
    ("albumin", {"albumin"}, (25, 50), (3, 80)),
    ("albumin", {"albumin"}, (2.5, 5), (0.3, 8)),
    ("glucose", {"glucose"}, (4, 12), (0.3, 120)),
    ("glucose", {"glucose"}, (70, 220), (5, 2200)),
    ("length of follow-up", {"follow", "followup", "followed", "survival"}, (0, 1e9), (0, None)),
)
# A change, a score or a unit of time makes it another measurement.
OTHER = re.compile(
    r"\b(change|diff|difference|delta|score|index|z|log|ln|ratio|group|category|sd|se|percentile|loss|gain"
    r"|rank|day|days|week|weeks|month|months|hour|hours|birth|gestational)\b"
)
CODES = {str(sign * int(d * n)) for d in "789" for n in (2, 3, 4, 5) for sign in (1, -1)} | {"-9"}
MARKS = {float(c) for c in CODES}
# Symbols that also mean something else, such as K for thousands. They count beside these words only.
SYMBOLS = {"na", "k"}
BESIDE = {
    "baseline",
    "day",
    "serum",
    "plasma",
    "blood",
    "admission",
    "pre",
    "post",
    "initial",
    "mmol",
    "l",
}
# How many features a table needs before a few odd ones stand out.
FEATURES = 500


def tested(a, n, b, m):
    """The p-value for a difference between a of n and b of m, by the normal approximation."""
    share = (a + b) / (n + m)
    spread = sqrt(share * (1 - share) * (1 / n + 1 / m))
    return erfc(abs(a / n - b / m) / spread / sqrt(2)) if spread else 1.0


def two_groups(cells):
    """The two entries of a column that splits the rows into groups, or None."""
    counts = {}
    for c in cells:
        if c is not None:
            counts[c] = counts.get(c, 0) + 1
            if len(counts) > 2:
                return None
    if len(counts) != 2 or min(counts.values()) < 10 or sum(counts.values()) < 0.95 * len(cells):
        return None
    return sorted(counts, key=lambda c: (counts[c], c))


def times(header, columns, splits):
    """Times of an event, such as a day of death, beside the time that everyone was followed."""

    def numbers(i):
        try:
            return [None if c is None else float(c) for c in columns[i]]
        except ValueError:
            return None

    clocks = {i: v for i, name in enumerate(header) if TIME.search(name) and (v := numbers(i))}
    found = []
    for event, values in clocks.items():
        filled = [v is not None for v in values]
        if not 0.005 <= sum(filled) / len(filled) <= 0.95:
            continue
        for split, groups in splits.items():
            # The event time is there for one group and blank for the other.
            for had in groups:
                there = [f for f, c in zip(filled, columns[split], strict=True) if c == had]
                other = [f for f, c in zip(filled, columns[split], strict=True) if c != had]
                if sum(there) >= 0.9 * len(there) and sum(other) <= 0.02 * len(other):
                    break
            else:
                continue
            for total, whole in clocks.items():
                if total == event or sum(v is not None for v in whole) < 0.95 * len(whole):
                    continue
                pairs = [
                    (a, b)
                    for a, b in zip(values, whole, strict=True)
                    if a is not None and b is not None
                ]
                before = sum(a < b for a, b in pairs)
                if (
                    sum(a <= b for a, b in pairs) < 0.95 * len(pairs)
                    or before < 0.1 * len(pairs)
                    # Two counts of days, not a day beside a calendar year.
                    or sum(a for a, _ in pairs) < 0.02 * sum(b for _, b in pairs)
                ):
                    continue
                e, s, t = header[event], header[split], header[total]
                found.append(
                    dict(
                        kind="time",
                        columns=[e, s, t],
                        text=f"{e} is filled only where {s} is {had}. In {before:,} of these "
                        f"{len(pairs):,} rows it is earlier than {t}, so {t} isn’t the time of the "
                        f"event. The time to the event is {e} for rows where {s} is {had}, and {t} "
                        "for the others. With one time for everyone, the event comes too late. This is "
                        f"only about {s}. It is no reason to stop following people at {e} in a "
                        "question about another event, which would lose the events that come later.",
                    )
                )
    return found


def gaps(header, columns, splits):
    """Blanks that go with one of two groups. Leaving these rows out can change the answer."""
    found, pairs = {}, len(header) * max(1, len(splits))
    for i, cells in enumerate(columns):
        empty = [c is None for c in cells]
        if sum(empty) < max(10, 0.03 * len(empty)):
            continue
        counts = {}
        for split, groups in splits.items():
            if split == i:
                continue
            seen = counts[split] = {g: [0, 0] for g in groups}
            for e, c in zip(empty, columns[split], strict=True):
                if c in seen:
                    seen[c][0] += e
                    seen[c][1] += 1
        if any(max(a / n for a, n in seen.values()) > 0.98 for seen in counts.values()):
            # The column is for one group only, such as a dose or a day of death.
            continue
        for split, seen in counts.items():
            (a, n), (b, m) = seen.values()
            p = tested(a, n, b, m)
            if abs(a / n - b / m) < 0.1 or p > 0.001 / pairs:
                continue
            one, two = sorted(seen, key=lambda g: -seen[g][0] / seen[g][1])
            # Columns that were filled in together have the same blanks. Name them once.
            alike = found.setdefault((split, one, *seen[one], two, *seen[two]), [p, []])
            alike[1].append(header[i])
    told = []
    for (split, one, a, n, two, b, m), (_, names) in sorted(found.items(), key=lambda x: x[1][0]):
        some = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        s = header[split]
        told.append(
            dict(
                kind="gaps",
                columns=[s, *names],
                text=f"{some} {'is' if len(names) == 1 else 'are'} blank for {a:,} of {n:,} rows "
                f"({a / n:.0%}) where {s} is {one}, and for {b:,} of {m:,} ({b / m:.0%}) where it is "
                f"{two}. Leaving out these rows removes the two groups unequally, which can distort any "
                f"link with {s}.",
            )
        )
    return told


def outside(name, values):
    """What a column measures and the lowest and highest value that a person can have, or None."""
    said = " " + words(name) + " "
    plain = said.replace("body mass index", "bmi")
    middle = sorted(values)[len(values) // 2]
    for what, names, usual, (low, high) in POSSIBLE:
        if not any(f" {n} " in said for n in names) or not usual[0] <= middle <= usual[1]:
            continue
        if (parts := set(said.split())) & names & SYMBOLS and not parts <= SYMBOLS | BESIDE:
            continue
        if OTHER.search(plain if high else re.sub(r"days?|weeks?|months?", "", plain)):
            continue
        if what == "age" and sum(v >= 18 for v in values) < 0.75 * len(values):
            # With many small values, these may be months.
            high = None
        # Ages near zero among adults, with no child between them, are slips and not infants.
        if what == "age" and not any(5 <= v < 15 for v in values):
            few = sum(v < 5 for v in values)
            if 0 < few <= 0.05 * len(values) and sum(v >= 18 for v in values) >= 0.95 * len(values):
                low = 5
        return what, low, high
    return None


def impossible(header, columns):
    """Values that a person can't have, and numbers that stand for a missing value."""
    found = []
    for name, cells in zip(header, columns, strict=True):
        filled = [c for c in cells if c is not None]
        said = f" {words(name)} "
        known = any(f" {n} " in said for _, names, _, _ in POSSIBLE for n in names)
        codes = {c for c in set(filled) if c.removesuffix(".0") in CODES}
        if not known and not codes:
            continue
        if len(filled) < 30 or not all(re.fullmatch(NUMERAL, c) for c in filled):
            continue
        values, left = [float(c) for c in filled], []
        told, limits = [], []
        for code in sorted(codes, key=float):
            # A code is repeated and lies far from every other value.
            value, rest = float(code), [v for v in values if v != float(code)]
            rest = [v for v in rest if v not in MARKS] or [value]
            times = len(values) - sum(v != value for v in values)
            if times > 1 and min(rest) >= 0 and (value < 0 or value >= 3 * max(rest) > 0):
                told.append(
                    f"{number(value)} in {times:,} rows, which is far from every other value"
                )
                left.append(value)
                limits.append(value)
        values = [v for v in values if v not in left]
        if len(values) >= 30 and (rule := outside(name, values)):
            what, low, high = rule
            under = sum(v < low for v in values)
            over = sum(v > high for v in values) if high else 0
            if 0 < under + over <= 0.3 * len(values):
                few = " and ".join(
                    f"{n:,} {'value' if n == 1 else 'values'} {side} {number(limit)}"
                    for n, side, limit in ((under, "below", low), (over, "above", high))
                    if n
                )
                adults = " while nearly everyone else is an adult" * (what == "age" and low == 5)
                told.append(f"{few}{adults}, which can’t be the {what} of a person")
                limits += [low] * bool(under) + [high] * bool(over)
        if told:
            found.append(
                dict(
                    kind="values",
                    columns=[name],
                    limits=limits,
                    text=f"{name} has {', and '.join(told)}. These are most likely slips or stand for "
                    "a missing value, so they are best read as blank.",
                )
            )
    return found


def jumps(labels, zeros, others, lowest, sample):
    """Features that are zero in some samples and among the highest values in all others."""
    if len(labels) < FEATURES or len(sample) < 1000:
        return []
    # Rounded first, so that the note gives the very cut-off that was used.
    high = float(f"{sorted(sample)[int(0.95 * len(sample))]:.2g}")
    odd = [
        i
        for i in range(len(labels))
        if zeros[i] >= 2 and others[i] >= 2 and high > 0 and lowest[i] > high
    ]
    # In data with many dropouts, such as single cells, this is common and means little.
    if not odd or len(odd) > max(5, 0.005 * len(labels)):
        return []
    names = [labels[i] for i in sorted(odd, key=lambda i: -lowest[i])]
    one = len(names) == 1
    return [
        dict(
            kind="jumps",
            columns=[],
            features=names[:200],
            # Models read this before any program runs, so it holds no entry of the file.
            text=f"{'One feature is' if one else f'{len(names)} features are'} exactly zero in at "
            f"least two samples and above {number(high)} in all others, of which there are at least "
            "two. That is typical of a "
            "value that could not be measured and was stored as zero. It can be real, for example "
            "for a gene on the Y chromosome or one that was deleted. These features have huge "
            "changes and tiny p-values, so they come first in any ranking.",
        )
    ]


def in_rows(header, rows):
    """A table with a feature in each row and a sample in each column."""
    labels, zeros, others, lowest, sample = [], [], [], [], array("d")
    for row in rows:
        values = []
        for cell in row:
            if re.fullmatch(NUMERAL, cell.strip()):
                values.append(float(cell))
        if len(values) < 4 or len(values) < 0.5 * len(header):
            continue
        some = [v for v in values if v]
        labels.append(row[0].strip()[:60])
        zeros.append(len(values) - len(some))
        others.append(len(some))
        lowest.append(min(some, default=0))
        sample.extend(some[len(labels) % 3 :: 3])
    return jumps(labels, zeros, others, lowest, sample)


def in_columns(header, rows):
    """A table with a sample in each row and a feature in each column."""
    width = len(header)
    zeros, others, lowest = [0] * width, [0] * width, [0.0] * width
    sample, words = array("d"), set()
    for at, row in enumerate(rows):
        for i, cell in enumerate(row[:width]):
            try:
                value = float(cell)
            except ValueError:
                if cell.strip().casefold() not in UNKNOWN:
                    words.add(i)
                continue
            if value:
                others[i] += 1
                lowest[i] = min(lowest[i], value) if others[i] > 1 else value
                if (at + i) % 3 == 0:
                    sample.append(value)
            else:
                zeros[i] += 1
    kept = [i for i in range(width) if i not in words]
    return jumps(
        [header[i] for i in kept],
        *([x[i] for i in kept] for x in (zeros, others, lowest)),
        sample,
    )


def look(name, data, rows):
    """What may mislead an analysis of this table. `rows` is how many it has."""
    try:
        header, body = table(name, data)
        if rows > MAX_ROWS or rows * len(header) > MAX_CELLS or len(header) < 2:
            return []
        if len(header) >= FEATURES:
            return in_columns(header, body)
        found = []
        if rows >= FEATURES and len(header) >= 5:
            found = in_rows(header, body)
            body = table(name, data)[1]
        if len(header) > PAIRED or rows < 30:
            return found
        columns = [[] for _ in header]
        for row in body:
            # Spreadsheets often leave empty rows between or below the data.
            if not any(cell.strip() for cell in row):
                continue
            for i, cells in enumerate(columns):
                cell = row[i].strip() if i < len(row) else ""
                cells.append(None if cell.casefold() in UNKNOWN else cell)
    except (csv.Error, Unreadable):
        return []
    splits = {i: g for i, cells in enumerate(columns) if (g := two_groups(cells))}
    return [
        *found,
        *times(header, columns, splits)[:SHOWN],
        *impossible(header, columns)[:SHOWN],
        *gaps(header, columns, splits)[:SHOWN],
    ]


def described(name, data):
    """A table's profile, with what may mislead an analysis of it."""
    about = profile(name, data)
    found = look(name, data, about["rows"])
    return dict(about, look=found) if found else about


def reads(text, name):
    """Whether a program or a question names this column or feature."""
    return bool(re.search(r"(?<![\w.])" + re.escape(name) + r"(?![\w])", text))


def uses(program, name):
    """Whether a program names this column, also as an attribute such as d.age or d$age."""
    return bool(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", program))


def touched(finding, text):
    """Whether a text names the columns that a finding is about."""
    if finding["kind"] == "gaps":
        split, *names = finding["columns"]
        return reads(text, split) and any(reads(text, n) for n in names)
    if finding["kind"] == "values":
        return reads(text, finding["columns"][0])
    return finding["kind"] == "jumps" or all(reads(text, c) for c in finding["columns"][:2])


def wrong_time(finding, program):
    event, split, total = finding["columns"]
    return uses(program, split) and uses(program, total) and not uses(program, event)


# A program that sorts values out says so, or compares the column with a number.
SORTS_OUT = re.compile(
    r"(?i)impossib|implausib|invalid|not plausible|out[- ]of[- ]range|sentinel|missing code"
)
LIMIT = r"[\"'`\])]*(\.(between|where|mask|replace|clip|lt|le|gt|ge)\b|\s*(<|>|==|!=|%in%))"


def kept_all(finding, program):
    """Whether a program reads a column with impossible values and seems to use them."""
    name = finding["columns"][0]
    if not uses(program, name) or SORTS_OUT.search(program):
        return False
    if re.search(r"(?<!\w)" + re.escape(name) + LIMIT, program):
        return False
    # Many programs copy the column first, as in: age <- as.numeric(d$age_years); age[age < 5] <- NA
    called = [w for w in words(name).split() if len(w) > 2 and w not in BESIDE] or [name]
    called = "|".join(map(re.escape, called))
    for limit in finding.get("limits", ()):
        compared = r"(?:[<>]=?|[=!]=|[:=]|\b(?:lt|le|gt|ge|between)\()\s*" + re.escape(f"{limit:g}")
        near = rf"(?i)(?:{called})[^\n]{{0,120}}\n?[^\n]{{0,80}}?{compared}(?:\.0*)?(?![\w.])"
        if re.search(near, program):
            return False
    return True


def named(finding, result):
    """The features of a finding that this result reports, in its order."""
    names = finding["features"]
    first = {}
    for i, e in enumerate(result.estimates):
        for word in re.findall(r"[\w.\-]+", e.name):
            first.setdefault(word.strip(".-"), i)
    return sorted((n for n in names if n in first), key=first.get)


def advice(program, files):
    """Ask the model to look again at a time or at impossible values that it passed over."""
    return [
        f"{f['text']} This program reads {f['columns'][0]} and doesn’t seem to leave these values out. "
        "If the column matters for the result, read them as blank and say how many there were, unless the "
        "researcher wants them kept. If the program does it already, answer."
        for file in files
        for f in file.get("look", ())
        if f["kind"] == "values" and kept_all(f, program)
    ] + [
        f"{f['text']} This program doesn’t read {f['columns'][0]}. If it models the time to "
        f"this event, use {f['columns'][0]} for the rows with the event, even if the question names "
        "the other column, and say so in the answer. If it doesn’t, answer."
        for file in files
        for f in file.get("look", ())
        if f["kind"] == "time" and wrong_time(f, program)
    ]


def leading(result, files):
    """Ask for features that were measured, if those that jump from zero lead the result."""
    return [
        f"The estimates name {', '.join(names[:6])}. {f['text']} Unless the question asks about them, "
        "report the ten clearest features without them. Keep up to three of them as further "
        "estimates, and name them in the answer as features to check."
        for file in files
        for f in file.get("look", ())
        if f["kind"] == "jumps" and len(names := named(f, result)) > 3
    ]


def check(program, result, files):
    """What the reader should know about how this result treats what was found in the files."""
    warnings = []
    left = {r.file.rsplit("/", 1)[-1]: sum(e.n for e in r.excluded) for r in result.rows}
    for file in files:
        for f in file.get("look", ()):
            if f["kind"] == "time" and wrong_time(f, program):
                warnings.append(f"{f['text']} The program doesn’t read {f['columns'][0]}.")
            elif f["kind"] == "values" and kept_all(f, program):
                warnings.append(f"{f['text']} The program doesn’t seem to leave them out.")
            elif f["kind"] == "gaps" and touched(f, program):
                blank = next(c["blank"] for c in file["columns"] if c["name"] == f["columns"][1])
                if left.get(file["name"], 0) >= max(1, 0.9 * blank):
                    warnings.append(f["text"])
            elif f["kind"] == "jumps" and (names := named(f, result)):
                some = ", ".join(names[:6])
                warnings.append(
                    f"The result names {some}. In {file['name']} "
                    + ("this feature is" if len(names) == 1 else "these features are")
                    + " exactly zero in some samples and very high in all others. That is typical of a "
                    "value that could not be measured. Check the raw data before you rely on it."
                )
    if not warnings:
        return None
    return dict(name=NAME, problems=[], warning=" ".join(warnings[:4]))


def with_names(finding):
    """The text for a reader, who may see the names of features."""
    names = finding.get("features", [])
    some = ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")
    return finding["text"] + (
        f" {'It is' if len(names) == 1 else 'They are'} {some}." * bool(names)
    )


def relevant(files, text):
    """The findings about columns or features that these questions and programs use."""
    return [
        dict(file=file["name"], text=with_names(f), plain=f["text"])
        for file in files
        for f in file.get("look", ())
        if touched(f, text)
    ]
