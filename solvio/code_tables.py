"""Compare the tables that two programs built from the same files, row by row.

A wrong join often has the right number of rows. Both tables come from programs that a model wrote,
so nothing in them is trusted, and only a few short entries are quoted.
"""

import csv
import json
import re
from collections import Counter
from functools import cache
from itertools import combinations
from math import floor, isfinite, log10, prod

from .code_checks import definition, failed, key, passed, untested
from .code_contract import MISSING, Unreadable, numeral, table

MATCHES = "The table matches a second program’s, row by row"
TASK = """

The question also asks for a table, and yours will be compared with theirs row by row. Save it as
out/{name}, a CSV with one header row and exactly these columns, whatever you call them inside the
program: {columns}.{rows}
Keep IDs, labels and units as the files spell them unless the question says otherwise. Write dates as
YYYY-MM-DD, leave blanks empty and don't round. List the table in files."""

# Columns that name what a row is about, and those that tell apart several rows about it.
IDENTIFIES = re.compile(
    r"\b(ids?|identifiers?|subjects?|patients?|participants?|persons?|people|samples?|specimens?"
    r"|animals?|mouse|mice|donors?|cases?|barcodes?|accessions?|records?|genes?|symbols?|names?|keys?"
    r"|codes?|uid|mrn|plots?|tubes?|wells?|units?|households?|family|families|strains?|compounds?)\b"
)
SEPARATES = re.compile(
    r"\b(visits?|times?|timepoints?|days?|weeks?|months?|years?|dates?|hours?|cycles?|rounds?|doses?"
    r"|genes?|markers?|analytes?|tests?|assays?|cytokines?|sites?|tissues?|arms?|replicates?|reps?"
    r"|batch(es)?|plates?|wells?)\b"
)
# Trying more sets of columns takes longer than it is worth.
TRIED = 60
SHOWN = 40
# An ID with more than ten rows doesn’t say enough about which row is which.
LEAST = 0.1
# A column with more labels than this holds names or remarks.
LABELS = 20


