"""Checks that follow an answer: repeats, shuffled outcomes, a second program and a built-in method.

These look for wrong numbers that a program reports without an error. They can't show that a
method suits a study. Everything a run reports is untrusted, so it is read and bounded here.
"""

import json
import math
import re
from collections import Counter
from functools import cache
from itertools import combinations, islice
from pathlib import Path
from statistics import NormalDist
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError

from . import methods
from .code_contract import (
    GROUPS,
    MOMENT,
    Loose,
    Number,
    cut,
    decoded,
    not_in_files,
    number,
    over_time,
    sentences_of,
    strict,
    table,
)

RUNNER = Path(__file__).with_name("code_stress.py")
RUNS = dict(same=2, half=3, shuffle=40)
# Time for all of them together. Slow programs finish fewer.
SECONDS = 180
# Copies of larger files are tested two at a time.
LARGE = 10_000_000
# For a program that reads files of any size once more.
LONG = 540
UNCHANGED = "This needs altered copies, and Solvio doesn’t make them of single-cell files or very large ones."
# Fewer shuffled runs than this can't tell chance from a fault.
ENOUGH = 10
# With fewer pairs than this, shuffling too often gives the real groups back, or their opposite.
PAIRS = 5
REPEAT = "Gives the same numbers when run again"
DEPENDS = "Numbers come from the data"
SHUFFLE = "Finds no effect when the outcome is shuffled"
SECOND = "Agrees with a second program"
BUILT_IN = "Compared with a built-in method"
EXAMPLE = "Gives the reviewed result for its example"


def passed(name, note=""):
    return dict(name=name, problems=[], note=note)


def failed(name, problems, note=""):
    return dict(name=name, problems=problems[:6], note=note)


def untested(name, why):
    return dict(name=name, problems=[], note=why, skipped=True)


# The repeat, half and shuffle runs


class Numbers(Loose):
    name: Annotated[str, cut(200)] = ""
    value: Number | None = None
    low: Number | None = None
    high: Number | None = None
    p: Number | None = None


class Repeat(Loose):
    kind: Literal["same", "half", "shuffle"]
    state: Literal["ok", "error", "timeout", "skipped"]
    estimates: list[Numbers] = Field(max_length=80)


class Repeats(Loose):
    runs: list[Repeat] = Field(max_length=sum(RUNS.values()))


# How well a model fits, or what it leaves unexplained, doesn't fall to zero without an effect.
FIT = re.compile(
    r"(?i)\b(aicc?|bic|akaike|log-?likelihood|unexplained|calibration)\b"
    r"|\bresidual\b.*\b(share|variance|proportion|fraction|component)\b"
    r"|\b(share|variance|proportion|fraction|component)\b.*\bresidual\b"
)


# How many of many features pass a cut-off. A few near the line change this number.
COUNTED = re.compile(
    r"(?i)\b(genes?|features?|transcripts?|proteins?|peptides?|metabolites?|probes|sites|pathways|terms"
    r"|processes|sets)\b"
    r".*\b(differ\w*|significant\w*|fdr|false discovery|adjusted|up|down|up-?regulated"
    r"|down-?regulated|higher|lower|enriched)\b"
)

# A cut-off for the size of the effect, such as "|log2 fold change| >= 1". It names no ratio.
CUTOFF = re.compile(
    r"(?i)\bany fold[- ]?change"
    r"|\bfold[- ]?changes?\b\W{0,3}(?:(?:of|is|was)\s+)?"
    r"(?:at least|above|over|more than|greater than|beyond|>=|≥|>)\s*\d"
)


def counted(e):
    if e.value is None or e.value < 0 or e.value != int(e.value) or e.low is not None:
        return False
    # Chance alone gives some, such as half of the genes with the same sign in two batches.
    if e.null:
        return False
    # A ratio of exactly 2 is not a number of genes.
    ratio = e.null == 1 or re.search(
        r"(?i)\b(fold|ratio|share|percent\w*)\b", CUTOFF.sub("", e.name)
    )
    return not ratio and bool(COUNTED.search(f"{e.name}. {e.how or ''}"))


def shuffled(e, result):
    """Whether shuffling this estimate's outcome should remove its effect."""
    grouping = {column for g in result.groups for column in g.where}
    columns = set(e.shuffle)
    named = [c for c in columns if re.search(rf"(?i)(?<!\w){re.escape(c)}(?!\w)", e.name)]
    # Columns move together, which keeps an effect between them in place, such as a correlation,
    # a paired change or a comparison of the groups they define.
    linked = len(columns) > 1 and (
        grouping & columns or len(named) > 1 or re.search(r"(?i)\bcorrelat", e.name)
    )
    # The dates of a survival time move together, so an effect of calendar time stays in place.
    linked = linked or len(columns) > 1 and CALENDAR.search(e.name)
    tested = e.p is not None or e.null is not None or counted(e)
    return bool(columns) and tested and not linked and not FIT.search(e.name)


BEGINS = r"diagnosis|surgery|operation|transplant\w*|treatment|admission|enrol\w*|inclusion|scan"
CALENDAR = re.compile(
    rf"(?i)\bcalendar\b|\b(year|date|period|era) of ({BEGINS})\b|\b({BEGINS}) (year|date|period|era)\b"
)
DATE = re.compile(
    r"(?i)(\d{4}([-/.])\d{1,2}\2\d{1,2}|\d{1,2}([-/.])\d{1,2}\3\d{2,4}"
    r"|\d{1,2}[ -][a-z]{3,9}\.?[ -]\d{2,4})([ T]\d{1,2}:\d{2}.*)?"
)


def dated(result, header, rows, program):
    """The columns with a person's dates that a program reads, apart from the date of birth.

    A survival time is often worked out from two dates. If only the last one were shuffled, the time
    would still depend on when each person started, and so on whatever changed over the years.
    """
    grouping = {column for g in result.groups for column in g.where}
    found = []
    for at, name in enumerate(header):
        cells = [c for r in rows if at < len(r) and (c := r[at].strip()).casefold() not in BLANK]
        if not cells or sum(bool(DATE.fullmatch(c)) for c in cells) < 0.9 * len(cells):
            continue
        # R turns "last seen" into last.seen.
        read = any(
            re.search(rf"(?<!\w){re.escape(n)}(?!\w)", program)
            for n in {name, re.sub(r"\W", ".", name)}
        )
        if read and name not in grouping and not re.search(r"(?i)birth|born|dob(?![a-z])", name):
            found.append(name)
    return found


