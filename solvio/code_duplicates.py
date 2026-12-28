"""Rows that a program removed as duplicates.

Two programs can both take separate measurements for copies, so agreement between them doesn't help.
The file shows how many rows are exact copies, and the program shows what changes with them kept.
"""

import re

from .code_checks import half_width
from .code_contract import number, table
from .code_tables import words

NAME = "Rows removed as duplicates"
# “Repeated header rows” are not data, and averaging repeated measurements removes nothing.
DUPLICATE = re.compile(
    r"(?i)\bduplicat|\bde-?dup|\b(exact|identical|redundant) (cop(y|ies)|rows?|records?|entr(y|ies))\b"
    r"|\bcop(y|ies) of\b|\bcopied\b|\brepeated (rows?|records?|entr(y|ies)|lines?)\b"
    r"|\b(entered|recorded|listed) twice\b|\bdouble[- ]entr(y|ies)\b"
)
HEADER = re.compile(r"(?i)\bheaders?\b|\bcolumn names\b")
# A column that numbers the rows or names what each one is about.
NUMBERS = re.compile(
    r"\b(ids?|identifiers?|records?|barcodes?|accessions?|uid|mrn|serial|row|index|entry)\b"
)
SHOWN = 3


def removed(result):
    """The rows removed as duplicates, by file."""
    found = {}
    for row in result.rows:
        n = sum(
            e.n for e in row.excluded if DUPLICATE.search(e.reason) and not HEADER.search(e.reason)
        )
        if n:
            found[row.file.rsplit("/", 1)[-1]] = n
    return found


def copies(name, data):
    """How many rows repeat an earlier row in every column."""
    seen, found = set(), 0
    for row in table(name, data)[1]:
        cells = tuple(c.strip() for c in row)
        found += cells in seen
        seen.add(cells)
    return found


def proof(name, data, n):
    """A column of row numbers or the like, which shows that the removed rows are copies.

    It is different in every other row, and as many rows as were removed repeat an earlier one.
    """
    header, body = table(name, data)
    seen = [tuple(c.strip() for c in row) for row in body]
    distinct = [row for row in dict.fromkeys(seen) if len(row) == len(header)]
    if len(seen) - len(distinct) < n or len(distinct) < 3:
        return ""
    for i, column in enumerate(header):
        cells = {row[i] for row in distinct}
        # A measurement can be different in every row by chance. A record number has no decimals.
        whole = all(c and not re.fullmatch(r"[-+]?\d*[.,]\d+", c) for c in cells)
        if whole and len(cells) == len(distinct) and NUMBERS.search(words(column)):
            return column
    return ""


def proven(result, contents):
    """The column that proves it for each file, if the files prove every removal."""
    found = {}
    for name, n in removed(result).items():
        if name not in (contents or {}) or not (column := proof(name, contents[name], n)):
            return {}
        found[name] = column
    return found


def rows(n):
    return f"{n:,} row{'s' * (n != 1)}"


def described(result, contents):
    """One sentence for each file, with what the file shows about the removed rows."""
    found = []
    for name, n in removed(result).items():
        text = f"{rows(n)} of {name} {'was' if n == 1 else 'were'} removed as duplicates."
        if name in (contents or {}):
            same = copies(name, contents[name])
            if same < n:
                text += (
                    f" Only {same:,} of the file’s rows repeat an earlier one in every column, so "
                    f"{'this one' if n == 1 else f'at least {n - same:,}'} may be a separate "
                    "measurement."
                    if same
                    else " No row of the file repeats another in every column, so "
                    + ("it" if n == 1 else "they")
                    + " may be separate measurements."
                )
        found.append(text)
    return found


def explains(first, second):
    """Whether two programs may disagree because only the second one removed duplicates."""
    if removed(first) or not (found := removed(second)):
        return ""
    some = " and ".join(f"{rows(n)} of {name}" for name, n in found.items())
    return f"Only the second program removed {some} as duplicates, which can explain this."


def main(result):
    """The estimates that answer the question. Counts and other descriptions come second."""
    tested = [e for e in result.estimates if e.p is not None or e.low is not None]
    return tested or result.estimates


def advice(result, contents):
    """Ask for the result with the rows kept, if the program left it out."""
    if (
        not removed(result)
        or proven(result, contents)
        or all(e.with_duplicates is not None for e in main(result))
    ):
        return []
    return [
        " ".join(described(result, contents))
        + " Equal values are not proof of a copy: two samples, "
        "wells or visits can give the same reading, and rows that share a key can hold different "
        "measurements. Remove rows only if the question or the file shows that they are copies. If "
        "you still remove them, also calculate every estimate with them kept, in the same way, and "
        "give that value in the estimate as “with_duplicates”."
    ]


def differs(e):
    """Whether keeping the rows moves an estimate by more than a small part of its uncertainty."""
    room = max(0.01 * abs(e.value), 0.1 * half_width(e), 1e-9)
    return abs(e.value - e.with_duplicates) > room


def check(result, contents):
    """What a reader should know. This is a warning and never fails an answer.

    Removing copies is often right, and only someone who knows the data can tell.
    """
    if not removed(result):
        return None
    facts = " ".join(described(result, contents))
    if columns := proven(result, contents):
        why = " and ".join(f"“{c}” of {name}" for name, c in columns.items())
        note = (
            f"{facts} They repeat an earlier row in every column, and {why} differs in all others."
        )
        return dict(name=NAME, problems=[], note=note)
    known = [e for e in result.estimates if e.with_duplicates is not None]
    if any(e.with_duplicates is None for e in main(result)):
        gap = "The program didn’t work out every result with them kept."
        return dict(name=NAME, problems=[], warning=f"{facts} {gap} Check that they are copies.")
    if moved := [e for e in known if differs(e)]:
        some = "; ".join(
            f"{e.name}: {number(e.with_duplicates)} instead of {number(e.value)}"
            for e in moved[:SHOWN]
        )
        more = f"; and {len(moved) - SHOWN} more" if len(moved) > SHOWN else ""
        return dict(
            name=NAME,
            problems=[],
            warning=f"{facts} The result changes if they are kept. {some}{more}. Check that they "
            "are copies and not separate measurements.",
        )
    return dict(name=NAME, problems=[], note=f"{facts} The results hardly change if they are kept.")