def words(name):
    """A column name as words, so that patientID and patient_id both name a patient."""
    return re.sub(r"[\W_\d]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)).casefold()


def cleaned(cells):
    """The entries of a column without differences that carry no meaning."""
    found = []
    for cell in cells:
        cell = " ".join(cell.split())
        low = cell.casefold()
        if low in MISSING or low in ("nat", "<na>"):
            cell = ""
        elif low in ("true", "false"):
            cell = low
        elif re.match(r"\d{4}-\d\d-\d\d[T ]", cell):
            cell = re.sub(r"[T ]00:00(:00(\.0+)?)?(Z|[+-]00:?00)?$", "", cell)
        found.append(cell)
    others = [c for c in found if c and c.casefold() != "none"]
    if others and all(numeral(c) for c in others):
        # Among numbers, “none” is a blank. Among words it names a group.
        found = ["" if c.casefold() == "none" else c for c in found]
    return found


def value(cell):
    if not numeral(cell):
        return None
    number = float(cell)
    return number if isfinite(number) else None


def places(cells):
    """The most decimal places that a column's numbers have."""
    most = 0
    for cell in cells:
        if numeral(cell):
            digits, _, power = cell.lower().partition("e")
            most = max(most, len(digits.partition(".")[2].rstrip("0")) - int(power or 0))
    return most


def room(a, b):
    """How far apart two numbers may be when one program rounded and the other didn't."""
    least, most = sorted((places(a), places(b)))
    if least < most:
        return 0.505 * 10.0**-least
    return 1.01 * 10.0**-least if least >= 3 else 0


def digits(cells):
    """The most significant digits that a column's numbers have."""
    held = [c.lower().partition("e")[0] for c in cells if numeral(c)]
    return max((len(re.sub(r"\D", "", c).lstrip("0")) for c in held), default=0)


def share(a, b):
    """The same as room, for a program that keeps a number of digits, such as 13.1291 and 5.12346."""
    least, most = sorted((digits(a), digits(b)))
    return 5.05 * 10.0**-least if 4 <= least < most else 1e-6


def alike(a, b, slack, part):
    if a == b:
        return True
    x, y = value(a), value(b)
    if x is None or y is None:
        return False
    size = max(abs(x), abs(y))
    # Half of the last digit that is kept, for a number of this size.
    kept = part * 10.0 ** floor(log10(size)) if part > 1e-6 and size else part * size
    return abs(x - y) <= max(slack, kept)


def recoded(pairs):
    """Whether two columns only use other labels, such as M and Male or 0 and placebo.

    The same labels in swapped places are a mistake, and so are two sets of numbers.
    """
    if any(bool(a) != bool(b) for a, b in pairs):
        return False
    pairs = [(a, b) for a, b in pairs if a]
    links = set(pairs)
    left, right = {a for a, _ in links}, {b for _, b in links}
    if not 2 <= len(links) == len(left) == len(right) or 2 * len(links) > len(pairs):
        return False
    if all(numeral(c) for c in left | right):
        return False
    return not any(a != b and (a in right or b in left) for a, b in links)


def in_files(labels, contents):
    """The labels that some input file holds, as an entry or a column name."""
    found = set()
    for name, data in contents.items():
        header, rows = table(name, data)
        found |= labels & {*header}
        for row in rows:
            found |= labels.intersection(cell.strip() for cell in row)
        if found == labels:
            break
    return found


def renamed(pairs, contents):
    """Pairs of labels that differ only because each program made up its own.

    A label counts as made up if no file holds it. It has to stand for the same label of the other
    table throughout. A label that both programs use has the same meaning in both, so a responder in
    one table and a non-responder in the other still differ.
    """
    if not contents:
        return set()
    seen = Counter(pairs)
    left, right = {a for a, _ in seen}, {b for _, b in seen}
    if max(len(left), len(right)) > LABELS:
        return set()
    # The usual partner of each label, from either side.
    there, here = {}, {}
    for (a, b), _ in seen.most_common():
        there.setdefault(a, b)
        here.setdefault(b, a)
    unlike = {
        (a, b)
        for a, b in seen
        if a and b and not numeral(a) and not numeral(b)
        and (a not in right and there[a] == b or b not in left and here[b] == a)
    }  # fmt: skip
    known = in_files({label for pair in unlike for label in pair}, contents)
    return {pair for pair in unlike if not known.intersection(pair)}


def normal(cell):
    """An entry as part of a key. 7, 7.0 and 007 stay apart from 07-A."""
    number = value(cell)
    return cell if number is None else f"{number:.12g}"


def loosely(cell):
    """An entry as part of a key when programs spell it in different ways, such as S-01 and s1."""
    return re.sub(r"(?<!\d)0+(?=\d)", "", re.sub(r"[\W_]+", "", cell.casefold()))


class Table:
    def __init__(self, name, data):
        header, rows = table(name, data)
        rows = list(rows)
        self.size = len(rows)
        self.columns = {}
        for i, label in enumerate(header):
            # Row numbers that R and pandas write have no name.
            if label and not re.fullmatch(r"Unnamed: \d+", label):
                cells = [row[i] if i < len(row) else "" for row in rows]
                self.columns.setdefault(key(label) or label, (label, cells))

    def cells(self, column):
        label, cells = self.columns[column]
        return cells


def groups(columns):
    """Row numbers by key."""
    found = {}
    for i, row in enumerate(zip(*columns, strict=True)):
        found.setdefault(row, []).append(i)
    return found


def candidates(labels, mine, theirs):
    """Sets of columns that could tell which row is which, the most likely first.

    Say with each whether it leans on a number that looks like a measurement.
    """
    able = []
    for at, column in enumerate(labels):
        cells = mine[column]
        held = [c for c in cells if c]
        if len(held) < len(cells) / 2 or places(held) > 0:
            continue
        spread = min(len(set(cells)), len(set(theirs[column])))
        # Text is a better guide than a count that happens to differ in every row.
        kind = 0 if SEPARATES.search(words(labels[column])) else 1 + all(map(numeral, held))
        names = bool(IDENTIFIES.search(words(labels[column])))
        able.append((not names, kind, at, column, spread))
    able = sorted(able)[:14]
    sets = [c for n in (1, 2, 3) for c in combinations(able, n)]

    def rank(chosen):
        # An ID alone, then with a visit or the like. Anything without an ID comes after that.
        kinds, places = [c[1] for c in chosen[1:]], [c[2] for c in chosen]
        return measured(chosen), chosen[0][0], len(chosen), kinds, places

    def measured(chosen):
        return any(unnamed and kind == 2 for unnamed, kind, *_ in chosen)

    fewest = LEAST * min(len(next(iter(mine.values()))), len(next(iter(theirs.values()))))
    likely = [c for c in sets if prod(one[4] for one in c) >= fewest]
    return [([one[3] for one in c], measured(c)) for c in sorted(likely, key=rank)[:TRIED]]


def line_up(labels, mine, theirs, sizes):
    """Find the columns that identify a row, and the rows of both tables by that key.

    Without a key that is there once, take the ID that leaves the fewest rows in a group, such as two
    measurements of a patient at one visit.
    """
    nearest = None

    @cache
    def keys(side, column, spelled):
        return [spelled(c) for c in (mine, theirs)[side][column]]

    # A large table without a key would otherwise take minutes.
    tried = min(TRIED, max(6, 2_000_000 // max(*sizes, 1)))
    for chosen, measured in candidates(labels, mine, theirs)[:tried]:
        if measured and nearest:
            break
        for spelled in (normal, loosely):
            a, b = (groups([keys(side, c, spelled) for c in chosen]) for side in (0, 1))
            if len(a.keys() & b.keys()) < 0.5 * min(len(a), len(b)):
                continue
            if len(a) == sizes[0] or len(b) == sizes[1]:
                return chosen, a, b
            named = any(IDENTIFIES.search(words(labels[c])) for c in chosen)
            most = len(nearest[1]) if nearest else LEAST * sizes[0]
            if named and len(a) > most:
                nearest = chosen, a, b
    return nearest


def ordered(rows, cells, rest):
    """The rows of one group in an order that both tables share."""
    if len(rows) == 1:
        return rows

    def rank(row):
        found = [(value(cells[c][row]), cells[c][row]) for c in rest]
        return [(v is None, v or 0, "" if v is not None else text) for v, text in found]

    return sorted(rows, key=rank)


def quoted(cell):
    if not cell:
        return "blank"
    return cell if len(cell) <= SHOWN else cell[: SHOWN - 1] + "…"


def counted(n, thing):
    return f"{n:,} {thing}{'s' * (n != 1)}"


def compare(name, first, second, contents=None):
    """Compare two versions of a table built from these files. Return the check for the result."""
    try:
        ours, other = Table(name, first), Table(name, second)
    except (Unreadable, csv.Error):
        return untested(MATCHES, "One of the tables couldn’t be read.")
    shared = [c for c in ours.columns if c in other.columns]
    absent = [ours.columns[c][0] for c in ours.columns if c not in other.columns]
    if not shared:
        return untested(MATCHES, "The second program’s table has none of the same columns.")
    labels = {c: ours.columns[c][0] for c in shared}
    mine = {c: cleaned(ours.cells(c)) for c in shared}
    theirs = {c: cleaned(other.cells(c)) for c in shared}
    problems = []
    if ours.size != other.size:
        problems.append(
            f"{name} has {counted(ours.size, 'row')} here and {other.size:,} in a second "
            "program’s table."
        )
    found = line_up(labels, mine, theirs, (ours.size, other.size))
    if found:
        chosen, a, b = found
        how = ", matched by " + " and ".join(labels[c] for c in chosen)
        more, notes, compared = by_row(labels, mine, theirs, chosen, a, b, contents)
    else:
        how = ", in any order because no column tells the rows apart"
        more, notes, compared = in_any_order(labels, mine, theirs), [], min(ours.size, other.size)
    problems += more
    if absent:
        listed = ", ".join(quoted(c) for c in absent[:5]) + (", …" if len(absent) > 5 else "")
        notes.append(f"Not compared, because the second table doesn’t have them: {listed}.")
    note = f"{counted(compared, 'row')} and {counted(len(shared), 'column')} compared{how}."
    note = " ".join([note, *notes])
    return failed(MATCHES, problems, note) if problems else passed(MATCHES, note)


def by_row(labels, mine, theirs, chosen, a, b, contents):
    def which(row, cells):
        return " and ".join(f"{labels[c]} {quoted(cells[c][row])}" for c in chosen)

    problems, notes = [], []
    for here, there, cells, where in ((a, b, mine, "here"), (b, a, theirs, "in the second table")):
        only = [rows[0] for k, rows in here.items() if k not in there]
        if only:
            some = "; ".join(which(r, cells) for r in only[:3])
            problems.append(
                f"{counted(len(only), 'row')} {'are' if len(only) > 1 else 'is'} only {where}: "
                f"{some}{'; …' if len(only) > 3 else '.'}"
            )
    both = [k for k in a if k in b]
    uneven = [k for k in both if len(a[k]) != len(b[k])]
    if uneven:
        k = uneven[0]
        more = f" The same goes for {len(uneven) - 1:,} more." if len(uneven) > 1 else ""
        problems.append(
            f"{which(a[k][0], mine)} has {counted(len(a[k]), 'row')} here and "
            f"{len(b[k]):,} in the second table.{more}"
        )
    rest = [c for c in labels if c not in chosen]
    # Numbers first. They tell two rows of a group apart when labels are spelled differently.
    rest.sort(key=lambda c: not any(map(numeral, mine[c])))
    pairs = [
        pair
        for k in both
        if len(a[k]) == len(b[k])
        for pair in zip(ordered(a[k], mine, rest), ordered(b[k], theirs, rest), strict=True)
    ]
    differ = []
    for c in labels:
        cells = [(mine[c][i], theirs[c][j]) for i, j in pairs]
        slack, part = room(mine[c], theirs[c]), share(mine[c], theirs[c])
        off = [n for n, (x, y) in enumerate(cells) if not alike(x, y, slack, part)]
        if not off:
            continue
        if c in chosen or recoded(cells):
            links = [cells[off[0]]] if c in chosen else sorted({cells[n] for n in off})
            off = []
        else:
            links = sorted(renamed(cells, contents))
            off = [n for n in off if cells[n] not in links]
        if links:
            # The reader can see here if two groups also changed places.
            some = ", ".join(f"{quoted(x)} here is {quoted(y)} there" for x, y in links[:4])
            notes.append(f"{labels[c]} is written differently: {some}{', …' * (len(links) > 4)}.")
        if off:
            differ.append((len(off), c, off[0], cells[off[0]]))
    differ.sort(key=lambda d: -d[0])
    for n, c, at, (x, y) in differ[:3]:
        problems.append(
            f"{labels[c]} differs in {n:,} of {counted(len(pairs), 'row')}. For "
            f"{which(pairs[at][0], mine)} it is {quoted(x)} here and {quoted(y)} in the second table."
        )
    if len(differ) > 3:
        rest = ", ".join(quoted(labels[c]) for _, c, _, _ in differ[3:8])
        problems.append(f"Also different: {rest}{', …' if len(differ) > 8 else '.'}")
    return problems, notes, len(pairs)


def in_any_order(labels, mine, theirs):
    """Count rows of either table that the other one doesn't have."""
    left, right = [], []
    for c in labels:
        kept = min(places(mine[c]), places(theirs[c]), 6)
        for cells, into in ((mine[c], left), (theirs[c], right)):
            numbers = [(value(x), x) for x in cells]
            into.append([x if v is None else f"{round(v, kept) + 0.0:.9g}" for v, x in numbers])
    a, b = (Counter(zip(*side, strict=True)) for side in (left, right))
    here, there = (a - b).total(), (b - a).total()
    if not here and not there:
        return []
    problems = []
    for c in labels:
        # A column that went wrong as a whole can be why no row has an equal.
        x, y = (next(filter(None, cells[c]), "") for cells in (mine, theirs))
        if {*map(loosely, mine[c])}.isdisjoint(map(loosely, theirs[c])) and not numeral(x):
            problems.append(
                f"No entry of {labels[c]} is in both tables, such as {quoted(x)} here and "
                f"{quoted(y)} in the second table."
            )
    return problems[:3] + [
        f"{counted(here, 'row')} here {'have' if here != 1 else 'has'} no equal in the second table, "
        f"and {counted(there, 'row')} there {'have' if there != 1 else 'has'} none here."
    ]


def asked(name, data, caption, reported):
    """What the second program is told about the table. Its columns, and never an entry or a count."""
    header, _ = table(name, data)
    named = [label for label in header if label and not re.fullmatch(r"Unnamed: \d+", label)]
    columns = json.dumps(named[:60], ensure_ascii=False)
    if len(named) > 60:
        columns += f" and {len(named) - 60:,} more, which the question describes"
    about = definition(caption, reported)
    return TASK.format(name=name, columns=columns, rows=f" About its rows: {about}" * bool(about))


KEYS = "Compare how each file spells the keys before you join, and check how you cut them."


def lacking(name, first, second):
    """What keeps the second table from being compared, for one correction."""
    if second is None:
        return [f"out/{name} was not written. Save the table that the question asks for."]
    try:
        ours, other = Table(name, first), Table(name, second)
    except (Unreadable, csv.Error) as exc:
        return [f"out/{name} can’t be read: {exc}"]
    if ours.size and not other.size:
        return [f"out/{name} has no rows. {KEYS}"]
    absent = [label for c, (label, _) in ours.columns.items() if c not in other.columns]
    if absent:
        return [f"out/{name} has no column named " + ", ".join(absent[:20]) + "."]
    # A join that found no partner leaves a column blank. That is a fault of this program alone.
    held = {c: any(cleaned(cells)) for c, (_, cells) in ours.columns.items()}
    blank = [c for c, there in held.items() if there and not any(cleaned(other.cells(c)))]
    if blank:
        listed = ", ".join(ours.columns[c][0] for c in blank[:20])
        return [f"In out/{name}, every row is blank in {listed}. {KEYS}"]
    return []