def together(result, columns, dates=()):
    """Sets of columns to shuffle as one. A survival time stays with its event, and a date with the
    other `dates` of the same person."""
    sets = []
    for e in result.estimates:
        wanted = set(e.shuffle)
        if not shuffled(e, result) or not wanted <= set(columns):
            continue
        if wanted & set(dates):
            wanted |= set(dates)
        for other in [s for s in sets if s & wanted]:
            wanted |= other
            sets.remove(other)
        sets.append(wanted)
    return [sorted(s) for s in sets]


def visits(sets):
    """Within each set, the columns that hold one measurement at three or more times.

    People swap their rows as a whole, which keeps a rise or fall over time in place. The values of
    each person therefore change places as well, so that an effect of time disappears too. Columns
    that are only numbered stay where they are, because they can be different markers.
    """
    found = []
    for columns in sets:
        alike = {}
        for c in columns:
            alike.setdefault(MOMENT.sub("#", " ".join(c.casefold().split())), []).append(c)
        found += [a for a in alike.values() if len(a) > 2 and over_time(a)]
    return found


BLANK = {"", "na", "n/a", "nan", "null", "none"}


def measured(cells):
    """Whether a column holds numbers, apart from blanks."""
    cells = [c for c in (c.strip() for c in cells) if c.casefold() not in BLANK]
    try:
        return bool(cells) and all(math.isfinite(float(c)) for c in cells)
    except ValueError:
        return False


def series(names):
    """Ways to sort column names into groups by the numbers in them, such as ctrl_1 and ctrl_2."""
    last, first, every = r"\d+(?=\D*$)", r"^(\D*)\d+", r"\d+"
    for swap in (
        lambda n: re.sub(last, "#", n),
        lambda n: re.sub(first, r"\1#", n),
        lambda n: re.sub(every, "#", n),
    ):
        found = {}
        for i, name in names:
            if (stem := swap(name)) != name:
                found.setdefault(stem.casefold(), []).append(i)
        yield list(found.values())


def in_both(contents):
    """Who was measured in more than one of the confirmed groups, and everyone in the list."""
    if not contents or GROUPS not in contents:
        return 0, 0
    header, rows = table(GROUPS, contents[GROUPS])
    if not {"group", "person"} <= set(header):
        return 0, 0
    of, who, found = header.index("group"), header.index("person"), {}
    for row in rows:
        if max(of, who) < len(row) and row[who].strip():
            found.setdefault(row[who].strip(), set()).add(row[of].strip())
    return sum(len(g) > 1 for g in found.values()), len(found)


def swaps(contents):
    """How the confirmed groups can be shuffled: "all", "within" each person, or "" for not at all.

    If people are compared with themselves, samples that change places between people leave few
    complete pairs. Those often point the same way by chance, and a sound test then finds an effect.
    """
    both, everyone = in_both(contents)
    if both < everyone / 2 or not both:
        return "all"
    if both == everyone:
        return "within" if both >= PAIRS else ""
    return "all" if both >= 4 * PAIRS else ""


def swapped(result, contents):
    """Results that depend on which sample is in which group, and the places of the sample columns.

    With a row for each gene, the column names alone may give the groups, such as ctrl_1 to ctrl_5
    and drug_1 to drug_5. There is no outcome column to shuffle then, but whole samples can swap
    places. Only a single file is safe: another one could hold results from an earlier step, which
    stay as they are. The samples are the numbered columns that match the reported group sizes.
    """
    tests = [i for i, e in enumerate(result.estimates) if counted(e) and e.p is not None]
    if not tests or not contents or len(contents) != 1:
        return [], []
    ((name, data),) = contents.items()
    header, rows = table(name, data)
    if together(result, header) or any(c in header for g in result.groups for c in g.where):
        return [], []
    sizes = {g.n for g in result.groups if g.n >= 3}
    numbered = [(i, c) for i, c in enumerate(header) if re.search(r"\d", c)]
    if not sizes or not numbered:
        return [], []
    rows = [r + [""] * (len(header) - len(r)) for r in rows]
    names = [(i, c) for i, c in numbered if measured(r[i] for r in rows)]
    for groups in series(names):
        alike = [places for places in groups if len(places) in sizes]
        if len(alike) < 2:
            # Samples numbered throughout, such as S1 to S12 for two groups of six.
            alike = [p for p in groups if any(len(p) == a + b for a in sizes for b in sizes)]
            alike = alike if len(alike) == 1 else []
        places = sorted(p for group in alike for p in group)
        if places and len(rows) >= 2 * len(places):
            return tests, places
    return [], []


def opened(contents):
    found = {}
    for name, data in contents.items():
        header, rows = table(name, data)
        found[name] = header, list(rows)
    return found


def values_of(tables):
    """The values of each file's first columns, and whether each value is there once."""
    found = {}
    for name, (header, rows) in tables.items():
        columns = {}
        for i, column in enumerate(header[:30]):
            cells = [row[i].strip() for row in rows if i < len(row) and row[i].strip()]
            columns[column] = set(cells), len(set(cells)) == len(cells)
        found[name] = columns
    return found


def sheets(tables, found):
    """Pairs of a sheet and the file whose columns it describes, such as samples and their counts."""
    return {
        (name, other)
        for name, columns in found.items()
        for other, (header, _) in tables.items()
        if other != name
        and any(len(v & set(header)) >= max(4, 0.8 * len(v)) for v, _ in columns.values())
    }


def by_feature(contents):
    """Files with a row for each gene or other feature, as far as a sample sheet shows it."""
    tables = opened(contents) if contents and len(contents) > 1 else {}
    return {other for _, other in sheets(tables, values_of(tables))}


def idle(result, names):
    """Files that no result rests on, such as the gene values of a study asked about its patients."""
    used = {Path(r.file).name for r in result.rows if r.used}
    return set(names) - used if used & set(names) else set()


