"""Solvio's tested methods for generated programs, version 4.

This adds single-cell files. Their cells come from a few donors, so a comparison between groups needs
one row for each donor. The methods here add up the counts of each donor's cells, in pieces and
without loading the file. Everything else comes from versions 1 to 3, which Solvio sends along. A
released version never changes, so saved programs keep giving the same result.
"""

import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import solvio_v3
import statsmodels.api as sm
from scipy import stats
from solvio_v1 import MISSING, Problem, spelled

VERSION = 4
# Among labels, "none" names a group, such as a treatment.
BLANK = [m for m in MISSING if m != "none"]
CELLS = ".h5ad"
# RNA of a known amount that laboratories add to every cell.
SPIKED = re.compile(r"(?i)ercc-\d{5}\b")
# The name of the index of a table of cells.
PLACE = "cell in the file"
# Entries of the matrix that are read at a time.
PIECE = 10_000_000
# The most numbers in one table of sums, about 1.6 GB.
MOST = 200_000_000
SYMBOLS = (
    "feature_name", "gene_symbols", "gene_symbol", "gene_name", "gene_names", "symbol", "symbols",
    "gene_short_name", "hgnc_symbol", "features",
)  # fmt: skip


def sample(node):
    """Some of the entries of a matrix that aren't zero."""
    values = node["data"] if hasattr(node, "keys") else node
    count = values.shape[0]
    step = 25_000 if values.ndim == 1 else max(1, 25_000 // max(1, values.shape[1]))
    starts = sorted({int(i * max(0, count - step) / 7) for i in range(8)})
    found = [np.ravel(values[s : s + step]) for s in starts] if count else [np.zeros(0)]
    found = np.concatenate(found).astype(float)
    return found[found != 0]


def benjamini(p):
    """Adjusted p-values for a false discovery rate."""
    p = np.asarray(p, dtype=float)
    out, known = np.full(len(p), np.nan), np.isfinite(p)
    order = np.argsort(p[known])
    ranked = p[known][order] * known.sum() / np.arange(1, known.sum() + 1)
    back = np.empty(known.sum())
    back[order] = np.minimum.accumulate(ranked[::-1])[::-1].clip(max=1)
    out[known] = back
    return out


def listed(names):
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def several(names):
    return [names] if isinstance(names, str) else list(names or ())


class Study(solvio_v3.Study):
    """Reads tables and single-cell files, runs methods and writes out/result.json."""

    def __init__(self):
        super().__init__()
        # The genes of each single-cell file: their IDs, and the symbol of each ID.
        self.genes, self.symbol_of = {}, {}
        # For each table with a row per donor: the row of every cell, and which rows were used.
        self.made = {}
        # What a row of the table in use stands for.
        self.unit = None

    # Reading

    def exclude(self, table, drop, reason):
        try:
            return super().exclude(table, drop, reason)
        except Problem as exc:
            raise Problem(str(exc).replace("from read.", "from read or cells.")) from None

    def read(self, name):
        """Read a CSV or TSV from in/, or the cells of a single-cell file."""
        return self.cells(name) if str(name).lower().endswith(CELLS) else super().read(name)

    def cells(self, name, maps=()):
        """The labels of every cell of an .h5ad file, one row per cell. Its genes stay in the file.

        maps adds the first two axes of stored maps, such as "X_umap", as X_umap_1 and X_umap_2.
        """
        import anndata
        import h5py

        name = Path(name).name
        with h5py.File(Path("in") / name) as file:
            try:
                table, genes = anndata.io.read_elem(file["obs"]), self._genes(file)
                if not isinstance(table, pd.DataFrame) or not isinstance(genes, pd.DataFrame):
                    raise ValueError
            except Exception:
                # Older versions of AnnData stored their tables another way.
                old = anndata.read_h5ad(Path("in") / name, backed="r")
                table, genes = old.obs, old.raw.var if old.raw is not None else old.var
            # The number of a cell in the file. The name shows later that nobody numbered the rows again.
            table.index = pd.RangeIndex(len(table), name=PLACE)
            table.columns = [" ".join(str(c).split())[:120] for c in table]
            for column in table:
                if isinstance(table[column].dtype, pd.CategoricalDtype):
                    # A group of a filtered table that has no cells left would be in the way.
                    words = table[column].astype(object)
                    number = pd.api.types.is_numeric_dtype(table[column].cat.categories)
                    table[column] = pd.to_numeric(words) if number else words
                if table[column].dtype == object:
                    blank = table[column].map(lambda v: str(v).strip().lower() in BLANK)
                    table[column] = table[column].mask(blank)
            self.files[name], self.columns[name] = len(table), set(table.columns)
            self.excluded[name], self.names[name] = [], {}
            self.source_files[name] = table.copy()
            for key in several(maps):
                if f"obsm/{key}" not in file:
                    known = ", ".join(file.get("obsm", ())) or "none"
                    raise Problem(f"{name} has no map named {key!r}. It has: {known}.")
                points = np.asarray(file[f"obsm/{key}"][:, :2], dtype=float)
                table[f"{key}_1"], table[f"{key}_2"] = points[:, 0], points[:, 1]
        ids = [str(g) for g in genes.index]
        lower = {str(c).lower(): c for c in genes}
        column = next((lower[s] for s in SYMBOLS if s in lower), None)
        words = [str(v) for v in genes[column]] if column is not None else ids
        # Two rows with one name would become two columns with one name.
        ids = list(anndata.utils.make_index_unique(pd.Index(ids)))
        self.genes[name] = ids
        known = zip(ids, words, strict=True)
        self.symbol_of |= {i: w for i, w in known if w != i and w.lower() not in ("", *MISSING)}
        table.attrs["file"] = name
        return table

    @staticmethod
    def _genes(file):
        import anndata

        return anndata.io.read_elem(file["raw/var" if "raw/var" in file else "var"])

    @staticmethod
    def _matrix_of(file, raw):
        """The matrix with raw counts, or the one with normalized values."""
        layers = ["layers/" + k for k in file.get("layers", ())]
        paths = [p for p in ("raw/X", "X", *layers) if p in file]
        whole = []
        for path in paths:
            values = sample(file[path])
            counts = len(values) and values.min() >= 0 and (values == np.round(values)).all()
            if counts and values.max() > 1:
                whole.append(path)
            elif not raw and path != "raw/X" and len(values):
                return path
        named = [p for p in whole if any(w in p.lower() for w in ("count", "raw", "umi"))]
        return (named or whole or [None])[0]

    def _pieces(self, node):
        """The entries of a matrix as cells, genes and values, a piece at a time."""
        if not hasattr(node, "keys"):
            step = max(1, PIECE // max(1, node.shape[1]))
            for start in range(0, node.shape[0], step):
                block = np.asarray(node[start : start + step], dtype=float)
                at, gene = np.nonzero(block)
                yield at + start, gene, block[at, gene]
            return
        ends = node["indptr"][:]
        kind = node.attrs.get("encoding-type", node.attrs.get("h5sparse_format", "csr"))
        kind = kind.decode() if isinstance(kind, bytes) else str(kind)
        data, indices = node["data"], node["indices"]
        for start in range(0, int(ends[-1]), PIECE):
            stop = min(start + PIECE, int(ends[-1]))
            # Which row, or which column, each entry of this piece belongs to.
            first = np.searchsorted(ends, start, side="right") - 1
            last = np.searchsorted(ends, stop, side="left")
            edges = np.clip(ends[first : last + 1], start, stop)
            major = np.repeat(np.arange(first, last), np.diff(edges))
            minor, values = indices[start:stop], data[start:stop]
            yield (major, minor, values) if "csr" in kind else (minor, major, values)

    def _added(self, name, rows, count, raw=True):
        """The sum of every gene over the cells of each row. A cell with row -1 is left out."""
        import h5py

        with h5py.File(Path("in") / name) as file:
            path = self._matrix_of(file, raw)
            if path is None:
                raise Problem(
                    f"{name} holds no raw counts, only normalized values. Use mean=True and then "
                    "differential, and say so in the answer."
                )
            if path == "raw/X" or "raw/var" not in file:
                genes = self.genes[name]
            else:
                import anndata

                genes = list(map(str, anndata.io.read_elem(file["var"]).index))
            size = len(genes)
            if count * size > MOST:
                raise Problem(
                    f"{count:,} rows of {size:,} genes are too many at once. Give per_donor the "
                    "cells of one cell type at a time."
                )
            total = np.zeros(count * size)
            for cell, gene, values in self._pieces(file[path]):
                at = rows[cell]
                keep = at >= 0
                if not keep.all():
                    at, gene, values = at[keep], gene[keep], values[keep]
                if len(at):
                    place = at.astype(np.int64) * size + gene
                    total += np.bincount(place, weights=values, minlength=len(total))
        return total.reshape(count, size), genes, path

    def _file_of(self, cells):
        """The file of a table of cells, after making sure that its rows can still be found there."""
        name = cells.attrs.get("file")
        if name not in self.genes:
            raise Problem("Give this a table from s.cells, as it is or with fewer rows.")
        if cells.index.name != PLACE or not cells.index.is_unique:
            raise Problem(
                "The rows of this table were numbered again, for example by reset_index or merge, so its "
                "cells can't be found in the file. Filter the table from s.cells and keep its index. To "
                "add a column, use map, as in c['new'] = c['old'].map(...)."
            )
        return name

    # One row per donor

    def _donors(self, cells, patient, by, keep):
        """The donor, and the cell type if asked, of every cell, with the columns to keep."""
        name = self._file_of(cells)
        for column in (patient, *by, *keep):
            if column not in cells:
                raise Problem(f"There is no column named {column!r}.")
        cells = cells[cells[[patient, *by]].notna().all(axis=1)]
        if not len(cells):
            raise Problem("No cells are left.")
        donors, varies = cells.groupby(patient, observed=True), []
        for column in keep:
            if donors[column].nunique(dropna=False).max() > 1:
                varies.append(column)
        if varies:
            self.note(
                f"{' and '.join(varies)} differ{'s' * (len(varies) == 1)} between the cells of one "
                f"{patient}, so each has a row for every value. Put {patient} in adjust."
            )
        return name, cells, [patient, *by, *varies], [c for c in keep if c not in varies]

    def per_donor(self, cells, patient, by=None, keep=(), least=10, mean=False):
        """One row per donor, or per donor and cell type, with the raw counts of its cells added up.

        Return the table and its genes, for counts. With mean=True it holds the mean of the normalized
        values instead, for differential. A row needs at least this many cells.
        """
        by = several(by)
        keep = [c for c in several(keep) if c not in (patient, *by)]
        name, cells, keys, same = self._donors(cells, patient, by, keep)
        grouped = cells.groupby(keys, observed=True, sort=True)
        size, number = grouped.size(), grouped.ngroup()
        enough = (size >= least).to_numpy()
        if not enough.any():
            raise Problem(f"No {patient} has {least} cells. Lower least, or join cell types.")
        if not enough.all():
            what = f"{patient} and {' and '.join(keys[1:])}" if keys[1:] else patient
            self.note(f"{int((~enough).sum())} of {len(size)} rows for {what} had fewer than "
                      f"{least} cells and were left out.")  # fmt: skip
        place = np.where(enough, np.cumsum(enough) - 1, -1)
        rows = np.full(self.files[name], -1)
        rows[cells.index.to_numpy()] = place[number.to_numpy()]
        total, genes, path = self._added(name, rows, int(enough.sum()), raw=not mean)
        if mean:
            total /= size.to_numpy()[enough][:, None]
        measured = total.any(axis=0)
        added = np.array([bool(SPIKED.match(self.symbol_of.get(g, g))) for g in genes])
        if (added & measured).any():
            self.note(
                f"{int((added & measured).sum())} added controls (ERCC) aren't genes and were left out."
            )
            measured &= ~added
        genes = [g for g, m in zip(genes, measured, strict=True) if m]
        table = size[enough].rename("cells").reset_index()
        if clash := [c for c in (*table, *same) if c in set(genes)]:
            raise Problem(f"{clash[0]!r} is a gene and a column. Rename the column first.")
        for column in same:
            table[column] = table[patient].map(
                cells.groupby(patient, observed=True)[column].first()
            )
        table = pd.concat([table, pd.DataFrame(total[:, measured], columns=genes)], axis=1)
        key = f"{name} {len(self.made) + 1}"
        table.index = [f"{key} row {i + 1}" for i in range(len(table))]
        self.made[key] = dict(file=name, rows=rows, used=set())
        table.attrs.clear()
        table.attrs["unit"] = dict(key=key, patient=patient, by=keys[1:], least=int(least))
        if "per_donor" not in self.used:
            self.used.append("per_donor")
        few = size[enough]
        if (few < 10).any():
            self.note(
                f"{int((few < 10).sum())} of {len(few)} rows add up fewer than 10 cells, so their counts "
                f"are uncertain. The rows have between {int(few.min())} and {int(few.max()):,} cells."
            )
        what = "Normalized values were averaged" if mean else "Raw counts were added up"
        self.describe(f"{what} over the cells of each {' and '.join(keys)}, from {path}, so that "
                      f"every {patient} counts once. Each needed at least {least} cells.")  # fmt: skip
        print(f"One row per {' and '.join(keys)}: {len(table)} rows, {len(genes):,} genes")
        return table, genes

    def _one_each(self, table):
        """What a row of this table stands for, if per_donor made it. It has to be one donor."""
        unit = table.attrs.get("unit")
        if not unit or not set(table.index) <= set(self._rows_of(unit)):
            return None
        fixed = {}
        for column in unit["by"]:
            if column in table and table[column].nunique() == 1:
                fixed[column] = spelled(table[column].iloc[0])
        return dict(unit, fixed=fixed)

    def _rows_of(self, unit):
        rows = self.made[unit["key"]]["rows"]
        return [f"{unit['key']} row {i + 1}" for i in range(rows.max() + 1)]

    def _by_donor(self, method, table, features, group, high, low, adjust, *rest):
        unit = self._one_each(table)
        if unit is None:
            return method(table, features, group, high, low, adjust, *rest)
        used = table[table[group].map(spelled).isin([spelled(high), spelled(low)])]
        twice = used[unit["patient"]].duplicated().any()
        if twice and unit["patient"] not in several(adjust):
            raise Problem(
                f"Some {unit['patient']} have several rows. Choose one value of "
                f"{' or '.join(unit['by'])} first, or put {unit['patient']} in adjust."
            )
        self.made[unit["key"]]["used"] |= {int(i.rsplit(" ", 1)[1]) - 1 for i in used.index}
        self.unit = unit
        self.unit["fixed"].pop(group, None)
        try:
            return method(table, features, group, high, low, adjust, *rest)
        finally:
            self.unit = None

    def _design(self, table, group, high, low, adjust):
        """The rows to compare and their model. The second column is the comparison.

        Every label of a column in adjust gets its own term, so a label that only one row has takes
        that row out of the comparison. Ages written as text would do this to most rows.
        """
        chosen = None
        if group in table:
            chosen = table[group].map(lambda v: "" if pd.isna(v) else spelled(v)).isin([high, low])
        numbers = []
        for column in adjust if chosen is not None and chosen.any() else ():
            if column not in table or (cells := table.loc[chosen, column]).isna().any():
                continue  # The checks below name the problem.
            sizes = cells.map(spelled).value_counts()
            lone = int((sizes == 1).sum())
            number = pd.api.types.is_numeric_dtype(cells) and not pd.api.types.is_bool_dtype(cells)
            if number and (len(sizes) > 8 or lone > len(cells) / 4):
                numbers.append(column)
            elif lone > len(cells) / 4:
                way = "Join labels into a few groups, or leave the column out."
                if cells.map(spelled).str.contains(r"\d").all():
                    way = (
                        "If its labels hold a number, such as an age, make that a column first: "
                        f"table['number'] = table[{column!r}].astype(str).str.extract(r'(\\d+)')[0]"
                        ".astype(float)."
                    )
                raise Problem(
                    f"{column} has {len(sizes)} different labels in {len(cells)} rows, and {lone} rows "
                    f"are the only one with their label. Adjusting for it would take them out of the "
                    f"comparison. {way}"
                )
            elif lone:
                self.note(f"{lone} rows are the only one with their value of {column}, so they don't "
                          "count in the comparison.")  # fmt: skip
        labels = [c for c in adjust if c not in numbers]
        rows, treated, design = super()._design(table, group, high, low, labels)
        for column in numbers:
            values = rows[column].to_numpy(dtype=float)
            if values.std() > 0:
                design = np.column_stack([design, (values - values.mean()) / values.std(ddof=1)])
        if np.linalg.matrix_rank(design) < design.shape[1]:
            raise Problem(
                f"{group} can't be separated from {listed(adjust)}, because they change together. "
                "These data can't answer the question with this adjustment."
            )
        if len(rows) <= design.shape[1]:
            raise Problem("No samples are left to measure variation after the adjustment.")
        return rows, treated, design

    def counts(self, table, features, group, high, low, adjust=(), fdr=0.05, method="edger"):
        """Compare raw sequencing counts between two groups."""
        return self._by_donor(
            super().counts, table, features, group, high, low, adjust, fdr, method
        )

    def differential(self, table, features, group, high, low, adjust=(), fdr=0.05, scale=""):
        """Compare many features between two groups with moderated t-tests."""
        return self._by_donor(
            super().differential, table, features, group, high, low, adjust, fdr, scale
        )

    def _symbols(self, names):
        """The symbol of each gene, from the file if it has them."""
        found = {n: self.symbol_of[n] for n in names if n in self.symbol_of}
        return found or super()._symbols(names)

    def estimate(self, name, *values, **more):
        """Report a number. statistic is a pair such as ("t", 2.1)."""
        if self.unit and self.unit["fixed"]:
            name = f"{name}, {' and '.join(self.unit['fixed'].values())}"
        super().estimate(name, *values, **more)

    def group(self, label, where, n, each="", least=1):
        """Report the size of a group. n counts rows, or the different values of the column each."""
        fixed = {}
        if self.unit:
            each, least, fixed = self.unit["patient"], self.unit["least"], self.unit["fixed"]
        before = len(self.groups)
        super().group(label, where, n)
        if len(self.groups) == before or not each:
            return
        entry = self.groups.pop()
        if entry["where"]:
            entry.update(where={**fixed, **entry["where"]}, each=str(each), least=int(least))
        if fixed:
            entry["label"] += f", {' and '.join(fixed.values())}"
        if entry not in self.groups:
            self.groups.append(entry)

    # Other questions about cells

    def composition(self, cells, patient, by, group, high, low, adjust=()):
        """Compare the share of every cell type between two groups of donors.

        adjust names columns that describe donors, such as age or sex.
        """
        adjust = several(adjust)
        name, cells, keys, _ = self._donors(cells, patient, [by], [group, *adjust])
        if mixed := [c for c in adjust if c in keys]:
            raise Problem(
                f"{mixed[0]} differs between the cells of one {patient}, so leave it out."
            )
        if group in keys:
            raise Problem(
                f"{group} differs between the cells of one {patient}. Work out the shares of each "
                f"{patient} and {group} yourself, and compare them within each {patient}."
            )
        if "composition" not in self.used:
            self.used.append("composition")
        high, low = spelled(high), spelled(low)
        about = cells.groupby(patient, observed=True)[group].first().map(spelled)
        counted = pd.crosstab(cells[patient], cells[by])
        shares = 100 * counted.div(counted.sum(axis=1), axis=0)
        fit, more = None, f", adjusted for {listed(adjust)}" if adjust else ""
        if adjust:
            facts = cells.groupby(patient, observed=True)[[group, *adjust]].first()
            facts = facts.reindex(shares.index)
            # A donor without one of these values can't be adjusted for it.
            if lacking := int(facts[adjust].isna().any(axis=1).sum()):
                self.note(f"{lacking} {patient} lack {' or '.join(adjust)} and were left out of the "
                          "adjusted comparison.")  # fmt: skip
            facts = facts.dropna(subset=adjust)
            facts, _, fit = self._design(facts, group, high, low, adjust)
            shares = shares.loc[facts.index]
            if np.diag(fit @ np.linalg.pinv(fit)).max() > 0.999:
                raise Problem(f"Some value of {' or '.join(adjust)} belongs to one {patient} only. Join "
                              "such values, or leave the column out.")  # fmt: skip
            about = about.loc[facts.index]
        sides = [shares[about.reindex(shares.index) == v] for v in (high, low)]
        for word, side in zip((high, low), sides, strict=True):
            if len(side) < 2:
                raise Problem(
                    f"{group} has {len(side)} {patient} with {word!r}. At least 2 are needed."
                )
            self.group(f"{group}: {word}", {group: word}, len(side), each=patient)
        rows = np.full(self.files[name], -1)
        chosen = cells[patient].map(about.to_dict()).isin([high, low]).to_numpy()
        rows[cells.index.to_numpy()[chosen]] = 0
        self.made[f"{name} {len(self.made) + 1}"] = dict(file=name, rows=rows, used={0})
        found = []
        for kind in shares:
            a, b = (side[kind].to_numpy() for side in sides)
            change, *test = a.mean() - b.mean(), np.nan, np.nan, np.nan, np.nan
            if a.std() + b.std() > 0 and adjust:
                model = sm.OLS(shares[kind].to_numpy(), fit).fit(cov_type="HC3", use_t=True)
                change = model.params[1]
                test = [*model.conf_int()[1], model.tvalues[1], model.pvalues[1]]
            elif a.std() + b.std() > 0:
                welch = stats.ttest_ind(a, b, equal_var=False)
                test = [*welch.confidence_interval(), welch.statistic, welch.pvalue]
            found.append(
                dict(kind=spelled(kind), high=a.mean(), low=b.mean(), change=change, start=test[0],
                     end=test[1], t=test[2], p=test[3])
            )  # fmt: skip
        found = pd.DataFrame(found)
        found["adjusted_p"] = benjamini(found["p"])
        found = found.sort_values("p", ignore_index=True)
        for r in found.head(25).itertuples():
            self.estimate(
                f"Share of {r.kind}, {high} minus {low}{more}", r.change, low=r.start, high=r.end, p=r.p,
                null=0, statistic=("t", r.t), unit="percentage points", shuffle=[group],
                how=f"Mean share of each {patient}'s cells: {r.high:.1f}% and {r.low:.1f}%"
                f"{', before the adjustment' if adjust else ''}. "
                f"Corrected p = {r.adjusted_p:.2g} for {len(found)} cell types.",
            )  # fmt: skip
        self.describe(
            f"The share of each {by} was worked out for every {patient}. "
            + (
                f"A linear model with one row for each {patient} and robust standard errors (HC3) "
                f"compared the shares between {high} and {low}{more}. "
                if adjust
                else f"Welch's t-test compared the shares between {high} and {low}. "
            )
            + "Benjamini-Hochberg correction for the number of cell types."
        )
        self.note(
            "Shares add up to 100%, so a rise in one cell type lowers the others. How cells were "
            "collected and sorted also changes them."
        )
        # The dots are the same with and without an adjustment.
        if not any(o["path"] == "shares.png" for o in self.outputs):
            self._shares_figure(found, sides, high, low, by)
        out = found.rename(columns=dict(kind=by, high=f"mean_{high}", low=f"mean_{low}"))
        self.csv(out, "shares_adjusted.csv" if adjust else "shares.csv",
                 f"Mean share of each {by} in %, and the difference{more}.")  # fmt: skip
        table = shares.reset_index()
        table.columns = [str(c) for c in table]
        table[group] = table[patient].map(about.to_dict())
        return table

    def _shares_figure(self, found, sides, high, low, by):
        kinds = list(found["kind"][:16])
        fig, axis = plt.subplots(figsize=(7.5, 1.2 + 0.42 * len(kinds)))
        random = np.random.default_rng(0)
        for side, word, color, at in zip(sides, (high, low), ("#D55E00", "#0072B2"), (-0.16, 0.16),
                                         strict=True):  # fmt: skip
            named = {spelled(c): side[c].to_numpy() for c in side}
            for i, kind in enumerate(kinds):
                y = i + at + random.uniform(-0.06, 0.06, len(side))
                axis.scatter(named[kind], y, s=22, color=color, alpha=0.75, linewidth=0,
                             label=f"{word} (n = {len(side)})" if not i else None)  # fmt: skip
                axis.plot(
                    [named[kind].mean()] * 2, [i + at - 0.13, i + at + 0.13], color=color, lw=2.5
                )
        axis.set_yticks(range(len(kinds)), kinds)
        axis.invert_yaxis()
        axis.set_xlabel("Share of a donor's cells (%)")
        axis.spines[["top", "right"]].set_visible(False)
        axis.legend(frameon=False, loc="upper left", bbox_to_anchor=(1, 1))
        self.figure(fig, "shares.png", f"Share of each {by}. Every dot is one donor, and bars show "
                    "the means.")  # fmt: skip

    def expression(self, cells, genes):
        """Add columns with the expression of a few genes, by symbol or ID, to a table of cells.

        The values are log(1 + counts per 10,000), from the raw counts. A file without raw counts
        gives its normalized values as they are.
        """
        import h5py

        name = self._file_of(cells)
        genes = several(genes)
        with h5py.File(Path("in") / name) as file:
            path = self._matrix_of(file, True)
            counted = path is not None
            path = path or self._matrix_of(file, False)
            ids = self.genes[name]
            if path != "raw/X" and "raw/var" in file:
                import anndata

                ids = list(map(str, anndata.io.read_elem(file["var"]).index))
            words = {self.symbol_of.get(g, g).lower(): i for i, g in reversed(list(enumerate(ids)))}
            words |= {g.lower(): i for i, g in enumerate(ids)}
            if absent := [g for g in genes if g.lower() not in words]:
                raise Problem(f"These genes are not in {name}: {', '.join(absent[:8])}.")
            wanted = np.full(len(ids), -1)
            wanted[[words[g.lower()] for g in genes]] = range(len(genes))
            found = np.zeros((self.files[name], len(genes)))
            size = np.zeros(self.files[name])
            for cell, gene, values in self._pieces(file[path]):
                size += np.bincount(cell, weights=values, minlength=len(size))
                at = wanted[gene]
                keep = at >= 0
                np.add.at(found, (cell[keep], at[keep]), values[keep])
        if counted:
            found = np.log1p(1e4 * found / np.maximum(size, 1)[:, None])
        made = pd.DataFrame(found[cells.index.to_numpy()], columns=genes, index=cells.index)
        out = pd.concat([cells.drop(columns=[g for g in genes if g in cells]), made], axis=1)
        out.attrs["file"] = name
        return out

    def save(self):
        """Write out/result.json. Call this last."""
        for name in self.genes:
            mine = [m for m in self.made.values() if m["file"] == name]
            if not mine:
                continue
            seen = np.zeros(self.files[name], dtype=bool)
            for m in mine:
                # A table that no method compared was used by the program itself.
                rows = m["rows"]
                seen |= np.isin(rows, list(m["used"])) if m["used"] else rows >= 0
            rest = self.files[name] - sum(e["n"] for e in self.excluded[name]) - int(seen.sum())
            if rest > 0:
                reason = "in another group or cell type, or too few cells of one donor"
                self.excluded[name].append(dict(reason=reason, n=rest))
        super().save()
