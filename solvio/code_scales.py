"""Notice a program that takes the logarithm of values that are logged already.

That makes every effect far too small. A second program can't show it, because it does the same if the
question asks for logs. The question was often written by someone who had not seen the values.
"""

import re
import statistics

from .code_contract import Unreadable, number, table

# A logarithm that is taken of measurements. log10 is mostly used for p-values.
TAKES = re.compile(r"\blog(?:2|1p)?\s*\(")
COMMENT = re.compile(r"(?m)#.*$")
SAMPLE = 400


def logged(name, data):
    """The lowest, middle and highest value of a table that looks logged, or None.

    Abundances and expression on a log2 scale lie between about 0 and 40 in every column. Few other
    tables do.
    """
    try:
        header, rows = table(name, data)
        rows = [row for _, row in zip(range(SAMPLE), rows, strict=False)]
    except Unreadable:
        return None
    columns = []
    for i in range(min(len(header), SAMPLE)):
        try:
            cells = [float(row[i]) for row in rows if i < len(row) and row[i].strip()]
        except ValueError:
            continue
        if cells:
            columns.append(cells)
    if len(columns) < 4 or sum(map(len, columns)) < 1000:
        return None
    # A column such as age may stand beside the measurements.
    near = [c for c in columns if max(c) <= 40]
    if len(near) < 0.9 * len(columns):
        return None
    values = [v for c in near for v in c]
    middle = statistics.median(values)
    whole = sum(v.is_integer() for v in values) / len(values)
    if not 3 <= middle <= 35 or whole > 0.5:
        return None
    return min(values), middle, max(values)


def advice(program, contents):
    """Ask the model to look again. It may know that the logarithm is of something else."""
    if not TAKES.search(COMMENT.sub("", program)):
        return []
    found = {n: seen for n, data in (contents or {}).items() if (seen := logged(n, data))}
    return [
        f"The values of {name} lie between {number(low)} and {number(high)}, with a median of "
        f"{number(middle)}. That is typical of data on a log2 scale. If the program takes the "
        "logarithm of these values, every effect comes out far too small. Remove that step, even if "
        "the question asks for logs, because it may have been written without seeing the values. Say "
        "in the answer that the values were used as they are. If the logarithm is of something else, "
        "answer."
        for name, (low, middle, high) in found.items()
    ]