def linked(tables, unused=()):
    """How to halve files that belong together, so that they still match.

    A sheet that describes the columns of another file, such as the samples of a count table,
    stays whole. Files that share an ID lose the same ones. Other files lose any half of their rows.
    A file that wasn't used stays whole, and a sheet that describes only such a file is the data.
    """
    found = values_of(tables)
    how = {name: {"whole": True} if name in unused else {} for name in tables}
    for name, other in sheets(tables, found):
        if other not in unused:
            how[name]["whole"] = True
    if all(how.values()):
        return {name: {} for name in tables}
    names = [name for name in tables if not how[name]]
    for a, b in combinations(names, 2):
        pairs = [
            (one.casefold() == two.casefold(), len(v & w), one, two)
            for one, (v, once) in found[a].items()
            for two, (w, unique) in found[b].items()
            if (once or unique)
            and len(v & w) >= max(5, 0.8 * min(len(v), len(w)))
            and how[a].get("key", one) == one
            and how[b].get("key", two) == two
        ]
        if pairs:
            _, _, how[a]["key"], how[b]["key"] = max(pairs)
    return how


def repeat_job(run, seconds, plan, result, contents):
    """The program and extra input that test one finished run, or why it can't be tested."""
    if re.search(r"/work\b", run.program):
        return None, "The program uses fixed folders, so it can’t run on a changed copy."
    if any(f.get("mounted") for f in plan["files"]):
        return once_more(run, seconds, plan)
    tables, dates = {}, {}
    for name in [f["name"] for f in plan["files"]]:
        header, rows = table(name, contents[name])
        rows = list(rows if len(plan["files"]) > 1 else islice(rows, 500))
        dates[name] = dated(result, header, rows[:500], run.program)
        tables[name] = header, rows if len(plan["files"]) > 1 else []
    halves = linked(tables, idle(result, tables))
    _, samples = swapped(result, {name: contents[name] for name in tables})
    sets = {name: together(result, header, dates[name]) for name, (header, _) in tables.items()}
    how = swaps(contents)
    if not how:
        sets = dict.fromkeys(tables, [])
    files = [
        dict(
            name=name,
            mark=decoded(name, contents[name])[1],
            shuffle=sets[name],
            visits=visits(sets[name]),
            **(dict(samples=samples) if samples else {}),
            **(dict(within="person") if name == GROUPS and how == "within" else {}),
            **halves[name],
        )
        for name, (header, _) in tables.items()
    ]
    runs = {
        **RUNS,
        "shuffle": RUNS["shuffle"] if samples or any(f["shuffle"] for f in files) else 0,
    }
    spec = dict(
        language=run.language,
        program=run.program,
        files=files,
        runs=runs,
        seconds=SECONDS,
        each=min(SECONDS, max(30, 4 * seconds + 20)),
    )
    beside = methods.attached(run.program) if run.language == "python" else {}
    spec["beside"] = list(beside)
    # Copies share this folder, so programs that use it can't run side by side.
    spec["alone"] = "/tmp" in run.program
    if sum(map(len, contents.values())) > LARGE:
        # Every copy is read into memory, by the check and by the program.
        spec["slots"] = 2
    return RUNNER.read_text(), {"solvio_checks.json": json.dumps(spec).encode(), **beside}


def once_more(run, seconds, plan):
    """Run a program for large files again as it is. No copy of them fits beside the program."""
    beside = methods.attached(run.program) if run.language == "python" else {}
    spec = dict(
        language=run.language,
        program=run.program,
        files=[
            dict(name=f["name"], linked=bool(f.get("mounted")), shuffle=[]) for f in plan["files"]
        ],
        runs=dict(same=1),
        seconds=LONG,
        each=LONG,
        beside=list(beside),
        threads=True,
    )
    if seconds > 0.8 * LONG:
        return None, "The program takes too long to run again."
    return RUNNER.read_text(), {"solvio_checks.json": json.dumps(spec).encode(), **beside}


def same(a, b):
    return a is None and b is None or None not in (a, b) and math.isclose(a, b, rel_tol=1e-9)


def plain(name):
    """A name without the numbers a program may have put in it. A label such as g78 stays."""
    return re.sub(r"(?<![\w.])[-−+]?\d+(?:[.,]\d+)*(?:e[-+]?\d+)?", "#", name)


def matching(estimates, i, wanted):
    """The same estimate from another run. A list of top results can change its order."""
    named = [e for e in estimates if e.name == wanted[i].name]
    if len(named) == 1:
        return named[0]
    if i < len(estimates) and plain(estimates[i].name) == plain(wanted[i].name):
        return estimates[i]
    alike = [e for e in estimates if plain(e.name) == plain(wanted[i].name)]
    return alike[0] if len(alike) == 1 else None


@cache
def most_by_chance(runs, rate, tested=1):
    """The fewest effects among shuffled runs that would point to a fault.

    Chance alone reaches it less than once in a thousand answers, however many estimates are tested
    on the same runs. It also has to be well above the expected rate, because sound approximate
    tests can run slightly over it.
    """
    left, k = 1.0, 0
    while left >= 0.001 / tested:
        left -= math.comb(runs, k) * rate**k * (1 - rate) ** (runs - k)
        k += 1
    return max(k, math.ceil((rate + 0.15) * runs))


def spans(result, contents):
    """The lowest and highest value of each numeric outcome, to tell a level from an effect."""
    found = {}
    for name, data in (contents or {}).items():
        header, rows = table(name, data)
        rows = list(rows)
        for column in {c for e in result.estimates for c in e.shuffle} & set(header):
            at, values = header.index(column), []
            for row in rows:
                try:
                    values.append(float(row[at]))
                except (ValueError, IndexError):
                    continue
            if values and all(map(math.isfinite, values)):
                found[column] = min(values), max(values)
    return found


def typical(e, seen, ranges):
    """Whether an estimate is a typical outcome, such as an intercept, and not an effect."""
    null = e.null or 0
    return any(
        low <= e.value <= high
        and not low <= null <= high
        and all(low <= s.value <= high for s in seen)
        for low, high in (ranges[c] for c in e.shuffle if c in ranges)
    )


