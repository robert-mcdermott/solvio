"""Solvio's tested methods for generated programs, version 2.

This adds two methods. counts compares groups of raw sequencing counts with edgeR, DESeq2 or
limma-voom. enriched finds the biological processes, or other sets, that a list of genes shares.
Everything else comes from version 1, which Solvio sends along as in/solvio_v1.py. A released
version never changes, so saved programs keep giving the same result.
"""

import re
import sqlite3
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import solvio_v1
from scipy import stats
from solvio_v1 import Problem, shown, spelled

VERSION = 2
# Human genes and the Gene Ontology, from the R packages org.Hs.eg.db and GO.db.
ANNOTATION = Path("/usr/lib/R/site-library")
KINDS = {"BP": "biological processes", "MF": "molecular functions", "CC": "cellular components"}
IDS = {
    "Ensembl IDs": "SELECT ensembl_id, MIN(_id) FROM ensembl GROUP BY 1",
    "gene symbols": "SELECT symbol, MIN(_id) FROM gene_info GROUP BY 1",
    "Entrez IDs": "SELECT gene_id, _id FROM genes",
}
SMALLEST, LARGEST = 10, 500

# Reads and writes plain numbers, so that no label or column name reaches R. The second column of
# the design is the comparison. Returns the columns of FOUND for every gene, blank if not tested.
HEAD = """
a <- commandArgs(TRUE); n <- as.integer(a[2:4]); fdr <- as.numeric(a[5])
load <- function(name, r, c) matrix(readBin(file.path(a[1], name), "double", r * c), r)
k <- load("counts", n[1], n[2]); x <- load("design", n[2], n[3])
colnames(x) <- paste0("v", seq_len(n[3])); rownames(k) <- seq_len(n[1])
colnames(k) <- rownames(x) <- paste0("s", seq_len(n[2])); out <- matrix(NA_real_, n[1], 6)
"""
FILTER = """
suppressPackageStartupMessages(library(edgeR))
y <- DGEList(k); keep <- filterByExpr(y, x); if (sum(keep) < 10) stop("SOLVIO few genes")
y <- calcNormFactors(y[keep, , keep.lib.sizes = FALSE])
"""
RECIPES = {
    "edger": FILTER
    + """
r <- glmQLFTest(glmQLFit(estimateDisp(y, x), x, robust = TRUE), coef = 2); t <- r$table
out[keep, ] <- cbind(t$logCPM, t$logFC, sign(t$logFC) * sqrt(t$F), r$df.total, t$PValue,
                     p.adjust(t$PValue, "BH"))
""",
    "voom": FILTER
    + """
r <- eBayes(lmFit(voom(y, x), x), robust = TRUE)
out[keep, ] <- cbind(r$Amean, r$coefficients[, 2], r$t[, 2], r$df.total, r$p.value[, 2],
                     p.adjust(r$p.value[, 2], "BH"))
""",
    "deseq2": """
suppressPackageStartupMessages(library(DESeq2))
keep <- rowSums(k) >= 10; if (sum(keep) < 10) stop("SOLVIO few genes")
d <- DESeqDataSetFromMatrix(round(k[keep, ]), data.frame(row.names = colnames(k), s = colnames(k)), x)
r <- results(suppressMessages(DESeq(d, quiet = TRUE)), name = "v2", alpha = fdr)
out[keep, ] <- cbind(log2(r$baseMean), r$log2FoldChange, r$stat, Inf, r$pvalue, r$padj)
""",
}
# How to undo each common logarithm.
LOGS = {
    "log2(value + 1)": lambda v: np.exp2(v) - 1,
    "log2(value)": np.exp2,
    "log10(value + 1)": lambda v: 10.0**v - 1,
    "log10(value)": lambda v: 10.0**v,
    "ln(value + 1)": np.expm1,
    "ln(value)": np.exp,
}
TAIL = '\nwriteBin(as.vector(out), file.path(a[1], "found"))\n'
FEW = "too few counts to test, or an extreme count in one sample"
FOUND = ["mean", "fold", "statistic", "df", "p", "adjusted_p"]
SAID = {
    "edger": ("edgeR", "edgeR", "quasi-likelihood F-tests of a negative binomial model",
              "The t statistic is the signed root of F, and the interval follows from it."),
    "voom": ("limma-voom", "edgeR", "moderated t-tests of a linear model with voom weights", ""),
    "deseq2": ("DESeq2", "DESeq2", "Wald tests of a negative binomial model",
               "The fold changes are not shrunk."),
}  # fmt: skip


