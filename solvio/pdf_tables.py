"""Rebuild the tables of a PDF from the places of their words and the thin lines around them.

A PDF doesn't say what is a cell. The lines of a table show its rows and columns if there are any.
Without lines, columns come from the gaps between words, and rows from the distance between lines.
A row that could be read in two ways is marked, so that the reader checks it on the page.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import pairwise
from statistics import median

# A gap wider than this part of the letter size starts another cell.
GAP = 0.55
NUMERIC = re.compile(r"[<>≤≥=~≈−–+\-±(\[*†‡§ ]*\d")
MARKED = re.compile(
    r"(?:[*†‡§¶‖#ᵃ-ᵛʰʲʳʷʸˡˢˣᶜᶠᶻⁱ¹²³⁴⁵⁶⁷⁸⁹]|[a-z]\s?(?=[A-Z])|notes?\b|abbreviations?\b|sources?\b|values? |data "
    r"(?:are|is|were)|n\s?=|[A-Z][A-Za-z0-9/-]{1,9}\s?[,:=]\s?[a-z]|https?:)",
    re.I,
)


@dataclass
class Line:
    """The cells of one printed line."""

    y: float
    pieces: list


@dataclass
class Cell:
    """Words in a table, the columns that they cover and how many rows."""

    first: int
    last: int
    pieces: list = field(default_factory=list)
    rows: int = 1


def split(piece, cuts=(), gap=GAP):
    """A piece as its cells. Cuts are the known borders of columns."""
    groups = [[piece.parts[0]]]
    for part in piece.parts[1:]:
        before = groups[-1][-1]
        space = part[1] - before[2]
        border = any(before[2] - 1 <= x <= part[1] + 1 for x in cuts)
        if space > gap * piece.size or border and space > 0.05 * piece.size:
            groups.append([part])
        else:
            groups[-1].append(part)
    if len(groups) == 1:
        return [piece]
    return [piece.part(group) for group in groups]


def together(pieces):
    """Titles again as one piece if the border of a column below them runs through their words."""
    found = []
    for piece in pieces:
        if found and piece.x0 - found[-1].x1 <= 0.45 * piece.size:
            found[-1] = found[-1].part([*found[-1].parts, *piece.parts])
        else:
            found.append(piece)
    return found


def lines_of(pieces):
    """Pieces that stand at the same height, from top to bottom."""
    found = []
    for piece in sorted(pieces, key=lambda p: (p.y, p.x0)):
        if found and abs(found[-1].y - piece.y) <= 0.3 * piece.size:
            found[-1].pieces.append(piece)
        else:
            found.append(Line(piece.y, [piece]))
    for line in found:
        line.pieces.sort(key=lambda p: p.x0)
    return found


def above(title, pieces):
    """Where the column titles start in lines above the first printed line, after the title.

    Some journals print the first line of a table below its column titles.
    """
    starts = [p.x0 for p in pieces]
    for i, line in enumerate(title[1:], 1):
        apart = [
            b
            for a, b in pairwise(line.pieces)
            if b.x0 - a.x1 > b.size and sum(abs(x - b.x0) <= 3 for x in starts) >= 2
        ]
        if len(apart) >= min(2, len(line.pieces) - 1) > 0:
            return i
    return len(title)


# Printed lines


def joined(lines):
    """Horizontal lines at one height as one: [y, covered parts]."""
    levels = []
    for x0, y0, x1, y1 in sorted(
        (r for r in lines if r[2] - r[0] >= r[3] - r[1]), key=lambda r: r[1]
    ):
        y = (y0 + y1) / 2
        if levels and y - levels[-1][0] <= 1.6:
            levels[-1][1].append((x0, x1))
        else:
            levels.append([y, [(x0, x1)]])
    for level in levels:
        parts = []
        for x0, x1 in sorted(level[1]):
            if parts and x0 <= parts[-1][1] + 1.5:
                parts[-1][1] = max(parts[-1][1], x1)
            else:
                parts.append([x0, x1])
        level.append(level[1])
        level[1] = parts
    return levels


def covered(level):
    return sum(b - a for a, b in level[1])


def borders(levels, lines, left, right):
    """Where columns meet, from pieces of horizontal lines and from vertical lines."""
    count = Counter()
    for level in levels:
        if covered(level) < 0.3 * (right - left):
            continue  # Probably the line under a link.
        ends = {round(x) for part in level[2] for x in part}
        for x in ends:
            count[x] += 1
    for x0, y0, x1, y1 in lines:
        if y1 - y0 > x1 - x0:
            count[round((x0 + x1) / 2)] += 1
    found = []
    for x in sorted(count):
        if not left + 3 < x < right - 3:
            continue
        if found and x - found[-1][0] <= 3:
            found[-1] = max(found[-1], (x, count[x]), key=lambda i: i[1])
        else:
            found.append((x, count[x]))
    return [x for x, _ in found]


# Columns


def ranges(lines, wide):
    """Columns from the text itself. Lines with the most cells come first."""
    found = []
    for line in sorted(lines, key=lambda one: -len(one.pieces)):
        for p in line.pieces:
            touched = [c for c in found if p.x0 < c[1] - 0.5 and p.x1 > c[0] + 0.5]
            if not touched:
                found.append([p.x0, p.x1])
            elif len(touched) == 1 and (len(line.pieces) > 1 or p.x1 - p.x0 < 0.5 * wide):
                low = max((c[1] for c in found if c[1] <= touched[0][0]), default=float("-inf"))
                high = min((c[0] for c in found if c[0] >= touched[0][1]), default=float("inf"))
                touched[0][0] = min(touched[0][0], max(p.x0, low + 0.5))
                touched[0][1] = max(touched[0][1], min(p.x1, high - 0.5))
    found.sort()
    return found


def place(piece, columns):
    """The first and last column that a piece covers."""
    over = [(min(piece.x1, b) - max(piece.x0, a), i) for i, (a, b) in enumerate(columns)]
    inside = [i for amount, i in over if amount > max(0.6, 0.08 * (columns[i][1] - columns[i][0]))]
    if not inside:
        return (max(over)[1],) * 2
    return inside[0], inside[-1]


def words(pieces):
    return " ".join(p.text for p in sorted(pieces, key=lambda p: (round(p.y), p.x0)))


# Rows


def letters(text):
    return sum(c.isalpha() for c in text) / max(1, len(text))


def is_value(text):
    return bool(NUMERIC.match(text)) and letters(text) < 0.34


REFERENCE = re.compile(
    r"\W*(?:1(?:\.0+)?)?\W*ref(?:erence|erent|\.)?(?: group| category)?\W*$", re.I
)


def is_result(text):
    """A value, or the word that stands in place of one for the group that others are compared with."""
    return is_value(text) or bool(REFERENCE.match(text))


def goes_on(before, after):
    """Whether the words of a cell continue in its next line."""
    return bool(
        re.match(r"[(\[±–−/),;%]|to\b|and\b", after)
        or re.search(r"[(\[±–−/,<>=≤≥-]$|\bto$", before)
        or before.count("(") > before.count(")")
    )


def first_value(lines, columns):
    """The number of lines before the first row with values."""
    for i, line in enumerate(lines):
        values = [p for p in line.pieces if place(p, columns)[0] > 0]
        label = any(place(p, columns)[0] == 0 for p in line.pieces)
        plain = [p for p in values if is_value(p.text)]
        years = all(re.fullmatch(r"(?:19|20)\d\d", p.text) for p in plain)
        if label and plain and len(plain) >= 0.5 * len(values) and not years:
            return i
    return 0


def pitch(lines):
    """The distance that separates wrapped lines from rows, or None if all are the same."""
    steps = [round(b.y - a.y, 1) for a, b in pairwise(lines)]
    if not steps:
        return None
    size = median(p.size for line in lines for p in line.pieces)
    close = [s for s in steps if s <= 1.32 * size]
    far = [s for s in steps if s > 1.32 * size]
    if not close:
        return None
    if far and min(far) >= 1.12 * median(close):
        return (max(close) + min(far)) / 2
    # Two distances that differ clearly, such as 9 within a row and 11 between rows.
    ordered = sorted(steps)
    jumps = [(b - a, a, b) for a, b in pairwise(ordered)]
    if jumps:
        wide, low, high = max(jumps)
        few = sum(s <= low for s in steps)
        if wide >= 0.18 * low and few >= 2 and len(steps) - few >= 2:
            return (low + high) / 2
    return None


class Border:
    """A printed line across a table, and the columns that it covers."""

    def __init__(self, level, columns, wide):
        self.y, self.parts, self.pieces = level
        middle = [(a + b) / 2 for a, b in columns]
        self.under = {
            i for i, x in enumerate(middle) if any(a - 2 <= x <= b + 2 for a, b in self.parts)
        }
        self.full = covered(level) >= 0.85 * wide or len(self.under) >= max(2, 0.9 * len(columns))

    def span(self, x, columns, wide):
        """The columns under the piece of this line that is below x."""
        fits = [(b - a, a, b) for a, b in self.pieces if a - 2 <= x <= b + 2 and b - a < 0.9 * wide]
        if not fits:
            return None
        _, a, b = max(fits)
        under = [i for i, (c, d) in enumerate(columns) if a - 2 <= (c + d) / 2 <= b + 2]
        return (under[0], under[-1]) if under else None


class Grid:
    """Cells in rows and columns, and which rows could be wrong."""

    def __init__(self, columns, borders, wide):
        self.columns, self.borders, self.wide = columns, borders, wide
        self.rows, self.heads, self.sure = [], [], True

    def place(self, piece):
        return place(piece, self.columns)

    def between(self, above, below):
        return [b for b in self.borders if above.y < b.y < below.y]

    # Titles of columns

    def head(self, lines):
        """Heading rows. A line under a title shows how many columns the title covers."""
        groups = []
        lines = [Line(line.y, together(line.pieces)) for line in lines]
        for line in lines:
            if groups and not self.splits(groups[-1], line):
                groups[-1].append(line)
            else:
                groups.append([line])
        rows = []
        for group in groups:
            cells = {}
            for line in group:
                for p in line.pieces:
                    first, last = self.place(p)
                    below = [b for b in self.borders if 0 < b.y - group[-1].y < 1.7 * p.size]
                    for border in below[:1]:
                        if span := border.span((p.x0 + p.x1) / 2, self.columns, self.wide):
                            first, last = min(first, span[0]), max(last, span[1])
                    near = [c for c in cells.values() if c.first <= last and first <= c.last]
                    if near:
                        at = near[0]
                        if any(q in line.pieces for q in at.pieces):
                            self.sure = False  # Two titles side by side that can't be told apart.
                        at.first, at.last = min(at.first, first), max(at.last, last)
                        at.pieces.append(p)
                    else:
                        cells[first] = Cell(first, last, [p])
            rows.append(sorted(cells.values(), key=lambda c: c.first))
        for i in range(len(rows) - 1, 0, -1):
            self.raise_cells(groups, rows, i)
        self.heads = [row for row in rows if row]
        for row, below in pairwise(self.heads):
            self.widen(row, below)
        if any("\ufffd" in p.text for row in self.heads for c in row for p in c.pieces):
            self.sure = False

    def widen(self, row, below):
        """Find how far titles reach that have no line under them: each stands in the middle."""
        top = {i for c in row for i in range(c.first, c.last + 1)}
        low = {i for c in below for i in range(c.first, c.last + 1)}
        if not low - top - {0}:
            return
        moving = [c for c in row if c.rows == 1 and c.first > 0]
        fixed = {i for c in row if c not in moving for i in range(c.first, c.last + 1)}
        free = [i for i in range(1, len(self.columns)) if i not in fixed]
        size = median(p.size for c in row for p in c.pieces)

        def off(cell, a, b):
            middle = (min(p.x0 for p in cell.pieces) + max(p.x1 for p in cell.pieces)) / 2
            return abs((self.columns[a][0] + self.columns[b][1]) / 2 - middle)

        # The cheapest way to give each title a run of columns. A column without a title costs too.
        best = {(0, 0): (0.0, ())}
        for at in range(len(free) + 1):
            for k in range(len(moving) + 1):
                if (at, k) not in best:
                    continue
                cost, spans = best[at, k]
                steps = []
                if at < len(free):
                    steps.append(((at + 1, k), cost + 1.2 * size, spans))
                if k < len(moving):
                    for to in range(at, len(free)):
                        if free[to] - free[at] != to - at:
                            break
                        miss = off(moving[k], free[at], free[to])
                        steps.append(
                            ((to + 1, k + 1), cost + miss, (*spans, (free[at], free[to], miss)))
                        )
                for key, price, chosen in steps:
                    if key not in best or price < best[key][0]:
                        best[key] = price, chosen
        _, spans = best.get((len(free), len(moving)), (0, ()))
        if len(spans) != len(moving) or any(miss > 0.5 * size for _, _, miss in spans):
            self.sure = False
            return
        for cell, (first, last, _) in zip(moving, spans, strict=True):
            cell.first, cell.last = first, last

    def raise_cells(self, groups, rows, i):
        """Join a title that goes on below a line that belongs to other columns."""
        crossed = {c for b in self.between(groups[i - 1][-1], groups[i][0]) for c in b.under}
        titled = {
            c
            for cell in rows[i - 1]
            if cell.last > cell.first
            for c in range(cell.first, cell.last + 1)
        }
        for cell in list(rows[i]):
            if cell.first != cell.last or cell.first in crossed | titled:
                continue
            above = next((c for c in rows[i - 1] if c.first == c.last == cell.first), None)
            rows[i].remove(cell)
            if above:
                above.pieces += cell.pieces
                above.rows = cell.rows + 1
            else:
                cell.rows += 1
                rows[i - 1].append(cell)
                rows[i - 1].sort(key=lambda c: c.first)

    def splits(self, group, line):
        """Whether a heading line starts another row of titles."""
        if self.between(group[-1], line):
            return True
        spans = [self.place(p) for one in group for p in one.pieces]
        return any(
            a < b and a <= c and d <= b and (c, d) != (a, b)
            for a, b in spans
            for c, d in map(self.place, line.pieces)
        )

    # Rows with values

    def add(self, cells, sure=True):
        self.rows.append((cells, sure))

    def cells(self, lines):
        """The cells of some lines as one row, and whether every word has one column."""
        cells, sure = {}, True
        many = sum(len(line.pieces) for line in lines) > 1
        for line in lines:
            for p in line.pieces:
                first, last = self.place(p)
                if first != last and many:
                    sure = False
                at = cells.setdefault(first, Cell(first, last))
                at.pieces.append(p)
                at.last = max(at.last, last)
        return cells, sure

    def ruled(self, lines):
        """Rows between two full printed lines."""
        parts = [[lines[0]]]
        cuts = []
        for before, line in pairwise(lines):
            found = set().union(*(b.under for b in self.between(before, line)))
            if len(found) >= 2 or len(found) == len(self.columns):
                parts.append([line])
                cuts.append(found)
            else:
                parts[-1].append(line)
        # A cell without a line below it goes on in the next part.
        through = set(range(len(self.columns))) - set().union(*cuts) if cuts else set()
        long = {}
        rest = []
        for part in parts:
            kept = []
            for line in part:
                pieces = []
                for p in line.pieces:
                    first, last = self.place(p)
                    if first == last and first in through:
                        long.setdefault(first, Cell(first, first)).pieces.append(p)
                    else:
                        pieces.append(p)
                if pieces:
                    kept.append(Line(line.y, pieces))
            if kept:
                rest.append(kept)
        rows = [row for part in rest for row in self.divide(part)]
        if not rows:
            return self.add(long)
        for cell in long.values():
            cell.rows = len(rows)
        rows[0] = ({**rows[0][0], **long}, rows[0][1])
        for cells, sure in rows:
            self.add(cells, sure)

    def divide(self, lines):
        """Lines between two printed lines: one row, or several that share a name."""
        cells, sure = self.cells(lines)
        if len(lines) == 1:
            return [(cells, sure)]
        strong = []
        for i, line in enumerate(lines):
            values = 0
            for p in line.pieces:
                first, last = self.place(p)
                before = [
                    q.text for one in lines[:i] for q in one.pieces if self.place(q)[0] == first
                ]
                if first == last > 0 and is_value(p.text):
                    values += not (before and goes_on(before[-1], p.text))
            if values >= 2:
                strong.append(line)
        if len(strong) < 2 or not sure:
            if not sure or not self.rivals(lines):
                return [(cells, sure)]
            return [(row, False) for row in self.single(lines) or [cells]]
        rows = [{} for _ in strong]
        named = False
        for first, cell in cells.items():
            stack = lines_of(cell.pieces)
            at = [min(range(len(strong)), key=lambda i: abs(strong[i].y - s.y)) for s in stack]
            level = all(
                abs(strong[i].y - s.y) <= 0.3 * s.pieces[0].size
                for i, s in zip(at, stack, strict=True)
            )
            text = [words(s.pieces) for s in stack]
            wrapped = any(goes_on(a, b) or b[:1].islower() for a, b in pairwise(text))
            if len(stack) == 1 and len(strong) > 1 or first == 0 and wrapped or not level:
                # One name or one value for all of these rows.
                cell.rows = len(strong)
                rows[0][first] = cell
                sure = sure and (len(stack) == 1 or first == 0)
                continue
            named = named or not is_value(text[0]) and len(stack) == len(strong)
            for i, s in zip(at, stack, strict=True):
                rows[i][first] = Cell(first, first, s.pieces)
        return [(row, sure and named) for row in rows]

    def free(self, lines):
        """Rows of a part without printed lines between them."""
        apart = pitch(lines)
        groups = []
        for line in lines:
            if groups and apart and line.y - groups[-1][-1].y <= apart:
                groups[-1].append(line)
            else:
                groups.append([line])
        done = [item for group in groups for item in self.parts(group)]
        merged = []
        for group, sure in done:
            cells, _ = self.cells(group)
            if merged:
                before, was = merged[-1]
                old, _ = self.cells(before)
                near = group[0].y - before[-1].y <= 1.5 * group[0].pieces[0].size
                if near and 0 not in cells:
                    # A line without a name continues the row above it.
                    merged[-1] = (before + group, False)
                    continue
                if near and 0 in cells and 0 in old:
                    name, more = words(old[0].pieces), words(cells[0].pieces)
                    if unfinished(name, more):
                        both = (set(cells) & set(old)) - {0}
                        merged[-1] = (before + group, was and sure and not both)
                        continue
            merged.append((group, sure))
        for group, sure in merged:
            cells, one = self.cells(group)
            self.add(cells, one and sure)

    def rivals(self, lines):
        """Whether some lines could be rows of their own: each has a name and something beside it."""
        name = ""
        for line in lines:
            places = [self.place(p)[0] for p in line.pieces]
            if 0 not in places:
                continue
            more = words([p for p, at in zip(line.pieces, places, strict=True) if at == 0])
            if name and any(places) and not unfinished(name, more):
                return True
            name = f"{name} {more}".strip()
        return False

    def single(self, lines):
        """One row for each line if all have a name and a complete value, or nothing."""
        rows, before = [], None
        for line in lines:
            [cells, _] = self.cells([line])
            results = [words(c.pieces) for c in cells.values() if c.first > 0]
            if 0 not in cells or not any(map(is_result, results)):
                return None
            if before and (
                unfinished(before, words(cells[0].pieces)) or any(goes_on("", r) for r in results)
            ):
                return None
            before = words(cells[0].pieces)
            rows.append(cells)
        return rows

    def parts(self, group):
        """Close lines are one row, unless several of them have a name and values."""
        starts = [
            i
            for i, line in enumerate(group)
            if self.place(line.pieces[0])[0] == 0
            and any(is_result(p.text) and self.place(p)[0] > 0 for p in line.pieces)
        ]
        if len(starts) < 2:
            return [(group, not self.rivals(group))]
        if len(starts) == len(group):
            return [([line], True) for line in group]
        edges = [0, *starts[1:], len(group)]
        return [(group[a:b], b - a == 1) for a, b in pairwise(edges)]

    def settle(self):
        """Mark rows that can't be trusted: no name, or a character that the file doesn't explain."""
        reach = 0
        for i, (cells, sure) in enumerate(self.rows):
            if 0 in cells:
                reach = max(reach, i + cells[0].rows)
            elif i >= reach:
                sure = False
            text = "".join(p.text for c in cells.values() for p in c.pieces)
            # An unknown character, or a formula whose brackets couldn't be read.
            if any(sign in text for sign in "\ufffdðÞþ"):
                sure = False
            if len(cells) == 1 and 0 not in cells:
                # Words in the middle of a row of their own name the rows below them.
                cell = next(iter(cells.values()))
                cell.first, cell.last = 0, len(self.columns) - 1
                cells, sure = {0: cell}, True
            self.rows[i] = (cells, sure and self.sure)


def unfinished(before, after):
    """Whether a name goes on in the next line."""
    if before.count("(") > before.count(")"):
        return True
    if re.search(r"(?:[-,/]|\b(?:of|and|or|the|in|with|for|to|by|from|at))$", before):
        return True
    return bool(re.match(r"[a-z(]", after) and not re.match(r"[a-z]\)", after)) and (
        before[:1].isupper()
    )


def build(pieces, lines, left, right):
    """A table from its words and lines, as a Grid, or None if it has no columns."""
    levels = joined(lines)
    wide = right - left
    cuts = borders(levels, lines, left, right)
    rows = lines_of([q for p in pieces for q in split(p, cuts)])
    if not rows:
        return None
    columns = None
    if cuts:
        edges = [left - 5, *cuts, right + 5]
        columns = [[a, b] for a, b in pairwise(edges)]
        text = [place(p, columns) for line in rows for p in line.pieces]
        own_words = {a for a, b in text if a == b}
        kept = []
        for i, (a, b) in enumerate(columns):
            if i in own_words or not kept:
                kept.append([a, b])
            else:
                kept[-1][1] = b  # Two printed lines close together, with nothing between them.
        columns = kept
        text = [place(p, columns) for line in rows for p in line.pieces]
        crossing = sum(a != b for a, b in text)
        if crossing > 0.2 * len(text) or len(ranges(rows, wide)) > len(columns) + 1:
            columns = None
    if columns is None:
        columns = ranges(rows, wide)
    if len(columns) < 2:
        return None
    grid = Grid(columns, [Border(level, columns, wide) for level in levels], wide)
    full = [b.y for b in grid.borders if b.full and rows[0].y < b.y < rows[-1].y]
    if full:
        top = sum(line.y < full[0] for line in rows)
        for y in [*full[1:], rows[-1].y + 1][:2]:
            more = [line for line in rows[top:] if line.y < y]
            names = [p for line in more for p in line.pieces]
            if (
                more
                and top + len(more) < len(rows)
                and len(names) > len(more)
                and (
                    all(grid.place(line.pieces[0])[0] > 0 for line in more)
                    and sum(is_value(p.text) for p in names) <= 0.3 * len(names)
                    or only_groups(rows[:top], columns)
                )
            ):
                # A second row of titles, under a line of its own.
                top += len(more)
            else:
                break
    else:
        top = first_value(rows, columns)
        if not top:
            top, grid.sure = 1, False
    while (
        full
        and top < len(rows) - 1
        and len(rows[top].pieces) == 1
        and grid.place(rows[top].pieces[0])[0] > 0
        and rows[top].pieces[0].text[:1].islower()
    ):
        top += 1  # The last word of a title, a little lower than the others.
    grid.head(rows[:top])
    body = rows[top:]
    if not body:
        return None
    bands = defaultdict(list)
    for line in body:
        bands[sum(y < line.y for y in full)].append(line)
    bands = list(bands.values())
    for before, band in zip(bands[-2::-1], bands[:0:-1], strict=True):
        piece = band[0].pieces[0]
        if (
            len(band[0].pieces) == 1
            and piece.text[:1].islower()
            and grid.place(piece)[0] > 0
            and piece.y - before[-1].y <= 1.45 * piece.size
        ):
            # The end of a cell below a line that was drawn too high.
            before.append(Line(before[-1].y, band.pop(0).pieces))
    bands = [band for band in bands if band]
    height = body[-1].y - body[0].y + body[0].pieces[0].size
    upright = sum(
        min(y1, body[-1].y + 4) - max(y0, body[0].y - 12)
        for x0, y0, x1, y1 in lines
        if y1 - y0 > x1 - x0 and left + 3 < x0 < right - 3 and y1 > body[0].y and y0 < body[-1].y
    )
    boxed = upright >= 0.6 * height * max(1, len(columns) - 1)
    ruled = boxed or (len(bands) >= 3 and median(map(len, bands)) <= 6 and is_grid(bands, columns))
    for band in bands:
        if ruled:
            grid.ruled(band)
        else:
            grid.free(band)
    grid.settle()
    return grid


def only_groups(lines, columns):
    """Whether these titles only group columns: each covers several, and the names have none."""
    spans = [place(p, columns) for line in lines for p in line.pieces]
    named = {a for a, _ in spans}
    return bool(spans) and 0 not in named and len(columns) >= 1.8 * len(named) + 1


def is_grid(bands, columns):
    """Whether each printed band is one row: at most one of its lines has a name and values."""
    several = 0
    for band in bands:
        starts = sum(
            place(line.pieces[0], columns)[0] == 0
            and sum(is_value(p.text) for p in line.pieces[1:]) > 0
            and not re.match(r"[a-z(]", line.pieces[0].text)
            for line in band
        )
        several += starts > 2
    return several <= 0.15 * len(bands)
