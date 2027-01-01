"""Solvio's tested methods for generated programs, version 5.

This reads compressed tables, such as the values of a public study. It says when each person is
compared with themselves, and it accepts a few donors who are in both groups. It also names the scale
of logged values correctly in a large table. There, so many numbers occur that values also match the
wrong logarithm by chance. Everything else comes from versions 1 to 4, which Solvio sends along. A
released version never changes, so saved programs keep giving the same result.
"""

import csv
import gzip
from pathlib import Path

import numpy as np
import pandas as pd
import solvio_v4
from solvio_v1 import MISSING, Problem, spelled
from solvio_v2 import LOGS
from solvio_v4 import several

VERSION = 5
# "none" is a blank among numbers and can name a group among words.
BLANK = [m for m in MISSING if m != "none"]
# Values that are looked up, spread over the table, and the largest ones.
SPREAD, LARGEST = 5000, 500
CONFIRMED = "groups.csv"
PERSON = "person"


class Study(solvio_v4.Study):
    """Reads tables, runs methods and writes out/result.json."""

    # The column that names a person, while a comparison within people runs.
    within = ""

    def read(self, name):
        """Read a CSV or TSV from in/, also if it is compressed, and count its rows."""
        path = Path("in") / Path(name).name
        if path.suffix.lower() != ".gz":
            return super().read(name)
        try:
            table = self._unpacked(path, "utf-8-sig")
        except UnicodeDecodeError:
            table = self._unpacked(path, "latin-1")
        file = table.attrs["file"] = path.name
        self.files[file], self.columns[file] = len(table), set(table.columns)
        self.excluded[file] = []
        self.names[file] = {
            c: set(table[c].map(spelled)) for c in table.columns[:30] if table[c].is_unique
        }
        self.pools.append(("", table.select_dtypes("number").to_numpy(dtype=float, copy=True)))
        self.source_files[file] = table.copy()
        return table

    @staticmethod
    def _unpacked(path, encoding):
        """The table with the types that read gives to a plain file, in much less memory."""
        with gzip.open(path, "rt", encoding=encoding, newline="") as lines:
            first = next((line for line in lines if line.strip()), "")
        mark = "\t" if first.count("\t") > first.count(",") else ","
        header = [" ".join(c.split())[:120] for c in next(csv.reader([first], delimiter=mark), [])]
        if len(set(header)) != len(header):
            twice = next(h for i, h in enumerate(header) if h in header[:i])
            raise Problem(f"{path.name} has more than one column named {twice!r}.")
        how = dict(sep=mark, header=0, names=header, index_col=False, encoding=encoding)
        how |= dict(keep_default_na=False, compression="gzip", skipinitialspace=True)
        # Words stay words, also True and False.
        words = {}
        for column, cells in pd.read_csv(path, dtype=str, nrows=1000, **how).items():
            bare = cells.mask(cells.str.strip().str.lower().isin(MISSING))
            if (pd.to_numeric(bare, errors="coerce").isna() & bare.notna()).any():
                words[column] = str
        # Numbers are read as pandas does by default, which is also how a plain file is read.
        how |= dict(low_memory=False)
        blank = {f(m) for m in BLANK for f in (str, str.upper, str.title)} | {"NaN"}
        table = pd.read_csv(path, dtype=words, na_values=sorted(blank), **how)
        made = {}
        for column in table:
            cells = table[column]
            if not pd.api.types.is_numeric_dtype(cells) or cells.dtype == bool:
                cells = cells.astype(object).where(cells.notna()).map(str, na_action="ignore")
                cells = cells.str.strip()
                cells = cells.mask(cells.str.lower().isin(BLANK))
                bare = cells.mask(cells.str.lower() == "none")
                numbers = pd.to_numeric(bare, errors="coerce")
                cells = numbers if (numbers.notna() == bare.notna()).all() else cells
            made[column] = cells
        return pd.DataFrame(made)

    # Comparisons within a person

    def differential(self, table, features, group, high, low, adjust=(), fdr=0.05, scale=""):
        """Compare many features on a log or similar scale between two groups."""
        self._enough_pairs(table, group, high, low, adjust)
        self.within = self._person(table, adjust)
        try:
            return super().differential(table, features, group, high, low, adjust, fdr, scale)
        finally:
            self.within = ""

    def counts(self, table, features, group, high, low, adjust=(), fdr=0.05, method="edger"):
        """Compare raw sequencing counts between two groups."""
        self._enough_pairs(table, group, high, low, adjust)
        self.within = self._person(table, adjust)
        try:
            return super().counts(table, features, group, high, low, adjust, fdr, method)
        finally:
            self.within = ""

    def _by_donor(self, method, table, features, group, high, low, adjust, *rest):
        """Compare donors. A few of them in both groups are no reason to refuse.

        A model of each donor would then drop all the others. Taken as separate, the few make the
        interval slightly too wide and never too narrow. That isn't so for two rows in one group.
        """
        unit = self._one_each(table)
        if unit is None or group not in table:
            return super()._by_donor(method, table, features, group, high, low, adjust, *rest)
        who = unit["patient"]
        used = table[table[group].map(spelled).isin([spelled(high), spelled(low)])]
        rows = used[who].map(spelled).value_counts()
        few = int((rows > 1).sum())
        if not few or few >= len(rows) / 4 or used[[who, group]].astype(str).duplicated().any():
            return super()._by_donor(method, table, features, group, high, low, adjust, *rest)
        self.note(
            f"{few} of {len(rows)} {who} {'is' if few == 1 else 'are'} in both groups. That is too few "
            "to compare them with themselves, so their rows count as separate."
        )
        adjust = [c for c in several(adjust) if c not in (who, PERSON)]
        self.made[unit["key"]]["used"] |= {int(i.rsplit(" ", 1)[1]) - 1 for i in used.index}
        unit["fixed"].pop(group, None)
        self.unit = unit
        try:
            return method(table, features, group, high, low, adjust, *rest)
        finally:
            self.unit = None

    def _enough_pairs(self, table, group, high, low, adjust):
        """Refuse a model of each person if most have one row. It would compare only the others."""
        if PERSON not in adjust or not {PERSON, group} <= set(table) or self._one_each(table):
            return
        used = table[table[group].map(spelled).isin([spelled(high), spelled(low)])]
        times = used[PERSON].map(spelled, na_action="ignore").value_counts()
        if (times == 1).sum() > len(used) / 4:
            raise Problem(
                f"Only {(times > 1).sum()} of {len(times)} people have several rows, so the others "
                f"would drop out. Leave {PERSON!r} out of adjust, and say so in a note."
            )

    @staticmethod
    def _person(table, adjust):
        """The column of the model that names who a sample comes from, if there is one."""
        for column in adjust:
            if column in table:
                times = table[column].map(spelled, na_action="ignore").value_counts()
                if len(times) >= len(table) / 4 and (times > 1).mean() > 0.5:
                    return column
        return ""

    def estimate(self, name, *values, **more):
        """Report a number and return its entry, so that a program can add to it."""
        super().estimate(name, *values, **more)
        return self.estimates[-1]

    def group(self, label, where, n, each="", least=1, file=""):
        """Report the size of a group. file is the one with these columns, such as groups.csv."""
        unit = self.unit
        # A cell type belongs to the cells and not to the donors in the file.
        part = list(unit["fixed"].values()) if unit else []
        if not file:
            if unit:
                each, least = unit["patient"], unit["least"]
            if file := self._confirmed(where, int(n), each, least):
                label = spelled(where["group"]) + (f", {' and '.join(part)}" if part else "")
        if not file:
            return super().group(label, where, n, each, least)
        entry = dict(label=str(label), file=Path(file).name, n=int(n))
        entry["where"] = {c: spelled(v) for c, v in where.items()}
        if each:
            entry.update(each=str(each), least=int(least))
        # A method and the program itself can report the same group.
        if not any(
            entry["where"] == g["where"]
            and entry["n"] == g["n"]
            and (not part or entry["label"] == g["label"])
            for g in self.groups
        ):
            self.groups.append(entry)

    @staticmethod
    def _confirmed(where, n, each, least=1):
        """The file with the groups that the researcher confirmed, if it has this one with this size.

        Donors with too few cells are left out, so there can be fewer of them than in the file.
        """
        path = Path("in") / CONFIRMED
        if set(where) != {"group"} or not path.exists():
            return ""
        rows = pd.read_csv(path, dtype=str, keep_default_na=False)
        if not {"group", each or "group"} <= set(rows):
            return ""
        rows = rows[rows["group"].map(spelled) == spelled(where["group"])]
        size = rows[each].nunique() if each else len(rows)
        return CONFIRMED if n == size or (least > 1 and 0 < n < size) else ""

    def note(self, text):
        """Record an assumption or a limit."""
        if self.within and "treated as independent" in str(text):
            text = f"Samples with the same {self.within} are compared with each other."
        super().note(text)

    def _scaled(self, values):
        """The scale of these values, if they were read, or are a plain logarithm of values read."""
        seen = np.unique(values[np.isfinite(values) & (values != 0)])
        if not len(seen):
            return ""
        # Large values lie far apart, so few of them match by chance.
        parts = seen[:: max(1, len(seen) // SPREAD)], seen[-LARGEST:]
        best, scale = 0.95, ""
        for label, pool in self.pools:
            pool = np.unique(pool[np.isfinite(pool)])
            if not len(pool):
                continue
            for name, undo in ((label, lambda v: v), *LOGS.items()):
                share = min(self._found(undo, part, pool) for part in parts)
                if share > best:
                    best, scale = share, name
        return scale

    @staticmethod
    def _found(undo, values, pool):
        """The share of these values that are in the pool after undoing the logarithm."""
        with np.errstate(over="ignore"):
            v = undo(values)
        at = np.searchsorted(pool, v)
        near = np.minimum(
            abs(pool[(at - 1).clip(0)] - v), abs(pool[at.clip(max=len(pool) - 1)] - v)
        )
        # Undoing the logarithm of a large plain value gives no number, which is no match.
        return (np.isfinite(v) & (near <= 1e-9 * abs(v))).mean()