class Study(solvio_v1.Study):
    """Reads tables, runs methods and writes out/result.json."""

    def __init__(self):
        super().__init__()
        # The columns of each file that name its rows, and the genes that were never tested.
        self.names, self.untested = {}, {}
        # IDs of excluded rows, and columns that hold the same IDs under two names.
        self.gone, self.alias = defaultdict(set), defaultdict(set)
        # Every number that was read or made, with its scale, to recognize logged values later.
        self.pools, self.scale = [], ""

    def read(self, name):
        """Read a CSV or TSV from in/ and count its rows."""
        table = super().read(name)
        if b"none" in (Path("in") / table.attrs["file"]).read_bytes().lower():
            # Among words, "none" names a group, such as a dose. Among numbers it is a blank.
            missing, solvio_v1.MISSING = (
                solvio_v1.MISSING,
                [m for m in solvio_v1.MISSING if m != "none"],
            )
            try:
                words = super().read(name)
            finally:
                solvio_v1.MISSING = missing
            for column in table:
                if not pd.api.types.is_numeric_dtype(table[column]):
                    table[column] = words[column]
        self.names[table.attrs["file"]] = {
            c: set(table[c].map(spelled)) for c in table.columns[:30] if table[c].is_unique
        }
        self.pools.append(("", table.select_dtypes("number").to_numpy(dtype=float, copy=True)))
        return table

    def exclude(self, table, mask, reason):
        """Drop the rows where mask is true and record why, before or after joining."""
        drop = np.asarray(pd.Series(mask).fillna(False), dtype=bool)
        if len(drop) != len(table):
            raise Problem("The mask must have one entry for each row of the table.")
        file = table.attrs.get("file")
        if file in self.files and self.columns[file] & set(table.columns):
            for column in self.names[file]:
                if column in table:
                    self.gone[column] |= set(table[column][drop].map(spelled))
            return super().exclude(table, drop, reason)
        known = False
        for name, columns in self.names.items():
            ids = self._ids(table, columns)
            if ids is None:
                continue
            known = True
            # A patient with several visits stays until the last visit goes.
            if lost := set(ids[drop]) - set(ids[~drop]):
                self.excluded[name].append(dict(reason=str(reason), n=len(lost)))
        if drop.any() and not known:
            raise Problem(
                "Solvio can't tell which rows of the files these are. Use exclude on a table from read."
            )
        kept = table.loc[~drop].copy()
        kept.attrs.clear()
        return kept

    def _ids(self, table, columns):
        """The IDs in a table that name the rows of a file, or None."""
        for column, values in columns.items():
            for name in (column, *sorted(self.alias[column])):
                if name in table:
                    ids = table[name].map(spelled)
                    if set(ids) <= values:
                        return ids.to_numpy(dtype=object)
        return None

    def join(self, table, sheet, on, other=None):
        """Add the columns of a sample sheet. Samples that were excluded need no partner."""
        other = other or on
        left, right = table[on].map(spelled), sheet[other].map(spelled)
        table = self._partners(table, left, right, other)
        sheet = self._partners(sheet, right, left, on)
        self.alias[other].add(on)
        joined = super().join(table, sheet, on, other)
        joined.attrs.clear()
        return joined

    def _partners(self, table, mine, theirs, column):
        """Leave out the rows whose partner was excluded from the other table."""
        drop = (mine.isin(self.gone[column]) & ~mine.isin(set(theirs))).to_numpy()
        if not drop.any():
            return table
        file = table.attrs.get("file")
        if file in self.files and self.columns[file] & set(table.columns):
            return super().exclude(table, drop, "excluded from the other file")
        return table.loc[~drop]

    def save(self):
        """Write out/result.json. Call this last."""
        super().save()
        print("Tested methods that ran:", ", ".join(dict.fromkeys(self.used)))

    def turn(self, table, names, into="sample"):
        """Turn a table with one row per feature into one row per sample."""
        turned = super().turn(table, names, into)
        turned.attrs.clear()
        return turned

    def _leave_out(self, features, tested):
        """Count untested genes as excluded rows, if a file has one row for each gene."""
        left = {spelled(f) for f, t in zip(features, tested, strict=True) if not t}
        for name, columns in self.names.items():
            if any(len(c) > 1 and c >= {spelled(f) for f in features} for c in columns.values()):
                before, entry = self.untested.get(name, (left, dict(reason=FEW, n=0)))
                left &= before
                entry["n"] = len(left)
                if left and entry not in self.excluded[name]:
                    self.excluded[name].append(entry)
                elif not left and entry in self.excluded[name]:
                    self.excluded[name].remove(entry)
                self.untested[name] = left, entry
                return True
        return False

    @staticmethod
    def _raw(values):
        """Whether these are whole numbers over a wide range, as sequencing counts are."""
        full = values[~np.isnan(values)]
        return bool(
            len(full) and full.min() >= 0 and full.max() > 50 and (full == np.round(full)).all()
        )

    def log_cpm(self, table, features, prior=2.0):
        """Log2 counts per million, for a map or a heatmap of raw sequencing counts."""
        listed = {spelled(f) for f in features}
        # A study has more genes than samples, and a sheet that was read lists the samples in its rows.
        sheet = len(table) > len(listed) and any(
            len(c & listed) > max(3, 0.8 * len(listed))
            for s in self.names.values()
            for c in s.values()
        )
        if sheet or len(table) > max(1000, 10 * len(listed)):
            # Scaling each gene to a million would look plausible and be wrong.
            raise Problem(
                "This table has a row for each gene and a column for each sample. Turn it first, with "
                "d = s.turn(table, the gene column), and then give log_cpm the genes."
            )
        values = table[list(features)].to_numpy(dtype=float)
        if np.isnan(values).any() or (values < 0).any():
            raise Problem("Counts can't be blank or negative.")
        size = values.sum(axis=1)
        if size.min() == 0:
            raise Problem(f"{int((size == 0).sum())} samples have no counts. Exclude them first.")
        if size.max() > 3 * size.min():
            self.note(
                f"The largest library has {size.max() / size.min():.1f} times the counts of the "
                "smallest. Samples can differ in a map or heatmap for that reason alone."
            )
        add = prior * size / size.mean()
        logged = np.log2((values + add[:, None]) / (size + 2 * add)[:, None] * 1e6)
        self.pools.append(("log2 counts per million", logged.copy()))
        made = pd.DataFrame(logged, columns=list(features), index=table.index)
        return pd.concat([table.drop(columns=list(features)), made], axis=1)

    def _scaled(self, values):
        """The scale of these values, if they were read, or are a plain logarithm of values read."""
        seen = values[np.isfinite(values) & (values != 0)]
        seen = seen[:: max(1, len(seen) // 500)]
        if not len(seen):
            return ""
        for label, pool in self.pools:
            pool = np.unique(pool[np.isfinite(pool)])
            if not len(pool):
                continue
            for name, undo in ((label, lambda v: v), *LOGS.items()):
                with np.errstate(over="ignore"):
                    v = undo(seen)
                at = np.searchsorted(pool, v).clip(1, max(1, len(pool) - 1))
                near = np.minimum(abs(pool[at - 1] - v), abs(pool[at.clip(max=len(pool) - 1)] - v))
                if (near <= 1e-9 * abs(v)).mean() > 0.95:
                    return name
        return ""

    def _volcano(self, effect, p, hit, names, order, label, fdr):
        label = f"in {self.scale}, {label}" if self.scale else label
        return super()._volcano(effect, p, hit, names, order, label, fdr)

    def differential(self, table, features, group, high, low, adjust=(), fdr=0.05, scale=""):
        """Compare many features on a log or similar scale between two groups.

        scale says how the values were made, such as "log2, centered on the median of each sample".
        A plain logarithm of values from a file needs no scale.
        """
        features = [f for f in dict.fromkeys(features) if f in table]
        numbers = table[features].select_dtypes("number")
        if self._raw(numbers.to_numpy(dtype=float)):
            raise Problem("These look like raw counts. Use counts, which takes the same arguments.")
        self.scale = scale or self._scaled(numbers.to_numpy(dtype=float))
        before, label = len(self.estimates), f", {high} minus {low}"
        try:
            found = super().differential(table, features, group, high, low, adjust, fdr)
        finally:
            kept, self.scale = self.scale, ""
        if kept:
            # Without it, a reader or a second program can't tell a ratio from a difference.
            self.describe(f"The values compared are {kept}.")
            for e in self.estimates[before:]:
                if e["name"].endswith(label):
                    e["name"] = f"{e['name'][: -len(label)]}, difference in {kept}{label}"
        return found

    def _design(self, table, group, high, low, adjust):
        """The rows to compare and their model. The second column is the comparison."""
        for column in (group, *adjust):
            if column not in table:
                raise Problem(f"There is no column named {column!r}.")
        words = table[group].map(lambda v: "" if pd.isna(v) else spelled(v))
        for name in (high, low):
            if (n := int((words == name).sum())) < 2:
                raise Problem(f"{group} has {n} samples with {name!r}. At least 2 are needed.")
        chosen = words.isin([high, low]).to_numpy()
        if (~chosen).any():
            self.note(
                f"{int((~chosen).sum())} samples with another or no value of {group} were not compared."
            )
        rows = table.loc[chosen]
        treated = (words[chosen] == high).to_numpy(dtype=float)
        parts = [np.ones(len(rows)), treated]
        for column in adjust:
            cells = rows[column]
            if cells.isna().any():
                raise Problem(
                    f"{column} is blank in {int(cells.isna().sum())} samples. Exclude them first."
                )
            if pd.api.types.is_numeric_dtype(cells) and cells.nunique() > 8:
                parts.append(((cells - cells.mean()) / cells.std()).to_numpy(dtype=float))
            else:
                levels = sorted(cells.map(spelled).unique())
                parts += [(cells.map(spelled) == v).to_numpy(dtype=float) for v in levels[1:]]
        design = np.stack(parts, axis=1)
        if np.linalg.matrix_rank(design) < design.shape[1]:
            raise Problem(
                f"{group} can't be separated from {' and '.join(adjust)}, because they change "
                "together. These data can't answer the question with this adjustment."
            )
        if len(rows) <= design.shape[1]:
            raise Problem("No samples are left to measure variation after the adjustment.")
        return rows, treated, design

    def counts(self, table, features, group, high, low, adjust=(), fdr=0.05, method="edger"):
        """Compare raw sequencing counts between two groups, one gene at a time."""
        method = str(method).lower().replace("limma-", "").replace("limma", "voom")
        if method not in RECIPES:
            raise Problem(f"method must be one of {', '.join(RECIPES)}.")
        self.used.append("counts")
        self.given = len(table)
        adjust = self._list(adjust)
        features = [f for f in dict.fromkeys(features) if f not in [group, *adjust]]
        if absent := [f for f in features if f not in table]:
            raise Problem(f"These features are not in the table: {shown(absent)}.")
        if words := [f for f in features if not pd.api.types.is_numeric_dtype(table[f])]:
            raise Problem(f"These features are not numeric: {shown(words)}.")
        high, low = spelled(high), spelled(low)
        rows, treated, design = self._design(table, group, high, low, adjust)
        values = rows[features].to_numpy(dtype=float)
        size = values.sum(axis=1)
        if np.isnan(values).any() or (values < 0).any():
            raise Problem("Raw counts can't be blank or negative. Use differential for log values.")
        if (size == 0).any():
            raise Problem(f"{int((size == 0).sum())} samples have no counts. Exclude them first.")
        whole = values == np.round(values)
        if not whole.all():
            if values.max() < 50 or np.ptp(size) < 1e-3 * size.mean():
                raise Problem(
                    "These are not raw counts. They look like logged values or counts per million, "
                    "which a count model can't use. Use differential, on a log scale."
                )
            self.note(f"{(~whole).mean():.0%} of the counts are not whole numbers, as estimated "
                      "counts are.")  # fmt: skip
        found = self._r(method, values, design, fdr)
        tested = np.isfinite(found["p"]) & np.isfinite(found["fold"])
        if not tested.any():
            raise Problem("No gene has enough counts to test.")
        return self._report(found, tested, features, treated, group, high, low, adjust, fdr, method)

    @staticmethod
    def _r(method, values, design, fdr):
        """Run the packaged method in R."""
        package = SAID[method][1]
        size = [values.shape[1], values.shape[0], design.shape[1]]
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            # R stores a matrix by column, so genes by samples there is samples by genes here.
            (home / "counts").write_bytes(values.astype("<f8").tobytes())
            (home / "design").write_bytes(design.T.astype("<f8").tobytes())
            (home / "run.R").write_text(HEAD + RECIPES[method] + TAIL)
            command = [
                "Rscript",
                "--vanilla",
                str(home / "run.R"),
                folder,
                *map(str, size),
                str(fdr),
            ]
            try:
                done = subprocess.run(command, capture_output=True, text=True)
            except FileNotFoundError:
                raise Problem("R is not installed here, so counts can't run.") from None
            if done.returncode:
                if "SOLVIO few genes" in done.stderr:
                    raise Problem("Fewer than 10 genes have enough counts to test.")
                if "there is no package" in done.stderr:
                    raise Problem(
                        f"This worker's analysis image is older and has no {package}. Use log_cpm "
                        "and then differential, and say in a note that no count model was available."
                    )
                raise Problem(f"{package} stopped. {done.stderr.strip()[-600:]}")
            found = np.frombuffer((home / "found").read_bytes(), "<f8").reshape(len(FOUND), -1)
        return pd.DataFrame(dict(zip(FOUND, found, strict=True)))

    def _report(self, found, tested, features, treated, group, high, low, adjust, fdr, method):
        name, _, test, extra = SAID[method]
        names = [f for f, t in zip(features, tested, strict=True) if t]
        mean, fold, t, df, p, q = (found.loc[tested, c].to_numpy() for c in FOUND)
        with np.errstate(divide="ignore", invalid="ignore"):
            margin = np.abs(fold / t) * stats.t.ppf(0.975, df)
        hit = np.nan_to_num(q, nan=1.0) < fdr
        label = f"{high} minus {low}"
        also = f" after adjusting for {' and '.join(adjust)}" if adjust else ""
        self.group(f"{group}: {high}", {group: high}, int(treated.sum()))
        self.group(f"{group}: {low}", {group: low}, int(len(treated) - treated.sum()))
        self.describe(
            f"{name} compared the raw counts of {len(names):,} genes between {high} and {low}{also}, "
            f"with {test}. It allows for the size of each library. {extra} "
            f"Benjamini-Hochberg false discovery rate, {fdr:.0%}.".replace("  ", " ")
        )
        if not self._leave_out(features, tested) and len(names) < len(features):
            self.note(f"{len(features) - len(names):,} of {len(features):,} genes had {FEW}.")
        if (unsure := int(np.isnan(q).sum())) > 0:
            self.note(
                f"DESeq2 gave {unsure:,} genes with low counts no adjusted p-value. They can't be "
                "among the genes that differ."
            )
        if min(treated.sum(), len(treated) - treated.sum()) < 3:
            self.note("A group has only 2 samples, so many real differences will be missed.")
        overall, meant = None, ""
        if method == "deseq2":
            self.note(
                "DESeq2 can let through up to about twice the stated share of false findings when "
                "few genes change. edgeR keeps closer to it."
            )
        else:
            overall = float(q.min())
            meant = " The p-value is the smallest one after adjustment, a test of whether any gene differs."
        self.estimate(
            f"Genes that differ at a {fdr:.0%} false discovery rate", int(hit.sum()), p=overall,
            null=0, shuffle=[group], how=f"Of {len(names):,} tested, by {name}.{meant}",
        )  # fmt: skip
        for word, at in (("Higher", fold > 0), ("Lower", fold < 0)):
            self.estimate(
                f"{word} in {high}", int((hit & at).sum()), how="Of the genes that differ."
            )
        order = np.lexsort((-np.abs(t), p))
        symbols = self._symbols(names)
        full = [f"{symbols[n]} ({n})" if n in symbols else str(n) for n in names]
        for i in order[: 10 if hit.any() else 3]:
            adjusted = "none" if np.isnan(q[i]) else f"{q[i]:.2g}"
            self.estimate(
                f"{full[i]}, log2 fold change, {label}", fold[i], fold[i] - margin[i],
                fold[i] + margin[i], p=p[i], null=0,
                statistic=("z" if method == "deseq2" else "t", t[i]),
                how=f"{name}{', allowing for ' + ' and '.join(adjust) if adjust else ''}. Adjusted p = "
                f"{adjusted}. The p-value and interval shown are not adjusted.",
            )  # fmt: skip
        out = pd.DataFrame(
            dict(gene=names, mean_log2=mean, log2_fold_change=fold, low=fold - margin,
                 high=fold + margin, statistic=t, p=p, adjusted_p=q)
        ).iloc[order]  # fmt: skip
        if symbols:
            out.insert(1, "symbol", out["gene"].map(symbols).fillna(""))
        self.csv(out, "genes.csv", f"Every tested gene, {label}, most certain first.")
        shorter = [symbols.get(n, n) for n in names]
        self._volcano(fold, p, hit, shorter, order, f"log2 fold change, {label}", fdr)
        self.note(
            "Samples are treated as independent. Repeated samples of one subject need its ID in adjust."
        )
        return out.reset_index(drop=True)

    @staticmethod
    def _database(package, name):
        path = ANNOTATION / package / "extdata" / name
        return sqlite3.connect(f"file:{path}?immutable=1", uri=True) if path.is_file() else None

    @classmethod
    def _symbols(cls, names):
        """Gene symbols for human Ensembl IDs, to make a result easier to read."""
        plain = {n: re.sub(r"\.\d+$", "", str(n)) for n in names}
        if not any(re.fullmatch(r"ENSG\d{11}", v) for v in plain.values()):
            return {}
        human = cls._database("org.Hs.eg.db", "org.Hs.eg.sqlite")
        if not human:
            return {}
        known = dict(
            human.execute("SELECT ensembl_id, symbol FROM ensembl JOIN gene_info USING (_id)")
        )
        return {n: known[v] for n, v in plain.items() if v in known}

    @classmethod
    def _ontology(cls, background, kind):
        """The sets that each tested gene belongs to, by its number in the annotation."""
        human = cls._database("org.Hs.eg.db", "org.Hs.eg.sqlite")
        terms = cls._database("GO.db", "GO.sqlite")
        if not human or not terms:
            raise Problem(
                "This worker's analysis image is older and has no gene annotation. Attach a table of "
                "gene sets, or say that enrichment could not be tested."
            )
        plain = {g: re.sub(r"^(ENSG\d+)\.\d+$", r"\1", g) for g in background}
        found = {}
        for label, query in IDS.items():
            known = dict(human.execute(query))
            match = {g: known[v] for g, v in plain.items() if v in known}
            if len(match) > len(found):
                found, used = match, label
        if len(found) < 0.3 * len(plain):
            raise Problem(
                f"Only {len(found):,} of {len(plain):,} genes are known human genes. enriched needs "
                "human Ensembl IDs, Entrez IDs or symbols, or your own table of gene sets."
            )
        named = dict(terms.execute("SELECT go_id, term FROM go_term"))
        members, wanted = defaultdict(set), set(found.values())
        for gene, term in human.execute(f"SELECT DISTINCT _id, go_id FROM go_{kind.lower()}_all"):
            if gene in wanted:
                members[term].add(gene)
        return found, members, named, used

    def enriched(self, genes, background, name="Listed genes", sets="BP", fdr=0.05, shuffle=()):
        """Find the sets that hold more of the listed genes than chance would give.

        sets is BP, MF or CC of the Gene Ontology, or a DataFrame with a set and a gene in each row.
        """
        self.used.append("enriched")
        genes = {spelled(g) for g in genes}
        background = {spelled(g) for g in background}
        if stray := genes - background:
            raise Problem(
                f"{len(stray)} listed genes are not in the background, such as {shown(sorted(stray))}. "
                "Give every gene that was tested as the background."
            )
        if len(background) < 100:
            raise Problem("The background needs every gene that was tested, at least 100.")
        if len(genes) > 0.5 * len(background):
            raise Problem("The list holds most of the tested genes, so no set can stand out.")
        if isinstance(sets, pd.DataFrame):
            if sets.shape[1] != 2:
                raise Problem("Your own sets need two columns, the set and the gene.")
            found, members = {g: g for g in background}, defaultdict(set)
            for label, gene in sets.dropna().itertuples(index=False):
                if spelled(gene) in background:
                    members[spelled(label)].add(spelled(gene))
            named, kind, source = {}, "gene sets", "the attached sets"
        elif str(sets).upper() in KINDS:
            code = str(sets).upper()
            found, members, named, used = self._ontology(background, code)
            kind, source = KINDS[code], f"the Gene Ontology of July 2022, by human {used}"
        else:
            raise Problem(f"sets must be one of {', '.join(KINDS)}, or a table of your own sets.")
        if own := isinstance(sets, pd.DataFrame):
            # A few sets of one's own say nothing about the other genes, so those still count.
            universe, against = background, "every tested gene"
        else:
            universe = set().union(*members.values()) if members else set()
            against = "the tested genes with an annotation"
        listed = {found[g] for g in genes if g in found} & universe
        ids = [t for t, m in members.items() if SMALLEST <= len(m) <= LARGEST]
        if not ids:
            raise Problem(f"No set has {SMALLEST} to {LARGEST} of the tested genes.")
        size = np.array([len(members[t]) for t in ids])
        held = np.array([len(members[t] & listed) for t in ids])
        expected = size * len(listed) / len(universe)
        p = stats.hypergeom.sf(held - 1, len(universe), size, len(listed))
        q = stats.false_discovery_control(np.clip(p, 0, 1))
        fold = np.divide(held, expected, out=np.ones(len(ids)), where=expected > 0)
        hit = q < fdr
        self.describe(
            f"Over-representation of {kind} from {source}, among {len(listed):,} listed genes, with "
            f"one-sided hypergeometric tests. The background is {against} ({len(universe):,}), and "
            f"sets hold {SMALLEST} to {LARGEST} of them. Benjamini-Hochberg false discovery rate, "
            f"{fdr:.0%}."
        )
        self.estimate(
            f"{name}, number of enriched {kind} at a {fdr:.0%} false discovery rate", int(hit.sum()),
            null=0, p=float(q.min()), shuffle=shuffle,
            how=f"Of {len(ids):,} sets tested. Each set includes the genes of its narrower sets."
            if not own else f"Of {len(ids):,} sets tested.",
        )  # fmt: skip
        order = np.lexsort((-fold, p))
        words = [named.get(t, t) for t in ids]
        for i in order[:8] if hit.any() else []:
            if hit[i]:
                self.estimate(
                    f"{name}, fold enrichment, {words[i]}", fold[i], p=p[i], null=1,
                    how="Share of the listed genes in this set, divided by the share of the "
                    f"background, which is {against}. {held[i]} of {len(listed)} listed genes. Adjusted p = {q[i]:.2g}. "
                    "The p-value shown is not adjusted.",
                )  # fmt: skip
        back = defaultdict(list)
        for g in sorted(genes):
            if g in found:
                back[found[g]].append(g)
        symbols = self._symbols(genes)
        holds = [
            "; ".join(sorted(symbols.get(g, g) for m in members[ids[i]] & listed for g in back[m]))
            for i in order
        ]
        out = pd.DataFrame(
            dict(set=ids, name=words, tested_genes=size, listed_genes=held, expected=expected,
                 fold_enrichment=fold, p=p, adjusted_p=q)
        ).iloc[order]  # fmt: skip
        out["genes"] = holds
        self.outputs = [f for f in self.outputs if f["path"] != "enriched.csv"]
        self.csv(out, "enriched.csv", f"{name}: every set tested, most certain first.")
        if hit.any():
            self._bars(name, kind, [i for i in order if hit[i]][:12], words, held, size, q)
        self.note("Sets overlap, so several of them can describe the same genes.")
        return out.reset_index(drop=True)

    def _bars(self, name, kind, chosen, words, held, size, q):
        plt = solvio_v1.plt
        fig, axis = plt.subplots(figsize=(7.5, 0.6 + 0.34 * len(chosen)))
        height = [-np.log10(max(q[i], 1e-300)) for i in chosen]
        labels = [words[i] if len(words[i]) <= 58 else words[i][:55] + "…" for i in chosen]
        at = np.arange(len(chosen))
        axis.barh(at, height, color=solvio_v1.COLORS[0], height=0.72)
        for y, x, i in zip(at, height, chosen, strict=True):
            axis.text(x, y, f" {held[i]} of {size[i]}", va="center", fontsize=8)
        axis.set_yticks(at, labels, fontsize=8.5)
        axis.invert_yaxis()
        axis.margins(x=0.14)
        axis.set_xlabel("−log10 adjusted p-value")
        axis.spines[["top", "right"]].set_visible(False)
        self.figure(fig, "enriched.png", f"{name}: the most certain {kind}, with how many of their "
                    "tested genes are listed.")  # fmt: skip