def read_repeats(raw, result, contents=None, large=False):
    """Turn the report from the repeat runs into three checks. Large files are only read again."""
    try:
        report = Repeats.model_validate(strict(raw.decode("utf-8")))
    except (ValueError, UnicodeError, RecursionError, ValidationError):
        why = "The repeat runs returned an unreadable report."
        return [untested(name, why) for name in (REPEAT, DEPENDS, SHUFFLE)]
    found = {k: [] for k in RUNS}
    states = {k: [] for k in RUNS}
    for run in report.runs:
        states[run.kind].append(run.state)
        if run.state == "ok":
            found[run.kind].append(
                [matching(run.estimates, i, result.estimates) for i in range(len(result.estimates))]
            )
    if large:
        others = [untested(name, UNCHANGED) for name in (DEPENDS, SHUFFLE)]
        return [repeated(found["same"], result), *others]
    # A column that the program made was never shuffled, so its estimate can't have faded.
    made = not_in_files(result, [], contents) if contents else []
    unused = idle(result, contents or {})
    halves = linked(opened(contents), unused) if contents and len(contents) > 1 else {}
    whole = [name for name, how in halves.items() if how.get("whole") and name not in unused]
    return [
        repeated(found["same"], result),
        depends(
            found["half"], result, whole, lambda: about_one_row(result, opened(contents or {}))
        ),
        no_effect(
            found["shuffle"],
            found["half"],
            len(states["shuffle"]),
            result,
            spans(result, contents),
            made,
            swapped(result, contents)[0],
            0 if swaps(contents) else in_both(contents)[0],
        ),
    ]


def repeated(runs, result):
    if not result.estimates:
        return untested(REPEAT, "This answer has no numbers to repeat.")
    if not runs:
        return untested(REPEAT, "The program couldn’t be repeated in time or in a new folder.")
    problems = []
    for i, e in enumerate(result.estimates):
        for again in (r[i] for r in runs if r[i] and r[i].value is not None):
            width = e.high - e.low if e.low is not None and e.high is not None else 0
            scale = width or abs(e.value)
            parts = [(e.value, again.value, 0.01), (e.low, again.low, 0.02)]
            parts.append((e.high, again.high, 0.02))
            moved = next(
                (
                    (a, b)
                    for a, b, slack in parts
                    if None not in (a, b) and abs(a - b) > slack * scale + 1e-9
                ),
                None,
            )
            if not moved and None not in (e.p, again.p):
                low, high = sorted((e.p, again.p))
                moved = (e.p, again.p) if high - low > 0.005 and high > 1.2 * low else None
            if moved:
                problems.append(
                    f"{e.name}: {number(moved[0])} became {number(moved[1])} when the same "
                    "program ran again. It uses random numbers without a fixed seed."
                )
                break
    if problems:
        return failed(REPEAT, problems)
    times = "once" if len(runs) == 1 else "twice"
    note = f"Solvio ran the program again {times}."
    missing = [e.name for i, e in enumerate(result.estimates) if any(r[i] is None for r in runs)]
    if missing:
        # A list of the top results, cut off between ties, can differ from one server to another.
        note += f" {missing[0]} was not reported every time, so what is listed can vary."
    return passed(REPEAT, note)


P_VALUE = re.compile(r"(?i)(?<![\w-])[pq](?![\w-])|\b[pq][-_ ]?val(?:ue)?s?\b|\bfdr\b")


def at_limit(e):
    """A result that half of the rows can give as well.

    That is a perfect score, such as an agreement of 1, or nothing seen at all, such as none of the
    listed genes in a set. A p-value that was multiplied for the number of tests stops at 1.
    """
    if e.value == 1 and e.p in (None, 1) and P_VALUE.search(e.name):
        return True
    if e.value == 0 and e.p is not None and e.p > 0.999:
        return True
    if e.low is not None:
        return e.low == e.value == e.high and e.value in (0, 1, 100)
    return e.value in (0, 1, 100) and bool(FITTED.search(e.name))


def named_once(tables):
    """Words for a single row, from columns where nearly every row has its own, such as gene names."""
    known = set()
    for header, rows in tables.values():
        for i in range(min(len(header), 30)):
            cells = Counter(row[i].strip().casefold() for row in rows if i < len(row))
            del cells[""]
            if len(cells) >= 0.9 * cells.total():
                known.update(value for value, n in cells.items() if n == 1)
    return {value for value in known if len(value) > 1 and re.search(r"[^\W\d]", value)}


def about_one_row(result, tables):
    """Results that name one row of a file, such as a gene. Other rows needn't change them."""
    known = named_once(tables)
    return {
        i
        for i, e in enumerate(result.estimates)
        if known & {word.strip(".") for word in re.split(r"[\s,;:()“”]+", e.name.casefold())}
    }


def depends(runs, result, whole=(), alone=set):
    """Whether the numbers change with the data.

    whole names the sheets that kept all their rows. alone finds the results about one row. It reads
    the files, so it is called only if a number stayed the same.
    """
    if len(runs) < 2:
        return untested(DEPENDS, "The program didn’t finish on part of the data.")

    def fixed(i, e):
        seen = [r[i] for r in runs]
        return all(
            s and all(same(getattr(e, k), getattr(s, k)) for k in ("value", "low", "high", "p"))
            for s in seen
        )

    # A single number, such as a count of sites or a median, may well stay the same.
    rich = [
        (i, e)
        for i, e in enumerate(result.estimates)
        if (e.p is not None or e.low is not None) and not at_limit(e)
    ]
    stuck = [(i, e) for i, e in rich if fixed(i, e)]
    about = alone() if stuck else ()
    still = [e for i, e in stuck if i not in about]
    rows = [e for i, e in stuck if i in about]
    if rows and len(rows) == len(rich):
        return untested(
            DEPENDS,
            "Each result is about one row of the file, so it stays the same when others are removed.",
        )
    if whole and still and rows and len(stuck) == len(rich):
        return untested(
            DEPENDS,
            f"The results seem to rest on {listed(list(whole))} alone. That file kept all its rows.",
        )
    if whole and still and len(stuck) < len(rich):
        # A comparison of treatment with batch, for example, uses nothing but the sample sheet.
        names = listed([e.name for e in still])
        return passed(
            DEPENDS,
            "The others changed when Solvio removed half of the rows at random. Not tested: "
            f"{names} stayed the same, which is right only if nothing but {listed(list(whole))} "
            "was used. That file kept all its rows.",
        )
    problems = [
        f"{e.name} stayed at {number(e.value)}, with the same interval or p-value, when half of "
        "the rows were removed. It may be typed in, or not computed from the file."
        for e in still
    ]
    single = [
        (i, e)
        for i, e in enumerate(result.estimates)
        if e.p is None and e.low is None and e.value != int(e.value)
    ]
    if not rich and len(single) > 1 and all(fixed(i, e) for i, e in single):
        problems.append(
            "No number changed when half of the rows were removed. They may be typed in."
        )
    if problems:
        return failed(DEPENDS, problems)
    note = "They changed when Solvio removed half of the rows at random."
    if rows:
        names = listed([e.name for e in rows])
        note = (
            "The others changed when Solvio removed half of the rows at random. Not tested: "
            f"{names}. Each is about one row, so removing others doesn’t change it."
        )
    return passed(DEPENDS, note)


