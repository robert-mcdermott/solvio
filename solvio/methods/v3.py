"""Solvio's tested methods for generated programs, version 3.

This replaces how clusters are counted, and names the features that mark each one. It also knows
which columns a program made itself, so that checks don't look for them in the file. A gene set test
says how many of the listed genes it could use. Everything else comes from versions 1 and 2, which
Solvio sends along. A released version never changes, so saved programs keep giving the same result.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import solvio_v1
import solvio_v2
from scipy import linalg, special, stats
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from solvio_v1 import SAMPLED, SEED, Problem, scaling, spelled

VERSION = 3
# Between two clusters, a gap must be unlikely in a single population and less than half as full as
# the clusters beside it. The second rule keeps an even gradient or an arc in one piece.
CHANCE, FULL = 0.05, 0.5
# The gap is the middle part of the way between two centres. The ends of a cluster don't count.
MIDDLE, ENDS = 0.3, 0.1
# The centres of two halves of an evenly spread population lie this many summed spreads apart.
APART = 3**0.5
# Clusters found without some of the rows correspond to the others if this share of rows is in both.
SAME = 0.2
# Names of clusters that say no more than their number.
PLAIN = r"(?i)\W*(c|cl|clusters?|groups?)?[\W_]*\d*\W*|true|false|yes|no|others?|rest"


def spread_out(values):
    """The same distances between rows in as few columns as possible."""
    values = values - values.mean(axis=0)
    if values.shape[1] <= values.shape[0]:
        return values
    size, left = linalg.eigh(values @ values.T)
    return left * np.sqrt(np.clip(size, 0, None))


def axes(values, keep):
    """The directions of the first components, for centred values."""
    rows, columns = values.shape
    if columns <= keep:
        return np.eye(columns)
    if rows < columns:
        size, left = linalg.eigh(values @ values.T, subset_by_index=[rows - keep, rows - 1])
        found = values.T @ left / np.sqrt(np.maximum(size, 1e-12))
    else:
        found = linalg.eigh(values.T @ values, subset_by_index=[columns - keep, columns - 1])[1]
    return found * np.sign(found[np.abs(found).argmax(axis=0), np.arange(keep)])


def signal(values, random, rounds=6, most=50):
    """How many components stand above noise.

    A strong component hides weaker ones when both are compared with the same shuffled table. So
    take out those already found, shuffle what is left, and look again.
    """
    left, size, right = linalg.svd(values - values.mean(axis=0), full_matrices=False)
    every = int((size > size[0] * 1e-9).sum())
    keep = 0
    while keep < min(most, every - 1):
        rest = values - values.mean(axis=0) - (left[:, :keep] * size[:keep]) @ right[:keep]
        top = 0
        for _ in range(rounds):
            mixed = random.permuted(rest, axis=0)
            square = mixed @ mixed.T if len(mixed) < mixed.shape[1] else mixed.T @ mixed
            top = max(top, linalg.eigvalsh(square, subset_by_index=[len(square) - 1] * 2)[0])
        more = int((size[keep:] ** 2 > top * every / (every - keep)).sum())
        if not more:
            break
        keep += more
    return min(keep, most)


def divide(points, count, tree=None, seed=SEED, starts=4):
    """K-means from several starts, one of them a hierarchical clustering."""
    from sklearn.cluster import KMeans

    best = KMeans(count, n_init=starts, random_state=seed).fit(points)
    if tree is not None:
        first = fcluster(tree, count, "maxclust") - 1
        if first.max() == count - 1:
            middles = np.stack([points[first == i].mean(axis=0) for i in range(count)])
            other = KMeans(count, init=middles, n_init=1).fit(points)
            best = min(best, other, key=lambda fit: fit.inertia_)
    return best


def distant(a, b):
    """The chance that two halves of one population have centres this far apart for their spread."""
    s, z = a.std(ddof=1), b.std(ddof=1)
    if s + z <= 0:
        return 0.0
    ratio = (b.mean() - a.mean()) / (s + z)
    error = s * s / len(a) + z * z / len(b)
    error += ratio**2 * (s * s / (2 * (len(a) - 1)) + z * z / (2 * (len(b) - 1)))
    return float(stats.t.sf((ratio - APART) * (s + z) / np.sqrt(error), len(a) + len(b) - 2))


def gap(t, second):
    """How likely a single population shows this gap between two clusters, and how full the gap is.

    t holds the position of each row on the way from the first centre to the second. A population
    with one peak can't have fewer rows midway than on both sides, for the same width.
    """
    none = 1.0, np.inf
    if min(second.sum(), (~second).sum()) < 4:
        return none
    a, b = np.sort(t[~second]), np.sort(t[second])
    way = np.median(b) - np.median(a)
    if way <= 0:
        return none
    a, b = (v[int(ENDS * len(v)) : len(v) - int(ENDS * len(v))] for v in (a, b))
    # The emptiest place lies nearer to the smaller and to the narrower of two bell curves.
    at = np.linspace(0.35, 0.65, 31)
    wide = [2.56 * way / (np.ptp(v) + 1e-12 * way) for v in (a, b)]
    low = [
        len(v) * u * np.exp(-((u * x) ** 2) / 2)
        for v, u, x in zip((a, b), wide, (at, 1 - at), strict=True)
    ]
    centre, half = np.median(t[~second]) + at[(low[0] + low[1]).argmin()] * way, MIDDLE / 2 * way
    inside = int(((t > centre - half) & (t < centre + half)).sum())
    chance, beside = 0.0, []
    for side in (a[a <= centre - half], b[b >= centre + half]):
        width = np.ptp(side) if len(side) > 2 else 0
        if not width:
            return none
        rows = len(side) - 1
        chance = max(chance, stats.binom.cdf(inside, inside + rows, 2 * half / (2 * half + width)))
        beside.append(rows / width)
    # A large cluster spills into the gap to a small one, so a clear dip is judged by their mean.
    full = float(inside / (2 * half) / np.mean(beside))
    apart = distant(t[~second], t[second])
    if apart < chance and inside / (2 * half) < FULL * min(beside):
        chance = apart
    return float(chance), full


def different(points):
    """How many rows differ from each other."""
    size = np.abs(points).max() or 1.0
    return len(np.unique(np.round(points / size, 9), axis=0))


def tried(values, keep, most, random):
    """For each number of clusters, its least clear gap and its labels.

    Clusters always look separate to the rows that they were made from. So every row is placed by
    clusters that were made without it, from the components on.
    """
    values = spread_out(values)
    rows = len(values)
    folds = 10 if rows >= 100 else 20 if rows >= 40 else rows
    part = random.permutation(rows) % folds
    points = values @ axes(values, keep)
    # Where features hold few values, such as yes and no, many rows are the same. There can't be more
    # clusters than different rows.
    kept = [part != fold for fold in range(folds)]
    most = min(most, *(different(points[rest]) for rest in kept))
    tree = linkage(points, "ward")
    labels = {k: divide(points, k, tree).labels_ for k in range(2, most + 1)}
    labels = {k: v for k, v in labels.items() if len(set(v)) == k}
    near = {k: np.full((rows, k), np.nan) for k in labels}
    for fold in range(folds):
        made, held = values[kept[fold]], values[part == fold]
        middle = made.mean(axis=0)
        turn = axes(made - middle, keep)
        inner = (made - middle) @ turn
        tree = linkage(inner, "ward")
        for k in labels:
            fit = divide(inner, k, tree, fold, 2)
            if len(set(fit.labels_)) < k:
                continue
            both = np.zeros((k, k))
            np.add.at(both, (labels[k][kept[fold]], fit.labels_), 1)
            order = linear_sum_assignment(-both)[1]
            shared = both[np.arange(k), order]
            either = both.sum(axis=1) + both.sum(axis=0)[order] - shared
            # Without these rows, another cluster may be the one that is divided. Then the two
            # sets of clusters don't correspond, and rows would land far from the gap in question.
            if (shared / either).min() >= SAME:
                far = cdist((held - middle) @ turn, fit.cluster_centers_[order], "sqeuclidean")
                near[k][part == fold] = -far / 2
    found = {}
    for k in labels:
        found[k] = 1.0, np.inf
        place = near[k][~np.isnan(near[k][:, 0])]
        if len(place) < rows / 2:
            continue
        nearest, worst = place.argmax(axis=1), (0.0, 0.0)
        for i in range(k):
            for j in range(i):
                pair = (nearest == i) | (nearest == j)
                # The difference of the two squared distances is the position between the centres.
                one = gap(place[pair, i] - place[pair, j], nearest[pair] == i)
                worst = max(worst[0], one[0]), max(worst[1], one[1])
        found[k] = worst
    return found or {2: (1.0, np.inf)}, labels


def populations(values, most, depth=0, chance=CHANCE):
    """The largest number of clusters with a clear gap between every two, then the same inside each."""
    random = np.random.default_rng(SEED)
    rows = len(values)
    keep = values.shape[1]
    if rows < 20 * keep:
        # With few rows for each feature, noise hides the groups unless most of it is left out.
        keep = max(2, min(signal(values, random), max(3, rows // 10)))
    found, labels = tried(values, keep, max(2, min(most, rows // 6)), random)
    clear = [k for k, (p, full) in found.items() if p < chance and full < FULL]
    if not clear:
        # Without a split, the p-value belongs to the one that came closest.
        p = min((p for p, full in found.values() if full < FULL), default=1.0)
        return dict(labels=np.zeros(rows, dtype=int), p=p, tried=found, first=1, keep=keep)
    best = max(clear)
    out, p, count = labels[best].copy(), found[best][0], best
    for i in range(best):
        at = np.flatnonzero(labels[best] == i)
        if depth < 3 and len(at) >= 30 and count < most:
            # Several clusters give several chances of a false split.
            inside = populations(values[at], most, depth + 1, chance / best)
            parts = inside["labels"].max()
            if parts and count + parts <= most:
                out[at] = np.where(inside["labels"] == 0, i, count - 1 + inside["labels"])
                count, p = count + parts, max(p, inside["p"])
    return dict(labels=out, p=p, tried=found, first=best, keep=keep)


class Study(solvio_v2.Study):
    """Reads tables, runs methods and writes out/result.json."""

    def __init__(self):
        super().__init__()
        # Each file as it was read, to compare with columns that the program made or changed.
        self.source_files = {}
        # The cluster of each row, for every call of clusters, with the features it used.
        self.found = []
        # Columns that hold clusters of the same rows, with the cluster of each row. A map shows
        # them, but can't test them.
        self.own = {}
        # Columns that the program made: the file's column they follow from, or None.
        self.sources = {}
        # Columns that have the name of one in a file and other values.
        self.changed = set()
        # Columns that match both the clusters and a column of the file.
        self.alike = set()
        # Whether a map or a comparison is running, and the clusters it is between.
        self.mapping, self.testing, self.between = False, False, ""
        # Names that would be the same for every comparison with one cluster, and longer ones.
        self.short = {}
        # The name of a list of genes while its sets are tested, and how many genes it has.
        self.gene_list = None

    def read(self, name):
        """Read a CSV or TSV from in/ and count its rows."""
        table = super().read(name)
        self.source_files[table.attrs["file"]] = table.copy()
        return table

    # Columns that aren't in a file

    def _files(self):
        """Every file, also those that the program read another way."""
        for path in sorted(Path("in").glob("*")):
            if path.suffix.lower() in (".csv", ".tsv") and path.name not in self.source_files:
                try:
                    self.source_files[path.name] = solvio_v2.Study().read(path.name)
                except (Problem, ValueError, StopIteration):
                    self.source_files[path.name] = pd.DataFrame()
        return self.source_files.values()

    def _original(self, table):
        """The columns of the files for the rows of this table, and which were found in the files."""
        names = set().union(*self._files())
        out, found = {c: table[c] for c in table if c in names}, set()
        for file in self.source_files.values():
            if not (table.index.is_unique and table.index.isin(file.index).all()):
                continue
            rows = file.loc[table.index]
            shared = [c for c in rows if c in table][:20]
            # Row numbers mean nothing after a join or a sort, so look for a column that still agrees.
            agree = (c for c in shared if words(rows[c]).equals(words(table[c])))
            if any(rows[c].nunique() > 1 for c in agree):
                out |= {c: rows[c] for c in rows}
                found |= set(rows)
        return out, found, names

    def _clusters(self, values, features):
        """The clusters that a column holds, if any, and whether it calls them by their numbers."""
        best = None
        for labels, used in reversed(self.found):
            if labels.index.equals(values.index):
                labels = pd.Series(labels.to_numpy(), index=values.index)
            elif (
                labels.index.is_unique
                and values.index.is_unique
                and values.index.isin(labels.index).all()
            ):
                labels = labels.loc[values.index]
            else:
                continue
            if not used & set(features):
                continue
            pairs = set(zip(values, labels, strict=True))
            if len(pairs) == values.nunique() == labels.nunique():
                if all(re.findall(r"\d+", v) == [str(i)] for v, i in pairs):
                    return labels, True
                # With one cluster, every row has the same label.
                best = best or (labels, len(pairs) == 1)
            elif follows(values, labels):
                best = best or (labels, False)
        return best or (None, False)

    def _trace(self, table, columns, features):
        """Find out where columns come from that the program made or changed."""
        original = None
        for column in columns:
            if column not in table:
                continue
            for known in (self.own, self.sources):
                known.pop(column, None)
            self.changed.discard(column)
            self.alike.discard(column)
            if original is None:
                original, found, names = self._original(table)
            values = words(table[column])
            if column in original and values.equals(words(original[column])):
                if column in found or not self._clusters(values, features)[1]:
                    continue
            elif column in original:
                self.changed.add(column)
            labels, numbered = self._clusters(values, features)
            others = {c: v for c, v in original.items() if c not in set(features)}
            others = dict(list(others.items())[:200])
            count = (values != "").sum(), values[values != ""].nunique()
            alike = [c for c, v in others.items() if (v.notna().sum(), v.nunique()) == count]
            same = [c for c in alike if words(others[c]).equals(values)]
            tests = sum(pd.api.types.is_numeric_dtype(v) for v in others.values())
            sources = same or [c for c, v in others.items() if follows(values, v, tests)]
            if labels is not None and (numbered or not sources):
                self.own[column] = labels
                continue
            if labels is not None and not same:
                # It could come from either, so there is nothing to shuffle.
                self.alike.add(column)
                sources = []
            if column in sources:
                sources = [column]
            default = column if column in names and labels is None else None
            self.sources[column] = min(
                sources, key=lambda c: original[c].nunique(), default=default
            )

    def estimate(self, name, value, low=None, high=None, p=None, null=None, statistic=None,
                 unit=None, shuffle=(), how="", level=95):  # fmt: skip
        """Report a number. statistic is a pair such as ("t", 2.1)."""
        shuffle = [shuffle] if isinstance(shuffle, str) else list(shuffle)
        how = self._how_many_listed(how) if self.gene_list else how
        if self.testing and name in self.short:
            name = self.short[name]
        if self.own.keys() & set(shuffle):
            if self.mapping:
                return
            if self.testing:
                if self.between not in name:
                    name = f"{name}, {self.between}"
                how = (
                    f"{how} Clusters are numbered from the largest. They were made from the same "
                    "features, so p-values overstate the evidence."
                )
        elif self.alike & set(shuffle):
            how = (
                f"{how} These groups match the clusters. If they were made from them, p-values "
                "overstate the evidence."
            )
        # The checks shuffle columns of the file. A column made from one of them follows it.
        follow = [None if c in self.own else self.sources.get(c, c) for c in shuffle]
        shuffle = [] if None in follow else list(dict.fromkeys(follow))
        super().estimate(
            name, value, low, high, p, null, statistic, unit, shuffle, how.strip(), level
        )

    def group(self, label, where, n):
        """Report how many rows a group has. where lists its column values."""
        made = set(where) & (self.own.keys() | self.changed)
        if self.own.keys() & made and (self.mapping or self.testing):
            return
        # The file can't confirm a group of a column that holds something else there.
        super().group(label, {} if made else where, n)

    def pca(self, table, features, by=(), scale=True, components=None):
        """Principal components, and how much variance goes with each column in by."""
        return self._map(super().pca, table, features, by, scale, components)

    def embed(self, table, features, by=(), method="umap", scale=True):
        """A UMAP or t-SNE map. How well groups separate is measured before the map is made."""
        return self._map(super().embed, table, features, by, method, scale)

    def heatmap(self, table, features, by=(), most=40):
        """The features that vary most, with rows and features in the order of a clustering."""
        return self._map(super().heatmap, table, features, by, most)

    def _map(self, draw, table, features, by, *options):
        """Color by clusters without testing how they differ, which they do by definition."""
        by = self._list(by)
        self._trace(table, by, features)
        own = [c for c in by if c in self.own]
        if own:
            print(f"{', '.join(own)}: clusters of these features, so shown and not tested.")
            attrs = dict(table.attrs)
            # Words, because many numbers would be drawn as a scale.
            table = table.assign(**{c: words(table[c]) for c in own})
            table.attrs = attrs
        self.mapping = True
        try:
            # A map can't be colored by one cluster.
            shown = [c for c in by if c not in own or table[c].nunique() > 1]
            return draw(table, features, shown, *options)
        finally:
            self.mapping = False

    def differential(self, table, features, group, high, low, adjust=(), fdr=0.05, scale=""):
        """Compare many features between two groups with moderated t-tests."""
        compared = self._compared(table, features, group, high, low)
        try:
            return super().differential(*compared, adjust, fdr, scale)
        finally:
            self.testing = False

    def counts(self, table, features, group, high, low, adjust=(), fdr=0.05, method="edger"):
        """Compare raw sequencing counts between two groups."""
        compared = self._compared(table, features, group, high, low)
        try:
            return super().counts(*compared, adjust, fdr, method)
        finally:
            self.testing = False

    def enriched(self, genes, background, name="Listed genes", sets="BP", fdr=0.05, shuffle=()):
        """Find the sets that hold more of the listed genes than chance would give.

        sets is BP, MF or CC of the Gene Ontology, or a DataFrame with a set and a gene in each row.
        """
        genes = list(genes)
        self.gene_list = str(name), len({spelled(g) for g in genes})
        try:
            return super().enriched(genes, background, name, sets, fdr, shuffle)
        finally:
            self.gene_list = None

    def _how_many_listed(self, text):
        """Say how many of the listed genes could be tested, if some have no annotation."""
        given = self.gene_list[1]

        def said(m):
            used = int(m[2].replace(",", ""))
            if used == given:
                return m[0]
            return f"{m[1]} the {used:,} annotated genes of {given:,} listed"

        return re.sub(r"\b(among|of) ([\d,]+) listed genes", said, text)

    def describe(self, text):
        """Add to the description of the method."""
        if self.gene_list:
            # Several lists are tested in turn, so each description names its own.
            text = f"{self.gene_list[0]}: {self._how_many_listed(str(text))}"
        super().describe(text)

    def _compared(self, table, features, group, high, low):
        """Name clusters by their number, so that comparing each one in turn gives different names."""
        self._trace(table, [group], features)
        self.testing, self.short = True, {}
        if group not in self.own:
            return table, features, group, high, low
        labels, values = self.own[group], words(table[group])
        ends = spelled(high), spelled(low)
        first, second = (sorted(set(labels[values == v])) for v in ends)
        if not first or not second:
            return table, features, group, high, low
        rest = len(second) > 1 and len(first) + len(second) == labels.nunique()
        names = []
        for word, held in zip(ends, (first, second), strict=True):
            text = f"cluster{'s' * (len(held) > 1)} " + " and ".join(map(str, held))
            if not re.fullmatch(PLAIN, word):
                # The researcher's own word for these clusters.
                text = f"{word} ({text})"
            elif rest and held is second:
                text = "the other clusters"
            names.append(text)
        self.between = f"{names[0]} minus {names[1]}"
        self.short = {
            f"{way} in {names[0]}": f"{way} in {names[0]} than in {names[1]}"
            for way in ("Higher", "Lower")
        }
        made = table.assign(**{group: values.map(dict(zip(ends, names, strict=True)))})
        made.attrs = dict(table.attrs)
        return made, features, group, *names

    def figure(self, fig, name, caption):
        """Save a Matplotlib figure to out/."""
        super().figure(fig, self._fresh(name), caption)

    def csv(self, table, name, caption):
        """Save a table to out/."""
        super().csv(table, self._fresh(name), caption)

    def _fresh(self, name):
        """A new name for a second file of one kind, such as a volcano plot for each cluster."""
        taken = {o["path"] for o in self.outputs}
        stem, dot, kind = str(name).rpartition(".")
        # A run can return 20 files. Keep room for the program's own.
        if name not in taken or len(taken) > 14:
            return name
        return next(n for i in range(2, 99) if (n := f"{stem}-{i}{dot}{kind}") not in taken)

    # Clusters

    def clusters(self, table, features, by=(), k=None, most=15, scale=True):
        """Find groups of rows with clear gaps between them, and the features that mark each one."""
        from sklearn.metrics import adjusted_rand_score, silhouette_score
        from sklearn.neighbors import KNeighborsClassifier

        by = self._list(by)
        self.used.append("clusters")
        values, names = self._matrix(table, [f for f in features if f not in by], scale=scale)
        n = len(values)
        if n < 20:
            raise Problem(f"Clustering needs at least 20 rows and has {n}.")
        if k is not None and not 2 <= int(k) <= min(30, n // 3):
            raise Problem(f"Choose between 2 and {min(30, n // 3)} clusters.")
        most = max(2, min(int(most), 25))
        random = np.random.default_rng(SEED)
        pick = np.sort(random.choice(n, SAMPLED, replace=False)) if n > SAMPLED else np.arange(n)
        seen, how = populations(values[pick], most), scaling(scale)
        if float(np.median(np.abs(stats.skew(values, axis=0)))) > 0.5:
            # Long tails can hide groups, but ranks blur markers that are either on or off.
            ranked = special.ndtri((stats.rankdata(values, axis=0) - 0.5) / n)
            ranked = ranked / ranked.std(axis=0, ddof=1)
            other = populations(ranked[pick], most)
            if other["labels"].max() > seen["labels"].max():
                seen, values = other, ranked
                how = "Each feature is replaced by normal scores of its ranks first."
                self.note(
                    "Most features were skewed, so each was replaced by normal scores of its ranks. "
                    "That showed more groups than the values themselves."
                )
        labels, best = seen["labels"], int(seen["labels"].max()) + 1
        scores = self._components(values)[0][:, : seen["keep"]]
        final = int(k) if k is not None else best
        if final != best:
            tree = linkage(scores[pick], "ward")
            labels = divide(scores[pick], final, tree, starts=10).labels_
        if len(pick) < n and final > 1:
            wide = self._components(values)[0][:, :50]
            near = KNeighborsClassifier(min(15, len(pick) // 20)).fit(wide[pick], labels)
            labels = near.predict(wide)
        labels = np.zeros(n, dtype=int) if final == 1 else labels
        order = np.argsort(-np.bincount(labels, minlength=final), kind="stable")
        labels = np.argsort(order)[labels] + 1
        inner = best - seen["first"]
        self.describe(
            f"K-means clustering of {n:,} rows on "
            + (f"{seen['keep']} principal components of " if seen["keep"] < len(names) else "")
            + f"{len(names):,} features{' scaled to equal variance' if scale else ''}. Every number of "
            f"clusters from 2 to {max(seen['tried'])} was tried. The largest was kept that leaves a "
            "clear gap between every two clusters: fewer rows midway between the centres than a "
            "single population could have, and less than half as many as beside the gap for the same "
            "width. Each row was placed by matching clusters made without it. Each cluster was then "
            "searched for groups inside it in the same way."
        )
        if float(np.median([table[c].nunique() for c in names])) <= 5:
            self.note(
                "Most features have only a few different values. Clusters of such rows can be "
                "combinations of values and not separate populations."
            )
        if len(pick) < n:
            self.note(
                f"The number of clusters was found in {len(pick):,} rows chosen at random. The other "
                "rows joined the cluster of their nearest neighbours."
            )
        self.estimate(
            "Number of clusters supported", best, p=seen["p"],
            how="The largest number of k-means clusters with a clear gap between every two. For each "
            "number, project the rows of every pair on the line between their centres, placing each row "
            "by centres made without it. A gap is clear if a strip midway holds under half the rows of "
            "an equal strip at each centre. BIC and silhouette width don't measure this and merge close "
            f"groups. {how} 1 if there is no clear gap. The p-value is for the least clear gap.",
        )  # fmt: skip
        clear = [str(c) for c, (p, full) in seen["tried"].items() if p < CHANCE and full < FULL]
        print(
            f"Of 2 to {max(seen['tried'])} clusters, these numbers leave a clear gap between every two:",
            ", ".join(clear) or "none",
        )
        if inner:
            print(f"Looking inside these clusters added {inner}.")
        if best >= most:
            self.note(f"No more than {most} clusters were looked for, so there may be more.")
        if final > 1:
            self.estimate(
                "Average silhouette width", silhouette_score(values[pick], labels[pick]),
                how=f"For the clusters reported here. Measured on all of the features. {how} Near 1 "
                "is well separated and near 0 is not. It falls as more features carry no groups.",
            )  # fmt: skip
            again = []
            for i in range(20):
                part = np.random.default_rng(SEED + i).choice(n, int(0.8 * n), replace=False)
                part = np.sort(part[: 2 * SAMPLED])
                fit = divide(scores[part], final, linkage(scores[part], "ward"))
                again.append(adjusted_rand_score(labels[part], fit.labels_))
            self.estimate(
                "Agreement when 20% of rows are left out", float(np.median(again)),
                how=f"Median adjusted Rand index over 20 repeats. {how} 1 means the same clusters "
                "every time and 0 means no more agreement than chance.",
            )  # fmt: skip
            if final != best:
                self.note(
                    f"The {final} clusters were requested. The data "
                    + (f"support {best}." if best > 1 else "don't support separate groups.")
                )
        else:
            self.note("No clusters were assigned, because the data look like a single population.")
        marks = self._marks(table, names, labels, final, scale)
        for column in by:
            known, words, levels = self._labels(table, column)
            if levels is not None and final > 1:
                self.estimate(
                    f"Agreement between clusters and {column}",
                    adjusted_rand_score(list(words[known]), labels[known]),
                    how="Adjusted Rand index. 1 means identical groups and 0 no more than chance.",
                )
        self._gaps(scores, labels, final, seen)
        if final > 1:
            out = self._beside(table, by, pd.DataFrame(dict(cluster=labels)))
            self.csv(out, "clusters.csv", "Cluster of each row.")
            self.note(
                "The clusters were made from these features, so testing the same features for "
                "differences between clusters would overstate the evidence."
            )
        self.found.append((pd.Series(labels, index=table.index), set(names)))
        return dict(labels=labels, supported=best, p=seen["p"], markers=marks)

    def _marks(self, table, names, labels, final, scale):
        """The features that set each cluster apart, as a table, a figure and part of its label."""
        if final < 2:
            self.group("All rows", {}, len(table))
            return pd.DataFrame(
                columns=["cluster", "feature", "mean", "mean_elsewhere", "difference_sd"]
            )
        plt = solvio_v1.plt
        data = table[names].to_numpy(dtype=float)
        spread = np.nanstd(data, axis=0, ddof=1)
        inside = np.stack([np.nanmean(data[labels == i], axis=0) for i in range(1, final + 1)])
        beside = np.stack([np.nanmean(data[labels != i], axis=0) for i in range(1, final + 1)])
        apart = (inside - beside) / spread
        rows, chosen = [], []
        for i in range(final):
            strong = np.argsort(-np.abs(apart[i]), kind="stable")
            rows.append(
                pd.DataFrame(
                    dict(
                        cluster=i + 1, feature=np.array(names, dtype=object)[strong],
                        mean=inside[i][strong], mean_elsewhere=beside[i][strong],
                        difference_sd=apart[i][strong],
                    )
                )
            )  # fmt: skip
            said = []
            for word, sign in (("high", 1), ("low", -1)):
                top = [
                    j
                    for j in np.argsort(-sign * apart[i], kind="stable")[:3]
                    if sign * apart[i][j] > 0.7
                ]
                if top:
                    said.append(f"{word} " + ", ".join(names[j][:18] for j in top))
                    chosen += top
            text = f"Cluster {i + 1}" + (f": {'; '.join(said)}" if said else "")
            self.group(text, {}, int((labels == i + 1).sum()))
            print(f"{text} ({int((labels == i + 1).sum())} rows)")
        marks = pd.concat(rows, ignore_index=True)
        self.csv(marks, "cluster_markers.csv", "Mean of each feature in each cluster and in all other "
                 "rows, with the difference in standard deviations.")  # fmt: skip
        show = list(range(len(names))) if len(names) <= 40 else list(dict.fromkeys(chosen))[:40]
        show = show or list(np.argsort(-np.abs(apart).max(axis=0))[:40])
        # Put features next to the cluster that they mark most.
        show.sort(key=lambda j: (int(apart[:, j].argmax()), -apart[:, j].max()))
        limit = max(1.0, float(np.abs(apart[:, show]).max()))
        fig, axis = plt.subplots(figsize=(max(5, 0.32 * len(show) + 2.4), 0.42 * final + 1.9))
        drawn = axis.imshow(apart[:, show], cmap="RdBu_r", vmin=-limit, vmax=limit, aspect="auto")
        axis.set_xticks(
            range(len(show)), [names[j][:24] for j in show], rotation=60, ha="right", fontsize=8
        )
        axis.set_yticks(range(final), [f"Cluster {i + 1}" for i in range(final)], fontsize=9)
        axis.spines[:].set_visible(False)
        fig.colorbar(drawn, ax=axis, label="Difference from other rows (SD)", shrink=0.9)
        fig.tight_layout()
        self.figure(fig, "cluster_markers.png", "How far the mean of each feature in a cluster lies "
                    "above (red) or below (blue) that of all other rows.")  # fmt: skip
        return marks

    def _gaps(self, scores, labels, final, seen):
        """The clusters on two components, and how clear the gaps are for each number of clusters."""
        plt = solvio_v1.plt
        fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.4))
        words = np.array([str(i) for i in labels], dtype=object)
        levels = [str(i) for i in range(1, final + 1)]
        if scores.shape[1] < 2:
            # Features that rise and fall together leave a single component.
            scores = np.c_[scores, np.zeros(len(scores))]
        self._paint(
            left, scores[:, :2], words if final > 1 else None, levels, "Cluster", ["PC1", "PC2"]
        )
        counts = np.array(list(seen["tried"]))
        full = np.array([min(v[1], 1.2) for v in seen["tried"].values()]) * 100
        clear = np.array([p < CHANCE and f < FULL for p, f in seen["tried"].values()])
        right.plot(counts, full, color="#BBBBBB", zorder=1)
        for at, color, text in (
            (clear, solvio_v1.COLORS[0], "Clear gap between every two clusters"),
            (~clear, solvio_v1.COLORS[1], "At least one gap is not clear"),
        ):
            if at.any():
                right.scatter(counts[at], full[at], color=color, label=text, zorder=2,
                              marker="o" if text.startswith("Clear") else "X")  # fmt: skip
        right.axhline(100 * FULL, color="#666666", linewidth=1, linestyle="--")
        right.set_ylim(-4, 125)
        right.set_xlabel("Number of clusters")
        right.set_ylabel("Rows left in the weakest gap (%)")
        right.set_xticks(counts)
        right.spines[["top", "right"]].set_visible(False)
        right.legend(
            frameon=False, fontsize=8, loc="lower right" if full[-1] > 60 else "upper left"
        )
        fig.tight_layout()
        inner = int(seen["labels"].max()) + 1 - seen["first"]
        more = f" Looking inside them then added {inner}." if inner else ""
        self.figure(fig, "clusters.png", "Left, rows on the first two principal components. Right, how "
                    "full the weakest gap between two clusters is, compared with the clusters beside "
                    "it, for each number of clusters." + more)  # fmt: skip


def words(column):
    """Every entry as the file writes it, and nothing for a blank."""
    return column.map(lambda v: "" if pd.isna(v) else spelled(v))


def follows(values, source, tests=1):
    """Whether each value of one column decides the other, such as an age group made from an age.

    tests is how many columns of numbers are looked at, since one of them may fit by chance.
    """
    known = source.notna().to_numpy() & (values != "").to_numpy()
    pair = pd.DataFrame(dict(source=source.to_numpy()[known], value=values.to_numpy()[known]))
    if len(pair) < 4 or pair.value.nunique() < 2 or pair.source.nunique() < pair.value.nunique():
        return False
    if pair.source.nunique() <= len(pair) / 2:
        return bool((pair.groupby("source").value.nunique() == 1).all())
    if not pd.api.types.is_numeric_dtype(pair.source):
        # Every ID decides everything, which says nothing.
        return False
    if pair.source.is_monotonic_increasing or pair.source.is_monotonic_decreasing:
        # Rows in the order of this column may be in the order of anything else too.
        return False
    if pair.source.is_unique and (pair.source % 1 == 0).all():
        # Numbers given to patients or samples.
        return False
    steps = pair.sort_values("source", kind="stable").value
    sizes = steps.value_counts().to_numpy()
    if int((steps != steps.shift()).sum()) != len(sizes):
        return False
    # In a small table, an unrelated column often separates two groups.
    ways = special.gammaln(len(steps) + 1) - special.gammaln(sizes + 1).sum()
    return bool(tests * np.exp(special.gammaln(len(sizes) + 1) - ways) < 0.01)
