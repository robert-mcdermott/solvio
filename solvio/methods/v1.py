"""Solvio's tested methods for generated programs, version 1.

Solvio places this file beside the inputs of a run as in/solvio_v1.py. It needs only the
packages of the analysis image. A released version never changes, so saved programs keep giving the
same result. Put changes in a new version.
"""

import csv
import io
import json
import math
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import linalg, optimize, special, stats

VERSION = 1
MISSING = ["", "na", "n/a", "nan", "null", "none", ".", "-", "#n/a"]
# Distinct for color-blind readers.
COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#7F3C8D", "#8C8C8C"]
MARKS = ["o", "s", "^", "D", "v", "P", "X", "*"]
SEED = 20260
PERMUTATIONS = 999
# Up to this many components describe a table. Smaller ones hold noise.
COMPONENTS = 100
SAMPLED = 2000


class Problem(ValueError):
    """The data or the call can't support this method. The message says what to do."""


def plain(value):
    """A number for JSON, or None where there is no value."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def spelled(value):
    """A group label as the file writes it. pandas turns the code 1 into 1.0 beside a blank."""
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    return str(value)


def scaling(scale):
    """Part of every definition that depends on it, so that another program can match it."""
    return (
        "Each feature is scaled to equal variance first."
        if scale
        else "Features are centred and not scaled."
    )


def shown(values, limit=4):
    values = [str(v) for v in values]
    return ", ".join(values[:limit]) + (
        f" and {len(values) - limit} more" if len(values) > limit else ""
    )


class Study:
    """Reads tables, runs methods and writes out/result.json."""

    def __init__(self):
        self.files = {}
        self.columns = {}
        self.excluded = {}
        # The size of the last table that a method received.
        self.given = None
        self.methods, self.used = [], []
        self.groups, self.estimates, self.requirements = [], [], []
        self.assumptions, self.outputs = [], []

    # Reading and recording

    def read(self, name):
        """Read a CSV or TSV from in/ and count its rows."""
        name = Path(name).name
        data = (Path("in") / name).read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        first = next((line for line in text.splitlines() if line.strip()), "")
        mark = "\t" if first.count("\t") > first.count(",") else ","
        rows = [
            r
            for r in csv.reader(io.StringIO(text, newline=""), delimiter=mark)
            if r and (len(r) > 1 or r[0].strip())
        ]
        start = next(i for i, r in enumerate(rows) if any(c.strip() for c in r))
        header = [" ".join(label.split())[:120] for label in rows[start]]
        body = [(r + [""] * len(header))[: len(header)] for r in rows[start + 1 :]]
        table = pd.DataFrame(body, columns=header, dtype=object)
        if not table.columns.is_unique:
            twice = header[next(i for i, h in enumerate(header) if h in header[:i])]
            raise Problem(f"{name} has more than one column named {twice!r}. Read it with pandas.")
        made = {}
        for column in table.columns:
            cells = table[column].str.strip()
            cells = cells.mask(cells.str.lower().isin(MISSING))
            numbers = pd.to_numeric(cells, errors="coerce")
            made[column] = numbers if (numbers.notna() == cells.notna()).all() else cells
        table = pd.DataFrame(made)
        self.files[name] = len(table)
        self.columns[name] = set(table.columns)
        self.excluded[name] = []
        table.attrs["file"] = name
        return table

    def exclude(self, table, mask, reason):
        """Drop the rows where mask is true and record why."""
        name = table.attrs.get("file")
        if name not in self.files:
            raise Problem("exclude needs a table from read, before joining or turning it.")
        drop = np.asarray(pd.Series(mask).fillna(False), dtype=bool)
        if len(drop) != len(table):
            raise Problem("The mask must have one entry for each row of the table.")
        if drop.any():
            self.excluded[name].append(dict(reason=str(reason), n=int(drop.sum())))
        kept = table.loc[~drop].copy()
        kept.attrs["file"] = name
        return kept

    def turn(self, table, names, into="sample"):
        """Turn a table with one row per feature into one row per sample."""
        labels = table[names].map(lambda v: "" if pd.isna(v) else spelled(v))
        if (labels == "").any() or labels.duplicated().any():
            twice = shown(labels[labels.duplicated()].unique())
            raise Problem(
                f"{names} must name each row once" + (f". Repeated: {twice}." if twice else ".")
            )
        values = table.drop(columns=names)
        words = [c for c in values if not pd.api.types.is_numeric_dtype(values[c])]
        if words:
            raise Problem(f"Drop the columns that aren't samples first: {shown(words)}.")
        turned = values.T
        turned.columns = list(labels)
        turned.insert(0, into, list(values.columns))
        return turned.reset_index(drop=True)

    def join(self, table, sheet, on, other=None):
        """Add the columns of a sample sheet. Rows without a partner stop the run."""
        other = other or on
        left, right = table[on].map(spelled), sheet[other].map(spelled)
        if left.duplicated().any() or right.duplicated().any():
            raise Problem(f"{on} and {other} must each name a sample once.")
        if alone := sorted(set(left) ^ set(right)):
            raise Problem(
                f"{len(alone)} samples are in only one table: {shown(alone)}. Exclude them first."
            )
        extra = sheet.assign(**{other: right}).set_index(other).loc[left]
        clash = [c for c in extra if c in table]
        if clash:
            raise Problem(f"Both tables have a column named {clash[0]}. Rename one.")
        return pd.concat([extra.reset_index(drop=True), table.reset_index(drop=True)], axis=1)

    @staticmethod
    def numeric(table, skip=()):
        """The numeric columns except those named in skip."""
        skip = [skip] if isinstance(skip, str) else list(skip)
        return [c for c in table if c not in skip and pd.api.types.is_numeric_dtype(table[c])]

    def estimate(self, name, value, low=None, high=None, p=None, null=None, statistic=None,
                 unit=None, shuffle=(), how="", level=95):  # fmt: skip
        """Report a number. statistic is a pair such as ("t", 2.1)."""
        if isinstance(statistic, dict):
            statistic = (statistic.get("name", ""), statistic.get("value"))
        if not isinstance(shuffle, str) and len(shuffle) > 6:
            raise Problem("For a test of many features, shuffle takes the group column instead.")
        ranged = plain(low) is not None and plain(high) is not None
        self.estimates.append(
            dict(
                name=str(name), value=plain(value),
                low=plain(low) if ranged else None, high=plain(high) if ranged else None,
                level=level if ranged else None, p=plain(p), null=plain(null),
                statistic=dict(name=statistic[0], value=plain(statistic[1])) if statistic else None,
                unit=unit, shuffle=[shuffle] if isinstance(shuffle, str) else list(shuffle), how=how,
            )
        )  # fmt: skip

    def group(self, label, where, n):
        """Report how many rows a group has. where lists its column values."""
        where = {c: spelled(v) for c, v in where.items()}
        home = next((f for f, c in self.columns.items() if where and set(where) <= c), "")
        entry = dict(label=str(label), file=home, where=where if home else {}, n=int(n))
        if entry not in self.groups:
            self.groups.append(entry)

    def covers(self, asked, how, done=True):
        """Say how one part of the question was handled."""
        self.requirements.append(dict(asked=str(asked), done=bool(done), how=str(how)))

    def note(self, text):
        """Record an assumption or a limit."""
        if text not in self.assumptions:
            self.assumptions.append(str(text))

    def describe(self, text):
        """Add to the description of the method."""
        self.methods.append(str(text))

    def figure(self, fig, name, caption):
        """Save a Matplotlib figure to out/."""
        fig.savefig(Path("out") / name, dpi=160, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        self.outputs.append(dict(path=name, caption=str(caption)))

    def csv(self, table, name, caption):
        """Save a table to out/."""
        table.to_csv(Path("out") / name, index=False, float_format="%.6g")
        self.outputs.append(dict(path=name, caption=str(caption)))

    def save(self):
        """Write out/result.json. Call this last."""
        rows = []
        tables = sorted(
            p.name for p in Path("in").iterdir() if p.suffix.lower() in (".csv", ".tsv")
        )
        if not self.files and self.given is not None and len(tables) == 1:
            # The program read its only file some other way. Count the rows for it.
            read = len(self.read(tables[0]))
            self.files.clear()
            rows.append(dict(file=tables[0], read=read, used=self.given, excluded=[]))
        for name, read in self.files.items():
            left = sum(e["n"] for e in self.excluded[name])
            rows.append(dict(file=name, read=read, used=read - left, excluded=self.excluded[name]))
        result = dict(
            status="answered", method=" ".join(self.methods), rows=rows, groups=self.groups,
            estimates=self.estimates, requirements=self.requirements,
            assumptions=self.assumptions[:20], files=self.outputs,
        )  # fmt: skip
        (Path("out") / "result.json").write_text(json.dumps(result, allow_nan=False))
        for e in self.estimates:
            span = f" ({e['low']:.4g} to {e['high']:.4g})" if e["low"] is not None else ""
            p = f", p = {e['p']:.3g}" if e["p"] is not None else ""
            value = "no value" if e["value"] is None else f"{e['value']:.4g}"
            print(f"{e['name']}: {value}{span}{p}. {e['how']}")
        for text in self.assumptions:
            print("Note:", text)

    # Shared steps

    def _matrix(self, table, features, *, scale=True, least=2):
        """Complete, centred values. Blanks take the feature's median, and that is reported."""
        self.given = len(table)
        features = list(dict.fromkeys(features))
        if absent := [c for c in features if c not in table]:
            raise Problem(f"These features are not in the table: {shown(absent)}.")
        if words := [c for c in features if not pd.api.types.is_numeric_dtype(table[c])]:
            raise Problem(f"These features are not numeric: {shown(words)}.")
        if len(table) < 5:
            raise Problem(f"This needs at least 5 rows and has {len(table)}.")
        values = table[features].to_numpy(dtype=float)
        if np.isinf(values).any():
            raise Problem("Some values are infinite. Handle them first.")
        blank = np.isnan(values)
        empty = blank.all(axis=1)
        if empty.any():
            raise Problem(f"{int(empty.sum())} rows have no values at all. Exclude them first.")
        sparse = blank.mean(axis=0) > 0.2
        spread = np.array(
            [np.ptp(c[~np.isnan(c)]) if (~np.isnan(c)).any() else 0 for c in values.T]
        )
        flat = ~sparse & (spread == 0)
        keep = ~sparse & ~flat
        if keep.sum() < least:
            raise Problem(
                f"Only {int(keep.sum())} features have enough varying values. {least} are needed."
            )
        if sparse.any():
            names = [f for f, s in zip(features, sparse, strict=True) if s]
            self.note(
                f"{len(names)} features with more than 20% blank values were left out: {shown(names)}."
            )
        if flat.any():
            names = [f for f, s in zip(features, flat, strict=True) if s]
            self.note(f"{len(names)} features that never vary were left out: {shown(names)}.")
        values, blank = values[:, keep], blank[:, keep]
        if blank.any():
            middle = np.nanmedian(values, axis=0)
            values = np.where(blank, middle, values)
            self.note(
                f"{int(blank.sum())} blank values ({blank.mean():.2%}) in {int(blank.any(axis=0).sum())} "
                "features were replaced by the feature's median."
            )
        names = [f for f, k in zip(features, keep, strict=True) if k]
        raw = values
        if (
            raw.min() >= 0
            and raw.max() > 50
            and np.median(raw.max(0) / (np.median(raw, 0) + 1)) > 5
        ):
            self.note("Several features are strongly skewed. A log scale may suit them better.")
        values = values - values.mean(axis=0)
        if scale:
            values = values / values.std(axis=0, ddof=1)
        return values, names

    @staticmethod
    def _components(values, most=COMPONENTS):
        """Scores, loadings and the share of variance of each component. Signs are fixed."""
        left, size, right = linalg.svd(values, full_matrices=False, check_finite=False)
        keep = min(most, int((size > size[0] * 1e-9).sum()))
        total = float((size**2).sum())
        sign = np.sign(right[np.arange(keep), np.abs(right[:keep]).argmax(axis=1)])
        return (
            left[:, :keep] * size[:keep] * sign,
            (right[:keep].T * sign),
            size[:keep] ** 2 / total,
        )

    @staticmethod
    def _real(values, share, random):
        """How many leading components stand above those of the same table without structure."""
        rounds = np.zeros((10, len(share)))
        for i in range(len(rounds)):
            mixed = random.permuted(values, axis=0)
            size = linalg.svdvals(mixed, check_finite=False)[: len(share)] ** 2
            rounds[i, : len(size)] = size / (mixed**2).sum()
        above = share > rounds.max(axis=0)
        return len(share) if above.all() else int(above.argmin())

    def _labels(self, table, column):
        """Groups of a column, or its numbers. Also report the size of each group."""
        if column not in table:
            raise Problem(f"There is no column named {column!r}.")
        cells = table[column]
        known = cells.notna().to_numpy()
        levels = cells.dropna().nunique()
        if levels < 2:
            raise Problem(f"{column} has fewer than two different values.")
        if pd.api.types.is_numeric_dtype(cells) and levels > 8:
            return known, cells.to_numpy(dtype=float), None
        words = cells.map(lambda v: "" if pd.isna(v) else spelled(v)).to_numpy(dtype=object)
        names = sorted(set(words[known]), key=lambda w: (len(w), w) if w.isdigit() else (99, w))
        if len(names) > 30:
            raise Problem(f"{column} has {len(names)} different values, too many to compare.")
        for name in names:
            self.group(f"{column}: {name}", {column: name}, int((words == name).sum()))
        return known, words, names

    @staticmethod
    def _shares(scores, known, words, names, random):
        """Share of each component linked to a column, for the data and for shuffled copies."""
        x = scores[known] - scores[known].mean(axis=0)
        if names is None:
            design = (words[known].astype(float) - words[known].astype(float).mean())[:, None]
            design = design / np.linalg.norm(design)
        else:
            design = np.stack([words[known] == name for name in names], axis=1).astype(float)
            design = design / np.sqrt(design.sum(axis=0))
        between = np.empty((PERMUTATIONS + 1, x.shape[1]))
        for i in range(PERMUTATIONS + 1):
            order = random.permutation(len(x)) if i else slice(None)
            between[i] = ((design[order].T @ x) ** 2).sum(axis=0)
        return between, (x**2).sum(axis=0)

    @staticmethod
    def _paint(axis, points, words, names, title, labels, size=None):
        """One scatter plot, colored by a column."""
        size = size or max(8, min(46, 6000 / len(points)))
        if words is None:
            axis.scatter(*points.T, s=size, color=COLORS[0], alpha=0.8, linewidth=0)
        elif names is None:
            drawn = axis.scatter(
                *points.T, s=size, c=words.astype(float), cmap="viridis", linewidth=0
            )
            axis.figure.colorbar(drawn, ax=axis, label=title, shrink=0.8)
        else:
            many = plt.get_cmap("tab20").colors if len(names) > len(COLORS) else COLORS
            for i, name in enumerate(names):
                at = words == name
                axis.scatter(
                    *points[at].T, s=size, color=many[i % len(many)], marker=MARKS[i % len(MARKS)],
                    alpha=0.85, linewidth=0.3, edgecolor="white", label=f"{name} ({int(at.sum())})",
                )  # fmt: skip
            axis.legend(title=title, frameon=False, fontsize=8, title_fontsize=9,
                        bbox_to_anchor=(1.01, 1), loc="upper left")  # fmt: skip
        axis.set_xlabel(labels[0])
        axis.set_ylabel(labels[1])
        axis.spines[["top", "right"]].set_visible(False)

    @staticmethod
    def _list(by):
        by = [by] if isinstance(by, str) else list(by or ())
        if len(by) > 4:
            raise Problem("Choose up to four columns to color by.")
        return by

    # Methods

    def pca(self, table, features, by=(), scale=True, components=None):
        """Principal components, and how much variance goes with each column in by.

        components reports that many of them, each with its link to every column in by.
        """
        random = np.random.default_rng(SEED)
        by = self._list(by)
        self.used.append("pca")
        values, names = self._matrix(table, [f for f in features if f not in by], scale=scale)
        scores, loadings, share = self._components(values)
        real = self._real(values, share, random)
        scaled = scaling(scale)
        self.describe(
            f"Principal component analysis of {len(names):,} features in {len(values):,} rows, centred"
            + (" and scaled to equal variance." if scale else " and not scaled.")
            + f" {real} component{'' if real == 1 else 's'} explained more variance than any in 10 "
            "copies of the table with each feature shuffled."
        )
        if components is not None and not 1 <= int(components) <= 20:
            raise Problem("Report from 1 to 20 components.")
        most = min(10 if components is None else int(components), scores.shape[1])
        parts = pd.DataFrame(
            dict(component=[f"PC{i + 1}" for i in range(most)], variance_percent=100 * share[:most])
        )
        for i in range(min(3, most) if components is None else most):
            self.estimate(f"Variance explained by PC{i + 1}", 100 * share[i], unit="%",
                          how="Share of the total variance of the analysed features. " + scaled)  # fmt: skip
        painted = []
        for column in by:
            known, words, levels = self._labels(table, column)
            painted.append((column, words, levels))
            between, total = self._shares(scores, known, words, levels, random)
            if not known.all():
                self.note(
                    f"{int((~known).sum())} rows without {column} were left out of its comparison."
                )
            whole = between.sum(axis=1)
            chance = 100 * whole[1:].mean() / total.sum()
            self.estimate(
                f"Total variance linked to {column}", 100 * whole[0] / total.sum(), unit="%",
                p=(1 + (whole[1:] >= whole[0] * (1 - 1e-9)).sum()) / (PERMUTATIONS + 1), shuffle=[column],
                how=("Squared correlation with" if levels is None else "Sum of squares between groups of")
                + f" {column} over the total, across all features together. {scaled} Chance alone gives "
                f"about {chance:.1f}%. The p-value comes from {PERMUTATIONS} shuffles of {column}.",
            )  # fmt: skip
            first = min(10, scores.shape[1])
            each = between[:, :first] / np.maximum(total[:first], 1e-300)
            top, best = int(each[0].argmax()), each.max(axis=1)
            self.estimate(
                f"Largest share of one component linked to {column}", 100 * best[0], unit="%",
                p=(1 + (best[1:] >= best[0] * (1 - 1e-9)).sum()) / (PERMUTATIONS + 1), shuffle=[column],
                how=f"This is PC{top + 1}, the highest of the first {first} components. "
                f"{scaled} The p-value allows for choosing the highest.",
            )  # fmt: skip
            single = between[:, :most] / np.maximum(total[:most], 1e-300)
            chances = (1 + (single[1:] >= single[0] * (1 - 1e-9)).sum(axis=0)) / (PERMUTATIONS + 1)
            parts[f"{column}_percent"], parts[f"{column}_p"] = 100 * single[0], chances
            for i in range(most if components is not None else 0):
                self.estimate(
                    f"Share of PC{i + 1} linked to {column}", 100 * single[0][i], unit="%",
                    p=chances[i], shuffle=[column],
                    how=f"{scaled} The p-value comes from {PERMUTATIONS} shuffles of {column} and is not "
                    "adjusted for the number of components.",
                )  # fmt: skip
            line = ", ".join(f"PC{i + 1} {100 * each[0][i]:.0f}%" for i in range(min(6, first)))
            print(f"Share of each component linked to {column}: {line}")
        labels = [f"PC{i + 1} ({100 * share[i]:.1f}% of variance)" for i in range(2)]
        fig, axes = plt.subplots(1, max(1, len(painted)), squeeze=False,
                                 figsize=(5.6 * max(1, len(painted)), 4.4))  # fmt: skip
        for axis, (column, words, levels) in zip(
            axes[0], painted or [("", None, None)], strict=True
        ):
            self._paint(axis, scores[:, :2], words, levels, column, labels)
        fig.tight_layout()
        self.figure(fig, "pca.png", "First two principal components"
                    + (f", colored by {' and by '.join(by)}." if by else "."))  # fmt: skip
        self.csv(parts, "pca_components.csv", "Variance of each component"
                 + (f", and its link to {' and '.join(by)}." if by else "."))  # fmt: skip
        out = pd.DataFrame(scores[:, :most], columns=[f"PC{i + 1}" for i in range(most)])
        self.csv(self._beside(table, by, out), "pca_scores.csv", "Component scores of each row.")
        weights = pd.DataFrame(loadings[:, :most], columns=out.columns)
        weights.insert(0, "feature", names)
        self.csv(weights, "pca_loadings.csv", "Weight of each feature in each component.")
        for i in range(min(3, most)):
            order = np.abs(loadings[:, i]).argsort()[::-1][:8]
            print(f"PC{i + 1} is driven by {', '.join(names[j] for j in order)}")
        self.note(
            "A component is a direction of variation in the data. It doesn't show what causes it."
        )
        return dict(scores=out, loadings=weights, components=parts)

    @staticmethod
    def _beside(table, by, out):
        """Put labels, such as sample names, next to calculated columns."""
        ids = [c for c in table if table[c].is_unique and not pd.api.types.is_float_dtype(table[c])]
        keep = list(dict.fromkeys(ids[:1] + list(by)))
        return pd.concat([table[keep].reset_index(drop=True), out], axis=1)

    def embed(self, table, features, by=(), method="umap", scale=True):
        """A UMAP or t-SNE map. How well groups separate is measured before the map is made."""
        by = self._list(by)
        method = {"t-sne": "tsne"}.get(method.lower(), method.lower())
        if method not in ("umap", "tsne"):
            raise Problem("Choose umap or tsne.")
        title = {"umap": "UMAP", "tsne": "t-SNE"}[method]
        if method == "umap":
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    import umap
            except ImportError:
                raise Problem(
                    "UMAP isn't installed on this worker. Use method='tsne', and say that it "
                    "replaces the UMAP because the worker's image is out of date."
                ) from None
        from sklearn.manifold import TSNE, trustworthiness
        from sklearn.neighbors import NearestNeighbors

        self.used.append("embed")
        values, names = self._matrix(table, [f for f in features if f not in by], scale=scale)
        scores = self._components(values)[0][:, :50]
        n = len(scores)
        if n < 10:
            raise Problem(f"A map needs at least 10 rows and has {n}. Use PCA.")
        near = min(15, n // 3)
        start = scores[:, :2] / scores[:, 0].std() * 1e-4
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if method == "umap":
                points = umap.UMAP(n_neighbors=near, min_dist=0.3, random_state=SEED, n_jobs=1,
                                   init="spectral" if n > 50 else "pca").fit_transform(scores)  # fmt: skip
                setting = f"{near} neighbours and a minimum distance of 0.3"
            else:
                wide = min(30, (n - 1) / 3.1)
                points = TSNE(perplexity=wide, init=start, random_state=SEED, n_jobs=1,
                              learning_rate="auto").fit_transform(scores)  # fmt: skip
                setting = f"a perplexity of {wide:.0f}"
        self.describe(
            f"{title} of {n:,} rows from {len(names):,} features"
            + (", each scaled to equal variance" if scale else "")
            + f", through {scores.shape[1]} principal components, with {setting} and a fixed seed."
        )
        random = np.random.default_rng(SEED)
        pick = np.sort(random.choice(n, SAMPLED, replace=False)) if n > SAMPLED else np.arange(n)
        self.estimate(
            f"Neighbourhoods kept by the {title}",
            trustworthiness(
                values[pick], points[pick], n_neighbors=min(near, (len(pick) - 1) // 2)
            ),
            how="Trustworthiness, from 0 to 1. Near 1 means that rows close together on the map are "
            f"also close in the data. Measured against all {len(names):,} features. "
            + scaling(scale),
        )
        painted = []
        beside = (
            NearestNeighbors(n_neighbors=near + 1).fit(scores).kneighbors(return_distance=False)
        )
        beside = beside[:, :near]
        for column in by:
            known, words, levels = self._labels(table, column)
            painted.append((column, words, levels))
            if levels is None:
                continue
            at = np.flatnonzero(known)
            code = np.full(n, -1)
            code[at] = [levels.index(w) for w in words[at]]
            valid = code[beside[at]] >= 0

            def alike(labels, at=at, valid=valid):
                same = (labels[beside[at]] == labels[at][:, None]) & valid
                return same.sum() / valid.sum()

            seen = alike(code)
            sizes = np.bincount(code[at])
            chance = float((sizes * (sizes - 1)).sum() / (len(at) * (len(at) - 1)))
            rounds = []
            for _ in range(PERMUTATIONS):
                mixed = code.copy()
                mixed[at] = random.permutation(code[at])
                rounds.append(alike(mixed))
            self.estimate(
                f"Nearest neighbours with the same {column}", 100 * seen, unit="%", null=100 * chance,
                p=(1 + sum(r >= seen - 1e-12 for r in rounds)) / (PERMUTATIONS + 1), shuffle=[column],
                how=f"Average over the {near} nearest rows, measured in the data and not on the map. "
                f"{scaling(scale)} Chance alone gives {100 * chance:.0f}%.",
            )  # fmt: skip
        fig, axes = plt.subplots(1, max(1, len(painted)), squeeze=False,
                                 figsize=(5.6 * max(1, len(painted)), 4.4))  # fmt: skip
        for axis, (column, words, levels) in zip(
            axes[0], painted or [("", None, None)], strict=True
        ):
            self._paint(axis, points, words, levels, column, [f"{title} 1", f"{title} 2"])
            axis.set_xticks([])
            axis.set_yticks([])
        fig.tight_layout()
        self.figure(
            fig,
            f"{method}.png",
            f"{title}" + (f", colored by {' and by '.join(by)}." if by else "."),
        )
        out = pd.DataFrame(points, columns=[f"{title} 1", f"{title} 2"])
        self.csv(self._beside(table, by, out), f"{method}.csv", f"{title} position of each row.")
        self.note(
            f"On a {title}, the size of a group and the distance between groups carry little meaning, "
            "and separate islands can appear without separate populations."
        )
        return dict(points=out, scores=scores)

    def clusters(self, table, features, by=(), k=None, most=10, scale=True):
        """Find groups of rows. Reports one group when nothing stands out from a single population."""
        from sklearn.cluster import KMeans
        from sklearn.metrics import adjusted_rand_score, silhouette_score

        by = self._list(by)
        self.used.append("clusters")
        values, names = self._matrix(table, [f for f in features if f not in by], scale=scale)
        n = len(values)
        if n < 20:
            raise Problem(f"Clustering needs at least 20 rows and has {n}.")
        if k is not None and not 2 <= int(k) <= min(30, n // 3):
            raise Problem(f"Choose between 2 and {min(30, n // 3)} clusters.")
        random = np.random.default_rng(SEED)
        # A long tail looks like a small cluster, so rank skewed features first.
        ranked = float(np.median(np.abs(stats.skew(values, axis=0)))) > 0.5
        if ranked:
            place = (stats.rankdata(values, axis=0) - 0.5) / n
            values = special.ndtri(place)
            values = values / values.std(axis=0, ddof=1)
            self.note(
                "Most features were skewed, so each was replaced by normal scores of its ranks. "
                "Otherwise long tails would look like clusters."
            )

        def split(points, count, starts=10):
            return KMeans(count, n_init=starts, random_state=SEED).fit(points)

        def judge(values):
            """Compare every number of clusters with a single population of the same spread."""
            scores, _, share = self._components(values)
            keep = min(scores.shape[1], max(2, self._real(values, share, random)), 50)
            scores = scores[:, :keep]
            pick = np.sort(random.choice(len(scores), min(SAMPLED, len(scores)), replace=False))
            sample = scores[pick]
            top = max(2, min(int(most), len(sample) // 8, 15))

            def widths(points):
                fits = [split(points, j, 3).labels_ for j in range(2, top + 1)]
                return np.array([silhouette_score(points, f) for f in fits])

            spread = sample.std(axis=0, ddof=1)
            curves = [widths(random.normal(size=sample.shape) * spread) for _ in range(59)]
            curves = np.array([widths(sample), *curves])
            # Give each number of clusters the same scale, then allow for trying several of them.
            height = (curves - curves.mean(axis=0)) / (curves.std(axis=0, ddof=1) + 1e-9)
            best = height.max(axis=1)
            p = float((best >= best[0] - 1e-12).mean())
            gain = curves[0] - curves[1:].mean(axis=0)
            return dict(scores=scores, pick=pick, curves=curves, p=p, best=2 + int(gain.argmax()),
                        tallest=int(height[0].argmax()))  # fmt: skip

        whole = judge(values)
        scores, pick, curves, p = (whole[key] for key in ("scores", "pick", "curves", "p"))
        seen, middle, top = curves[0], curves[1:].mean(axis=0), len(curves[0]) + 1
        found = p < 0.05
        labels = np.ones(n, dtype=int)
        best = 1
        if found:
            labels = split(scores, whole["best"]).labels_ + 1
            # Populations that lie close together can hide inside one cluster. Look again in each.
            waiting = [i for i in np.unique(labels)]
            while waiting:
                at = np.flatnonzero(labels == waiting.pop())
                inside = values[at] - values[at].mean(axis=0)
                if len(at) < 40 or labels.max() >= 15:
                    continue
                again = judge(inside)
                if again["p"] <= 1 / 60 + 1e-9 and again["curves"][0].max() > 0.25:
                    parts = split(again["scores"], again["best"]).labels_
                    fresh = labels.max() + parts
                    labels[at] = np.where(parts == 0, labels[at], fresh)
                    waiting += [labels[at[0]], *np.unique(fresh[parts > 0])]
            best = len(np.unique(labels))
        final = int(k) if k is not None else best
        if final > 1:
            if final == best:
                middles = np.stack([scores[labels == v].mean(axis=0) for v in np.unique(labels)])
                labels = KMeans(final, init=middles, n_init=1).fit(scores).labels_
            else:
                labels = split(scores, final).labels_
            order = np.argsort(-np.bincount(labels), kind="stable")
            labels = np.argsort(order)[labels] + 1
        self.describe(
            f"K-means clustering of {n:,} rows on {scores.shape[1]} principal components of {len(names):,} "
            f"features{' scaled to equal variance' if scale else ''}. Two to {top} clusters were compared "
            "by their silhouette width with the same analysis of 59 simulated tables that hold a single "
            "population, and each cluster was tested the same way for populations inside it."
        )
        self.estimate(
            "Number of clusters supported", best,
            how="1 if no split stands out from a single population with the same spread. " + scaling(scale),
        )  # fmt: skip
        if final > 1:
            width = silhouette_score(scores[pick], labels[pick])
            told = f"For {final} clusters"
        else:
            width, told = (
                seen[whole["tallest"]],
                f"For {whole['tallest'] + 2} clusters, the best split found",
            )
        self.estimate(
            "Average silhouette width", width, p=p,
            how=f"{told}. Measured on the first {scores.shape[1]} principal components. "
            f"{scaling(scale)} Near 1 is well separated and near 0 is not. The p-value is the chance that a single population looks at least this "
            "divided, allowing for the numbers of clusters tried.",
        )  # fmt: skip
        print("Silhouette width by number of clusters:",
              ", ".join(f"{j + 2}: {w:.3f} (chance {m:.3f})" for j, (w, m) in enumerate(zip(seen, middle, strict=True))))  # fmt: skip
        if final > 1:
            again = []
            for i in range(20):
                part = np.sort(
                    np.random.default_rng(SEED + i).choice(n, int(0.8 * n), replace=False)
                )
                again.append(adjusted_rand_score(labels[part], split(scores[part], final).labels_))
            self.estimate(
                "Agreement when 20% of rows are left out", float(np.median(again)),
                how=f"Median adjusted Rand index over 20 repeats. {scaling(scale)} 1 means the same clusters every time and "
                "0 means no more agreement than chance.",
            )  # fmt: skip
            for i in range(1, final + 1):
                self.group(f"Cluster {i}", {}, int((labels == i).sum()))
            if not found:
                self.note(
                    f"The {final} clusters were requested. The data don't support separate groups."
                )
        else:
            self.note("No clusters were assigned, because the data look like a single population.")
            self.group("All rows", {}, n)
        for column in by:
            known, words, levels = self._labels(table, column)
            if levels is not None and final > 1:
                self.estimate(
                    f"Agreement between clusters and {column}",
                    adjusted_rand_score(list(words[known]), labels[known]),
                    how="Adjusted Rand index. 1 means identical groups and 0 no more than chance.",
                )
        words = np.array([str(i) for i in labels], dtype=object)
        levels = [str(i) for i in range(1, labels.max() + 1)]
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
        self._paint(
            axes[0], scores[:, :2], words if final > 1 else None, levels, "Cluster", ["PC1", "PC2"]
        )
        axes[1].plot(range(2, top + 1), seen, "o-", color=COLORS[0], label="This table")
        axes[1].fill_between(range(2, top + 1), np.quantile(curves[1:], 0.025, axis=0),
                             np.quantile(curves[1:], 0.975, axis=0), color="#BBBBBB", alpha=0.6, linewidth=0,
                             label="A single population")  # fmt: skip
        axes[1].set_xlabel("Number of clusters")
        axes[1].set_ylabel("Average silhouette width")
        axes[1].set_xticks(range(2, top + 1))
        axes[1].spines[["top", "right"]].set_visible(False)
        axes[1].legend(frameon=False, fontsize=8)
        fig.tight_layout()
        self.figure(fig, "clusters.png", "Left, rows on the first two principal components. Right, how "
                    "divided the table is compared with a single population.")  # fmt: skip
        if final > 1:
            out = self._beside(table, by, pd.DataFrame(dict(cluster=labels)))
            self.csv(out, "clusters.csv", "Cluster of each row.")
            means = table[names].groupby(labels).mean().T
            means.columns = [f"cluster {i}" for i in means.columns]
            self.csv(means.rename_axis("feature").reset_index(), "cluster_means.csv",
                     "Mean of each feature in each cluster.")  # fmt: skip
            self.note(
                "The clusters were made from these features, so testing the same features for "
                "differences between clusters would overstate the evidence."
            )
        return dict(labels=labels if final > 1 else None, supported=best, p=p)

    @staticmethod
    def log_cpm(table, features, prior=2.0):
        """Log2 counts per million, for raw sequencing counts in libraries of similar size."""
        counts = table[list(features)].to_numpy(dtype=float)
        if np.isnan(counts).any() or (counts < 0).any():
            raise Problem("Counts can't be blank or negative.")
        size = counts.sum(axis=1)
        if size.max() > 3 * size.min():
            print(
                f"Library sizes differ {size.max() / size.min():.1f}-fold. A count model suits these better."
            )
        add = prior * size / size.mean()
        logged = np.log2((counts + add[:, None]) / (size + 2 * add)[:, None] * 1e6)
        made = pd.DataFrame(logged, columns=list(features), index=table.index)
        return pd.concat([table.drop(columns=list(features)), made], axis=1)

    @staticmethod
    def _prior(variance, df):
        """The typical variance and its degrees of freedom, from all features together."""
        ok = variance > 1e-5 * np.median(variance[variance > 0])
        z = np.log(variance[ok])
        half = df[ok] / 2
        e = z - special.digamma(half) + np.log(half)
        mean = e.mean()
        extra = (((e - mean) ** 2) * len(e) / (len(e) - 1) - special.polygamma(1, half)).mean()
        if extra <= 0:
            return float(np.exp(mean)), np.inf
        half0 = optimize.brentq(lambda x: special.polygamma(1, x) - extra, 1e-6, 1e8)
        return float(np.exp(mean + special.digamma(half0) - np.log(half0))), 2 * half0

    def differential(self, table, features, group, high, low, adjust=(), fdr=0.05):
        """Compare many features between two groups with moderated t-tests."""
        self.used.append("differential")
        self.given = len(table)
        adjust = self._list(adjust)
        features = [f for f in dict.fromkeys(features) if f not in [group, *adjust]]
        if group not in table:
            raise Problem(f"There is no column named {group!r}.")
        words = table[group].map(lambda v: "" if pd.isna(v) else spelled(v))
        high, low = spelled(high), spelled(low)
        for name in (high, low):
            if (words == name).sum() < 3:
                raise Problem(
                    f"{group} has {int((words == name).sum())} rows with {name!r}. 3 are needed."
                )
        chosen = words.isin([high, low]).to_numpy()
        if (~chosen).any():
            self.note(
                f"{int((~chosen).sum())} rows with another or no value of {group} were not compared."
            )
        rows = table.loc[chosen]
        treated = (words[chosen] == high).to_numpy(dtype=float)
        parts = [np.ones(len(rows)), treated]
        for column in adjust:
            if column not in rows:
                raise Problem(f"There is no column named {column!r}.")
            cells = rows[column]
            if cells.isna().any():
                raise Problem(
                    f"{column} is blank in {int(cells.isna().sum())} rows. Exclude them first."
                )
            if pd.api.types.is_numeric_dtype(cells) and cells.nunique() > 8:
                parts.append(cells.to_numpy(dtype=float) - cells.mean())
            else:
                levels = sorted(cells.map(spelled).unique())
                parts += [(cells.map(spelled) == v).to_numpy(dtype=float) for v in levels[1:]]
        design = np.stack(parts, axis=1)
        if np.linalg.matrix_rank(design) < design.shape[1]:
            raise Problem(
                f"{group} can't be separated from {' and '.join(adjust)}, because they change together. "
                "These data can't answer the question with this adjustment."
            )
        if len(rows) - design.shape[1] < 2:
            raise Problem("Too few rows remain after the adjustment.")
        if words_in := [c for c in features if not pd.api.types.is_numeric_dtype(rows[c])]:
            raise Problem(f"These features are not numeric: {shown(words_in)}.")
        values = rows[features].to_numpy(dtype=float)
        full = values[~np.isnan(values)]
        if len(full) and full.min() >= 0 and full.max() > 50 and (full == np.round(full)).all():
            raise Problem(
                "These look like raw counts. Use log_cpm first if the libraries are of similar size, "
                "or a count model such as negative binomial regression."
            )
        effect, error, scatter, df, mean = (np.full(len(features), np.nan) for _ in range(5))
        for missing, at in self._patterns(np.isnan(values)):
            x = design[~missing]
            if np.linalg.matrix_rank(x) < x.shape[1] or len(x) - x.shape[1] < 1:
                continue
            y = values[np.ix_(~missing, at)]
            inverse = np.linalg.inv(x.T @ x)
            fit = inverse @ x.T @ y
            df[at] = len(x) - x.shape[1]
            scatter[at] = ((y - x @ fit) ** 2).sum(axis=0) / df[at]
            effect[at], error[at], mean[at] = fit[1], math.sqrt(inverse[1, 1]), y.mean(axis=0)
        ok = np.isfinite(effect) & (scatter > 0)
        if (~ok).any():
            names = [f for f, o in zip(features, ok, strict=True) if not o]
            self.note(
                f"{len(names)} features could not be tested, because they are blank or never vary: {shown(names)}."
            )
        if not ok.any():
            raise Problem("No feature has enough values to test.")
        effect, error, scatter, df, mean = (v[ok] for v in (effect, error, scatter, df, mean))
        names = [f for f, o in zip(features, ok, strict=True) if o]
        pooled = len(names) >= 10
        typical, weight = self._prior(scatter, df) if pooled else (1.0, 0.0)
        if np.isinf(weight):
            squeezed, total = np.full(len(names), typical), np.full(len(names), df.sum())
        else:
            squeezed = (weight * typical + df * scatter) / (weight + df)
            total = np.minimum(df + weight, df.sum())
        error = error * np.sqrt(squeezed)
        t = effect / error
        p = 2 * stats.t.sf(np.abs(t), total)
        q = stats.false_discovery_control(np.clip(p, 0, 1))
        margin = stats.t.ppf(0.975, total) * error
        hit = q < fdr
        label = f"{high} minus {low}"
        self.group(f"{group}: {high}", {group: high}, int(treated.sum()))
        self.group(f"{group}: {low}", {group: low}, int(len(rows) - treated.sum()))
        self.describe(
            f"A linear model for each of {len(names):,} features compared {high} with {low} "
            + (f"after adjusting for {' and '.join(adjust)}" if adjust else "without adjustment")
            + (", with moderated t-tests that borrow the typical variance from all features (empirical Bayes)"
               if pooled else ", with ordinary t-tests because there are fewer than 10 features")
            + f". Benjamini-Hochberg false discovery rate, {fdr:.0%}."
        )  # fmt: skip
        self.estimate(
            f"Features that differ at a {fdr:.0%} false discovery rate", int(hit.sum()), null=0,
            p=float(q.min()), shuffle=[group],
            how=f"Of {len(names):,} tested. The p-value is the smallest one after adjustment, a test of "
            "whether any feature differs.",
        )  # fmt: skip
        self.estimate(
            f"Higher in {high}", int((hit & (effect > 0)).sum()), how="Of the features that differ."
        )
        self.estimate(
            f"Lower in {high}", int((hit & (effect < 0)).sum()), how="Of the features that differ."
        )
        order = np.lexsort((-np.abs(t), p))
        for i in order[: 10 if hit.any() else 3]:
            self.estimate(
                f"{names[i]}, {label}",
                effect[i],
                effect[i] - margin[i],
                effect[i] + margin[i],
                p=p[i],
                null=0,
                statistic=("t", t[i]),
                how="Difference in means from a linear model"
                + (f", allowing for {' and '.join(adjust)}" if adjust else "")
                + f". Adjusted p = {q[i]:.2g}. The p-value and interval shown are not adjusted.",
            )
        out = pd.DataFrame(
            dict(feature=names, mean=mean, difference=effect, low=effect - margin, high=effect + margin,
                 t=t, p=p, adjusted_p=q)
        ).iloc[order]  # fmt: skip
        self.csv(out, "differences.csv", f"Every feature, {label}, most certain first.")
        self._volcano(effect, p, hit, names, order, label, fdr)
        self.note(
            "Rows are treated as independent. Repeated measurements of one subject need its ID in adjust."
        )
        return out.reset_index(drop=True)

    @staticmethod
    def _patterns(blank):
        """Features that share the same blank rows can be fitted together."""
        packed = {}
        for j, key in enumerate(np.packbits(blank, axis=0).T):
            packed.setdefault(key.tobytes(), []).append(j)
        return [(blank[:, at[0]], np.array(at)) for at in packed.values()]

    def _volcano(self, effect, p, hit, names, order, label, fdr):
        height = -np.log10(np.maximum(p, 1e-300))
        fig, axis = plt.subplots(figsize=(6.2, 5))
        for at, color, text in (
            (~hit, "#BBBBBB", "No clear difference"),
            (hit & (effect > 0), COLORS[1], "Higher"),
            (hit & (effect < 0), COLORS[0], "Lower"),
        ):
            axis.scatter(effect[at], height[at], s=14, color=color, alpha=0.8, linewidth=0,
                         label=f"{text} ({int(at.sum())})")  # fmt: skip
        placed = []
        for i in [i for i in order[:25] if hit[i]]:
            x = (effect[i] - effect.min()) / (np.ptp(effect) or 1)
            y = (height[i] - height.min()) / (np.ptp(height) or 1)
            if len(placed) < 10 and all(abs(x - a) > 0.16 or abs(y - b) > 0.045 for a, b in placed):
                placed.append((x, y))
                axis.annotate(names[i], (effect[i], height[i]), fontsize=7.5, xytext=(4, 3),
                              textcoords="offset points")  # fmt: skip
        axis.axvline(0, color="#888888", linewidth=0.7)
        axis.set_xlabel(f"Difference, {label}")
        axis.set_ylabel("−log10 p-value")
        axis.margins(x=0.12)
        axis.spines[["top", "right"]].set_visible(False)
        axis.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1))
        self.figure(fig, "volcano.png", f"Each point is a feature. Colored points pass a {fdr:.0%} false "
                    "discovery rate.")  # fmt: skip

    def heatmap(self, table, features, by=(), most=40):
        """A clustered heatmap of the features that vary most."""
        import seaborn as sns
        from matplotlib.patches import Patch

        by = self._list(by)
        self.used.append("heatmap")
        values, names = self._matrix(table, [f for f in features if f not in by], scale=False)
        variance = values.var(axis=0, ddof=1)
        chosen = np.argsort(-variance, kind="stable")[: int(most)]
        z = values[:, chosen] / np.sqrt(variance[chosen])
        ids = [c for c in table if table[c].is_unique and not pd.api.types.is_float_dtype(table[c])]
        index = (
            [spelled(v) for v in table[ids[0]]] if ids else [str(i + 1) for i in range(len(table))]
        )
        colors, keys = {}, []
        for i, column in enumerate(by):
            _, words, levels = self._labels(table, column)
            if levels is None:
                scaled = (words - np.nanmin(words)) / (np.nanmax(words) - np.nanmin(words))
                colors[column] = [
                    matplotlib.colors.to_hex(c) for c in plt.get_cmap("viridis")(scaled)
                ]
                keys.append((f"{column} (dark is low)", []))
                continue
            palette = plt.get_cmap("tab20").colors if len(levels) > len(COLORS) else COLORS
            tones = {v: palette[(j + 2 * i) % len(palette)] for j, v in enumerate(levels)}
            colors[column] = [tones.get(w, "#FFFFFF") for w in words]
            keys.append((column, [Patch(color=tones[v], label=v) for v in levels]))
        frame = pd.DataFrame(z.T, index=[names[j] for j in chosen], columns=index)
        bands = pd.DataFrame(colors, index=index) if colors else None
        limit = float(np.quantile(np.abs(z), 0.99))
        grid = sns.clustermap(
            frame, method="average", metric="euclidean", cmap="RdBu_r", center=0, vmin=-limit, vmax=limit,
            col_colors=bands, xticklabels=len(index) <= 60, yticklabels=len(chosen) <= 80,
            figsize=(min(14, 5 + 0.13 * len(index)), min(16, 3 + 0.17 * len(chosen))),
            dendrogram_ratio=(0.12, 0.1), cbar_pos=(1.0, 0.72, 0.015, 0.18),
            cbar_kws=dict(label="Standard deviations\nfrom the feature's mean"),
        )  # fmt: skip
        grid.ax_heatmap.tick_params(labelsize=7)
        grid.ax_heatmap.set_xlabel(ids[0] if ids else "Row")
        height = 0.6
        for title, patches in keys:
            grid.figure.legend(handles=patches, title=title, frameon=False, fontsize=8, title_fontsize=9,
                               loc="upper left", bbox_to_anchor=(0.99, height))  # fmt: skip
            height -= 0.06 + 0.032 * len(patches)
        order = grid.dendrogram_col.reordered_ind
        self.figure(grid.figure, "heatmap.png", f"The {len(chosen)} features that vary most"
                    + (f", with {' and '.join(by)} above." if by else "."))  # fmt: skip
        self.describe(
            f"Heatmap of the {len(chosen)} features with the highest variance out of {len(names):,}, each "
            "centred and scaled. Rows and features are ordered by average-linkage clustering of Euclidean "
            "distances."
        )
        self.estimate(
            "Variance held by the features shown",
            100 * variance[chosen].sum() / variance.sum(),
            unit="%",
            how=f"Share of the total variance of all {len(names):,} features, on the file's own scale.",
        )
        placed = self._beside(table, by, pd.DataFrame(index=range(len(table)))).iloc[order]
        placed.insert(0, "position", range(1, len(placed) + 1))
        self.csv(placed, "heatmap_order.csv", "Rows in the order they appear.")
        picked = pd.DataFrame(dict(feature=[names[j] for j in chosen], variance=variance[chosen]))
        self.csv(picked, "heatmap_features.csv", "Features shown and their variance.")
        for column in by:
            line = placed[column].map(lambda v: "blank" if pd.isna(v) else spelled(v)).tolist()
            runs = [v for i, v in enumerate(line) if not i or line[i - 1] != v]
            print(f"{column} along the heatmap changes {len(runs) - 1} times: {shown(runs, 20)}")
        self.note("A heatmap shows a pattern. It doesn't test one.")
        return picked