def listed(items, most=3):
    """A few items as part of a sentence."""
    if len(items) > most:
        items = [*items[: most - 1], f"{len(items) - most + 1} more"]
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def no_effect(runs, halves, planned, result, ranges, made=(), samples=(), few=0):
    """samples lists the results that were tested by swapping samples between the groups.

    few is the number of people who were compared with themselves, if it is too small to shuffle.
    """
    if samples:
        chosen, made = [(i, result.estimates[i]) for i in samples], ()
    else:
        chosen = [(i, e) for i, e in enumerate(result.estimates) if shuffled(e, result)]
    chosen = [(i, e) for i, e in chosen if all(e is not other for other, _ in made)]
    # A reader could take a check that passed for one of every estimate.
    apart = ""
    if made:
        names = listed(list(dict.fromkeys(f"“{e.name}”" for e, _ in made)))
        columns = listed(list(dict.fromkeys(f"“{c}”" for _, c in made)))
        apart = f" It says nothing about {names}, because the file has no column {columns}."
    if made and not chosen:
        return untested(
            SHUFFLE,
            f"“{made[0][1]}” is not a column of the file, so there was no outcome to shuffle. The "
            "program made that column, or wrote its name another way.",
        )
    if few and chosen:
        return untested(
            SHUFFLE,
            f"Only {few} {'person was' if few == 1 else 'people were'} measured in more than one "
            "group. Shuffling too often gives them their real groups back.",
        )
    if not chosen or not planned:
        return untested(
            SHUFFLE,
            "No outcome could be shuffled. This suits comparisons between groups or variables, "
            "and not one-sample, paired or descriptive results.",
        )
    if chosen and re.search(r"(?i)\bpoisson\b", result.method):
        # Mixing groups with different rates spreads counts out more than the model allows, so
        # even a sound Poisson model finds effects in shuffled copies.
        return untested(SHUFFLE, "Shuffling can’t test a Poisson model.")
    if chosen and re.search(
        r"(?i)\bequivalence\b|\bnon-?inferior|\btost\b|two one-sided", result.method
    ):
        # Groups drawn at random are equivalent, so a sound test still says so.
        return untested(SHUFFLE, "Shuffling can’t test equivalence. Shuffled groups are alike.")
    problems, tested, faded = [], [], 0
    for i, e in chosen:
        if counted(e):
            # In a small study a shuffled copy keeps most labels in place now and then, and strong
            # effects show through. So judge the typical copy, and not whether any gene remains.
            left = sorted(r[i].value if r[i] and r[i].value is not None else 0 for r in runs)
            if len(left) < ENOUGH:
                continue
            middle = left[len(left) // 2]
            if middle > max(2, 0.1 * e.value):
                problems.append(
                    f"{e.name}: copies with a shuffled outcome typically still gave {number(middle)}. "
                    "A sound comparison gives almost none. The program may count rows more than once, "
                    "or its p-values are too small."
                )
            else:
                faded += 1
            continue
        seen = [r[i] for r in runs if r[i] and r[i].value is not None]
        if len(seen) < ENOUGH:
            continue
        if all(same(s.value, e.value) for s in seen) and any(
            h[i] and not same(h[i].value, e.value) for h in halves
        ):
            # A mean or a paired change ignores the order of the rows.
            continue
        if typical(e, seen, ranges):
            continue
        n = len(seen)
        null, level = e.null, (e.level or 95) / 100
        ranged = all(None not in (s.low, s.high) for s in seen)
        # A maximum or a share, such as a Youden index or R², can't fall below its null.
        one_way = null is not None and all((s.value - null) * (e.value - null) > 0 for s in seen)
        if all(s.p is not None for s in seen):
            rate, hits = 0.05, sum(s.p < 0.05 for s in seen)
        elif null is not None and ranged and not one_way:
            rate, hits = round(1 - level, 4), sum(not s.low <= null <= s.high for s in seen)
        elif null is not None and (ranged or null or min(e.value, *(s.value for s in seen)) < 0):
            # There is no usable test. See if an effect at least half as large remains.
            size = (e.value - null) / 2
            left = sum(
                (s.value - null) * size > 0 and abs(s.value - null) >= abs(size) for s in seen
            )
            if size and left >= 0.9 * n:
                problems.append(
                    f"{e.name} was still at least half as strong in {left} of {n} copies with a "
                    "shuffled outcome. The outcome may leak into the prediction."
                )
            else:
                faded += 1
            continue
        else:
            continue
        if not 0 < rate < 0.5:
            continue
        if hits >= most_by_chance(n, rate, len(chosen)):
            problems.append(
                f"{e.name}: {hits} of {n} copies with a shuffled outcome still showed an effect. "
                f"Chance gives about {round(n * rate)}. The program may count rows more than "
                "once, or its p-value or interval is wrong."
            )
        else:
            tested.append((hits, n, round(n * rate)))
    if problems:
        return failed(SHUFFLE, problems)
    if tested:
        hits, n, chance = max(tested)
        which = "" if len(tested) == 1 else f" at most, across {len(tested)} estimates"
        return passed(
            SHUFFLE,
            f"{hits} of {n} shuffled copies showed an effect{which}. Chance gives about {chance}."
            + apart,
        )
    if faded and samples:
        return passed(SHUFFLE, "The effect faded when samples swapped places between the groups.")
    if faded:
        return passed(SHUFFLE, "The effect faded in shuffled copies." + apart)
    if len(runs) < ENOUGH:
        return untested(
            SHUFFLE, f"Only {len(runs)} of {planned} shuffled runs finished. It takes {ENOUGH}."
        )
    return untested(SHUFFLE, "The estimates don’t depend on how the outcome is ordered.")


# A second program

TASK = """

Another analyst has already answered this question. Check that work by writing your own program
without seeing theirs. Choose your own steps from the question and the files. In "estimates", report
each quantity under "report" with exactly the same name, direction and unit, and add nothing else.
Where a definition is given, measure that, on the same scale. To compare many features at once, such
as every gene, use a package made for it and never separate t-tests: DESeq2, edgeR or limma-voom in R
for raw counts, and limma for values on a log scale. It need not be the one a definition names.
Compute every one of them. Leave out a quantity only if it cannot be computed. Draw no figures."""


CONSTANT = {0, 1, 100, 0.01, 0.025, 0.05, 0.1, 0.5, 0.95, 0.975, 0.99}


def definition(text, reported):
    """What an estimate means, without any sentence that gives away a result."""
    kept = []
    for sentence in sentences_of(text or ""):
        found = {m.rstrip(".") for m in re.findall(r"\d[\d,]*\.?\d*(?:e[-+]?\d+)?", sentence, re.I)}
        told = {n: float(n.replace(",", "")) for n in found}
        if not any(
            v not in CONSTANT and (v in reported or re.search(r"[.e]", n, re.I))
            for n, v in told.items()
        ):
            kept.append(sentence)
    return " ".join(kept) or None


def quantities(result):
    """What the second program must report. Names and scales only, never a value."""
    reported = {e.value for e in result.estimates} - {None}
    return [
        {
            k: v
            for k, v in dict(
                name=e.name,
                unit=e.unit,
                level=e.level,
                null=e.null,
                definition=definition(e.how, reported),
            ).items()
            if v is not None
        }
        for e in result.estimates[:20]
    ]


def half_width(e):
    """Half of a 95% interval, taken from the interval or worked back from the p-value."""
    if e.low is not None and e.high is not None:
        return (e.high - e.low) / 2
    if e.p is not None and e.null is not None and 0 <= e.p < 0.9:
        z = NormalDist().inv_cdf(1 - max(e.p, 1e-12) / 2)
        return 1.96 * abs(e.value - e.null) / z
    return 0


# How well a map, a grouping or a model fits. Sound programs differ slightly in how they get there.
INDEX = re.compile(
    r"(?i)\b(silhouette|rand index|trustworthiness|modularity|purity|nearest neighbou?rs)\b"
    r"|\b(permuted|shuffled|agreement (between|when))\b"
)
FITTED = re.compile(
    INDEX.pattern
    + r"|\b(eta|r)([- ]?squared|²)|\bR2\b|\bvariance\b.*\b(explained|linked|held|share)\b"
    r"|\b(share|proportion|fraction|percent(age)?)\b.*\b(variance|linked to|explained by)\b"
)


def close(a, b):
    """Whether two values match, given how uncertain either one is.

    Sound programs can split or resample the data differently, so a difference counts only above
    half of the margin of error. A spread or a standard error from resampling varies most.
    """
    width = max(half_width(a), half_width(b))
    size = max(abs(a.value), abs(b.value))
    if size < 1e-9:
        # Rounding errors stand in for zero, such as a parameter at its limit.
        return True
    if re.search(r"(?i)\b(theta|dispersion)\b", a.name) and min(a.value, b.value) > 1e4:
        # A negative binomial model without extra variation. Its limit is infinity.
        return True
    if width:
        # Fold enrichment depends on a list of genes, which differs a little between sound methods.
        room = 0.35 if re.search(r"(?i)\benrichment\b", a.name) else 0.01
        return abs(a.value - b.value) <= max(0.5 * width, room * size)
    # Indexes and shares of variance have a fixed range, so a small gap near zero means little.
    if FITTED.search(a.name):
        room = 0.05 if INDEX.search(a.name) else 0.02
        room *= 100 if size > 1 or (a.unit or b.unit or "").strip() == "%" else 1
        return abs(a.value - b.value) <= max(room, 0.05 * size)
    loose = re.search(r"(?i)\b(sd|se|standard (deviation|error)|variance|spread)\b", a.name)
    return abs(a.value - b.value) <= (0.35 if loose else 0.05) * size


def described(e):
    text = number(e.value)
    if e.low is not None and e.high is not None:
        text += f" ({number(e.low)} to {number(e.high)})"
    elif e.p is not None:
        text += f" (p = {e.p:.3g})"
    return text


STATISTIC = re.compile(r"\b[UWFtz]\b|(?i:\bstatistic\b|\btests?\b|\bchi\b|χ)")
# These name an effect even when they also name the test, as in "Mean difference (Welch t test)".
EFFECT = re.compile(
    r"(?i)\b(minus|differences?|means?|medians?|change|slope|coefficient|auc|accuracy|risk)\b"
    r"|\b(odds|hazard|rate) ratio\b"
)


# A p-value says nothing about how far a number of clusters may be off.
CLUSTERS = re.compile(r"(?i)\bnumber of (clusters|groups|populations|components)\b")


# How many events there are for each column of a model, and how many resampling runs were usable.
PER_COLUMN = re.compile(
    r"(?i)\bEPV\b|\b(events?|deaths?|cases?) per ((adjust\w*|model|fitted|estimated|candidate|slope|regression) )?"
    r"(columns?|parameters?|variables?|predictors?|covariates?|coefficients?|slopes?|degrees? of freedom"
    r"|(?<=model )terms?|(?<=regression )terms?)\b"
)
RESAMPLED = re.compile(r"(?i)\b(bootstrap\w*|resampl\w*|permutations?)\b")
RUNS_KEPT = re.compile(
    r"(?i)\b(attempts|attempted|usable|unusable|successful|failed|failures|rejected|omitted|excluded|used)\b"
)


def about_the_method(e):
    """Whether a number describes how the analysis was set up or run, and not what the data show.

    Sound programs count these differently. One counts a grouping with four levels as one column of
    a model and the other as three. Numbers of rows, people or events do come from the data.
    """
    if e.shuffle or not (e.p is e.low is e.high is None):
        return False
    runs = RESAMPLED.search(e.name) and RUNS_KEPT.search(e.name) and e.value == int(e.value)
    return bool(PER_COLUMN.search(e.name) or runs)


def unlike(a, b):
    """Whether two probabilities would be read differently. 0.0003 and 0.0004 would not."""
    low, high = sorted((a, b))
    return low < 0.05 <= high and high > 5 * low


def clash(a, b, whole=0):
    """How two estimates of one quantity disagree, or an empty string.

    whole is the size of the larger number that a count is a part of.
    """
    if CLUSTERS.search(a.name) and a.value == int(a.value):
        return "" if a.value == b.value else "different values"
    if counted(a):
        # Sound methods draw the line in slightly different places.
        gap = abs(a.value - b.value)
        return "different values" if gap > max(5, 0.4 * max(a.value, b.value, whole)) else ""
    if re.search(r"(?i)\bp[- ]?values?\b", a.name):
        # One program may give the p-value itself and the other the statistic it belongs to.
        a, b = (e.p if e.p is not None else e.value for e in (a, b))
        return "different p-values" if unlike(a, b) else ""
    if re.search(r"(?i)\bprobability\b", a.name) and 0 <= a.value <= 1:
        tails = [min(e.value, 1 - e.value) for e in (a, b)]
        far = abs(a.value - b.value) > 0.1
        return "different probabilities" if far or unlike(*tails) else ""
    # A test statistic can have either sign or be counted from either group, so compare p-values.
    statistic = STATISTIC.search(a.name) and not EFFECT.search(a.name)
    if statistic and None in (a.p, b.p):
        if re.search(r"\b[UW]\b|(?i:\brank\b)", a.name):
            return ""
        a, b = (e.model_copy(update=dict(value=abs(e.value))) for e in (a, b))
        return "" if close(a, b) else "different values"
    if not statistic:
        scaled = [b.model_copy(update={k: getattr(b, k) * s for k in ("value", "low", "high")
                  if getattr(b, k) is not None}) for s in (1, 100, 0.01)]  # fmt: skip
        b = next((s for s in scaled if close(a, s)), b)
        if not close(a, b):
            flipped = b.model_copy(update=dict(value=-b.value, low=None, high=None))
            return "opposite signs" if a.value and close(a, flipped) else "different values"
        widths = [e.high - e.low for e in (a, b) if None not in (e.low, e.high)]
        if len(widths) == 2 and max(widths) > 2 * min(widths) + 1e-12:
            return "very different intervals"
    if None not in (a.p, b.p) and unlike(a.p, b.p):
        return "different p-values"
    return ""


def steady(pairs):
    """Whether the two programs agree on single results, at least three, such as the change of a gene."""
    single = [p for p in pairs if p[1] and not counted(p[0]) and not about_the_method(p[0])]
    return len(single) >= 3 and not any(clash(*p) for p in single)


def near_the_line(a, b):
    """Whether two numbers of features could differ only because many lie close to the cut-off."""
    if not counted(a) or CLUSTERS.search(a.name) or None not in (a.p, b.p) and unlike(a.p, b.p):
        return False
    return max(a.value, b.value) <= 3 * min(a.value, b.value)


def key(name):
    return " ".join(re.findall(r"[^\W_]+|[<>=%]", name.casefold()))


def shifted(a, b):
    """Whether a value moved by more than rounding would explain."""
    return b is not None and abs(a.value - b.value) > 0.01 * max(abs(a.value), abs(b.value))


def apart(a, b):
    """Whether two close values differ enough for a reader to notice."""
    return shifted(a, b) and abs(a.value - b.value) > 0.1 * half_width(a)


def counterparts(first, second):
    """The second program's estimate for each one of the first, or None.

    Estimates of two models can share a name. They are matched in order, and left out if the two
    programs don't report equally many, because a wrong pair looks like a disagreement.
    """
    mine, theirs = {}, {}
    for estimates, found in ((first, mine), (second, theirs)):
        for e in estimates:
            found.setdefault(key(e.name), []).append(e)
    taken, pairs = Counter(), []
    for e in first:
        name = key(e.name)
        others = theirs.get(name, [])
        if len({o.value for o in others}) == 1 == len(mine[name]):
            others = others[:1]
        pairs.append(others[taken[name]] if len(others) == len(mine[name]) else None)
        taken[name] += 1
    return pairs


def compare(first, second, features=(), confirmed=None):
    """Compare the two programs. Return the check and a table for the result.

    features names the files whose rows are genes or the like, which programs filter differently.
    confirmed names the file with the samples that the researcher confirmed, and the samples table
    that it was made from.
    """
    # The second program was asked for the first twenty.
    asked = first.estimates[:20]
    pairs = list(zip(asked, counterparts(asked, second.estimates), strict=True))
    # Such a number can only be set aside if there is a result to compare.
    aside = {id(e) for e, other in pairs if other and about_the_method(e)}
    if not any(other and id(e) not in aside for e, other in pairs):
        aside = set()
    rows, problems, counts, lines = [], [], [], []
    # The last number of features, such as the genes that differ. Those that rise and those that fall
    # come after it and are parts of it.
    whole, loose, agree = None, False, steady(pairs)
    for e, other in pairs:
        row = dict(name=e.name, first=described(e), second=described(other) if other else "")
        rows.append(row)
        if not other:
            continue
        part = whole and counted(e) and e.p is None
        part = part and e.value <= whole[0].value and other.value <= whole[1].value
        row["differs"] = clash(e, other, max(w.value for w in whole) if part else 0)
        near = agree and near_the_line(e, other) or part and loose
        if counted(e) and e.p is not None:
            whole, loose = (e, other), bool(row["differs"] and near)
        if row["differs"] and id(e) in aside:
            row["differs"] = "counted differently"
            counts.append(e.name)
        elif row["differs"] and near:
            row["differs"] = "counted differently"
            lines.append(f"{e.name} ({number(e.value)} and {number(other.value)})")
        elif row["differs"]:
            problems.append(
                f"{e.name}: this program gives {row['first']}. A second program gives "
                f"{row['second']}."
            )
        elif apart(e, other):
            row["differs"] = "slightly different"
    compared = sum("differs" in r for r in rows)
    near = sum(r.get("differs") == "slightly different" for r in rows)
    if not compared:
        return untested(SECOND, "It reported none of the same quantities."), []
    notes = [f"{compared} of {len(first.estimates)} estimates compared."]
    if near:
        notes.append(f"{near} differ{'s' if near == 1 else ''} slightly. See the table below.")
    if counts:
        this, it = ("this", "It describes") if len(counts) == 1 else ("these", "They describe")
        notes.append(
            f"The programs count {this} differently: {listed(counts)}. {it} how the analysis was done,"
            " not what the data show."
        )
    if lines:
        notes.append(
            f"The programs draw the line in different places: {listed(lines)}. They agree on the "
            "single results, so treat those close to the cut-off with care."
        )
    used = {r.file.rsplit("/", 1)[-1]: r.used for r in second.rows}
    # Two programs that keep different rows disagree about the data, even if the results are near.
    moved = [p for p in pairs if p[1] and apart(*p) and not counted(p[0]) and id(p[0]) not in aside]
    mine = {r.file.rsplit("/", 1)[-1]: r.used for r in first.rows}
    chosen, table = confirmed or ("", "")
    # Both took the confirmed samples. Whether they also opened the table behind them says nothing.
    same = chosen in mine and mine[chosen] == used.get(chosen)
    for r in first.rows:
        name = r.file.rsplit("/", 1)[-1]
        if used.get(name, r.used) == r.used or same and name == table:
            continue
        note = f"This program used {r.used:,} rows of {name} and a second program {used[name]:,}."
        if moved and not problems and name not in features:
            e, other = moved[0]
            problems.append(f"{note} {e.name} is {described(e)} here and {described(other)} there.")
        else:
            notes.append(note)
    note = " ".join(notes)
    return (failed(SECOND, problems, note) if problems else passed(SECOND, note)), rows


# A saved method


def planted(expected, result):
    """Compare a program's result with the answer that was built into made-up data.

    Return a table for the reviewer and what went wrong.
    """
    rows, problems, clear = [], [], False
    for item in expected:
        named = [e for e in result.estimates if key(e.name) == key(item["name"])]
        if len(named) != 1:
            problems.append(f"The program reported no single estimate named “{item['name']}”.")
            continue
        (e,), value = named, item["value"]
        width = half_width(e)
        # Twice the margin of error, so that chance alone almost never fails a sound program.
        # Without a margin, look for a wrong sign, scale or label and allow for noise.
        room = max(2 * width, 1e-9) if width else 0.25 * abs(value) or 1e-6
        rows.append(dict(name=e.name, planted=number(value), found=described(e)))
        if abs(e.value - value) > room:
            problems.append(
                f"{e.name}: {number(value)} was planted and the program found {described(e)}."
            )
        clear = clear or (width < abs(value) / 2 if e.null is None else abs(value - e.null) > width)
    if rows and not problems and not clear:
        problems.append(
            "Every planted effect is too uncertain to test the program. Plant a clearer one."
        )
    return rows, problems


def repeats_example(example, result):
    """Whether a method still gives the numbers that its reviewer saw."""
    if not result or result.status != "answered":
        return failed(EXAMPLE, ["The method gave no result for its own example here."])
    wanted = [Numbers.model_validate(e) for e in example["result"]["estimates"]]
    problems, near = [], False
    for i, e in enumerate(wanted):
        other = matching(result.estimates, i, wanted)
        if not other or not math.isclose(other.value, e.value, rel_tol=1e-6, abs_tol=1e-12):
            if other and close(e, other):
                near = True
                continue
            found = number(other.value) if other else "nothing"
            problems.append(f"{e.name}: {number(e.value)} when reviewed, {found} here.")
    if problems:
        return failed(EXAMPLE, problems)
    return passed(EXAMPLE, "Some numbers differ slightly from the review." if near else "")


# A built-in method


class Reference(BaseModel):
    """The closest built-in result, calculated in the researcher's browser."""

    model_config = {"extra": "forbid"}
    method: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    missing: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=12
    )
    value: Number
    low: Number | None = None
    high: Number | None = None
    p: Annotated[float, Field(ge=0, le=1)] | None = None
    null: Number | None = None


