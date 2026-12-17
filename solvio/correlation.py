"""Independent verification of saved coefficients against complete plotted pairs."""

from math import fsum, isclose, sqrt
from statistics import mean


def ranks(values):
    """One-based average ranks for ties."""
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[start]] == values[order[end]]:
            end += 1
        for i in order[start:end]:
            result[i] = (start + end + 1) / 2
        start = end
    return result


def correlation(x, y):
    def normalized(values):
        span = max(values) - min(values)
        if not span:
            raise ValueError("Constant axis")
        scaled = [(v - values[0]) / span for v in values]
        center = mean(scaled)
        norm = sqrt(fsum((v - center) ** 2 for v in scaled))
        return [(v - center) / norm for v in scaled]

    dot = fsum(a * b for a, b in zip(normalized(x), normalized(y), strict=True))
    return max(-1.0, min(1.0, dot))


def verified_coefficients(pairs, values):
    x, y = zip(*pairs, strict=True)
    pearson, spearman = correlation(x, y), correlation(ranks(x), ranks(y))
    for value, estimate in zip(values, (pearson, spearman), strict=True):
        if not isclose(value, estimate, abs_tol=1e-9, rel_tol=1e-9):
            raise ValueError("Correlations disagree with the saved summary.")
    return pearson, spearman
