"""Input rows are [participant number, x, y] for complete visits only."""

import math
from itertools import groupby

from scipy.stats import pearsonr, spearmanr


def correlations(pairs):
    if len(pairs) < 2 or any(len(set(axis)) < 2 for axis in zip(*pairs, strict=True)):
        return [None, None]
    x, y = zip(*pairs, strict=True)
    return [float(pearsonr(x, y).statistic), float(spearmanr(x, y).statistic)]


def analyze(rows):
    # Include exactly the same paired visits in both summaries.
    means = []
    ordered = sorted(rows, key=lambda row: row[0])
    for participant, subset in groupby(ordered, key=lambda row: row[0]):
        visits = list(subset)
        n = len(visits)
        x = math.fsum(row[1] for row in visits) / n
        y = math.fsum(row[2] for row in visits) / n
        means.append([participant, n, x, y])
    return {
        "means": means,
        "pooled": correlations([row[1:] for row in rows]),
        "participants": correlations([row[2:] for row in means]),
    }