def order(name):
    """Which group is subtracted from which, if the name says so."""
    found = re.search(r"([^\s,(:]+) (?:minus|−|–|-) ([^\s,):]+)", name.casefold())
    return found and found.groups()


def compare_built_in(reference, result):
    ref = Reference.model_validate(reference)
    left = ", ".join(f"“{part}”" for part in ref.missing)
    about = (
        f"{ref.method}{f', which leaves out {left}' if left else ''} · {ref.name} {described(ref)}."
    )
    size = ref.model_copy(update=dict(value=abs(ref.value)))
    match = None
    for e in result.estimates:
        if not close(size, e.model_copy(update=dict(value=abs(e.value)))):
            continue
        match = match or e
        mine, theirs = order(e.name), order(ref.name)
        if not mine or not theirs or set(mine) != set(theirs):
            continue
        match = e
        if (e.value * ref.value < 0) == (mine == theirs) and not close(
            size, e.model_copy(update=dict(value=0.0))
        ):
            return failed(
                BUILT_IN,
                [f"{e.name} is {number(e.value)}, but {ref.name} is {number(ref.value)}."],
                about,
            )
        break
    if match:
        return passed(BUILT_IN, f"{about} The program gives {described(match)}.")
    return untested(
        BUILT_IN,
        about + " No estimate here is close to it. The two may answer different questions.",
    )
