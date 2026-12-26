"""Independent reference fits for bounded, versioned project projections.

No user programs, raw strings, or file paths enter the numerical solver. The
isolated runner fits the original columns in R without receiving these estimates.
"""

import math
from statistics import NormalDist

Z = NormalDist().inv_cdf(0.975)


def critical(df):
    # Cornish-Fisher through df^-3. Use direct inversion for smaller samples.
    if df >= 100:
        z = Z
        return (
            z
            + (z**3 + z) / (4 * df)
            + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * df**3)
        )
    lo, hi = 0.0, 15.0
    for _ in range(50):
        x = (lo + hi) / 2
        a = math.atan(x / math.sqrt(df))
        # Central t probability = integral cos^(df-1) from 0 to a, normalized.
        s, c = math.sin(a), math.cos(a)
        area, total = (s, 1.0) if df % 2 == 0 else (a, math.pi / 2)
        for k in range(2 + int(df % 2 == 0), df, 2):
            area = (s * c ** (k - 1) + (k - 1) * area) / k
            total *= (k - 1) / k
        if area / total < 0.95:
            lo = x
        else:
            hi = x
    return (lo + hi) / 2


def centered(x):
    mean = math.fsum(x) / len(x)
    return [v - mean for v in x]


def inverse(gram):
    size = len(gram)
    # Solve against the identity in a single elimination. Standardizing the
    # predictors makes the pivot tolerance independent of their original units.
    rows = [row + [float(i == j) for j in range(size)] for i, row in enumerate(gram)]
    for i, row in enumerate(rows):
        if row[i] <= gram[i][i] * 1e-8:
            raise ValueError("Singular design")
        rows[i] = [value / row[i] for value in row]
        for j, other in enumerate(rows):
            if j != i:
                rows[j] = [a - other[i] * b for a, b in zip(other, rows[i], strict=True)]
    inv = [row[size:] for row in rows]
    if any(not 0 < row[i] * gram[i][i] < 1e8 for i, row in enumerate(inv)):
        raise ValueError("Unstable design")
    return inv


def fit(cols, binary, term=0):
    """Standardized least squares with HC3, or logistic Fisher scoring."""
    y, *xs = cols
    n = len(y)
    if term:
        xs.insert(0, [a * b for a, b in zip(centered(cols[1]), centered(cols[term]), strict=True)])
    if n < max(20, 5 * (len(xs) + 1)) or (binary and min(sum(y), n - sum(y)) < 10 * len(xs)):
        raise ValueError("Too few independent observations or events")
    x = [[1.0] * n]
    for i, col in enumerate(xs):
        delta = centered(col)
        scale = math.sqrt(math.sumprod(delta, delta) / n)
        if not scale:
            raise ValueError("Constant predictor")
        if i == 0:
            unit = scale
        x.append([v / scale for v in delta])
    design = list(zip(*x, strict=True))
    if binary:
        beta = [0.0] * len(x)
        for _ in range(40):
            eta = [math.sumprod(r, beta) for r in design]
            if any(abs(z) > 32 for z in eta):
                raise ValueError("Extreme log odds")
            p = [1 / (1 + math.exp(-z)) for z in eta]
            w = [v * (1 - v) for v in p]
            weighted = [[v * t for v, t in zip(col, w, strict=True)] for col in x]
            inv = inverse([[math.sumprod(a, b) for a in x] for b in weighted])
            residual = [v - t for v, t in zip(y, p, strict=True)]
            score = [math.sumprod(a, residual) for a in x]
            change = [math.sumprod(row, score) for row in inv]
            if max(map(abs, change)) < 1e-10:
                break
            beta = [b + d for b, d in zip(beta, change, strict=True)]
        else:
            raise ValueError("Unconverged logistic model")
        width = Z * math.sqrt(inv[1][1])
    else:
        inv = inverse([[math.sumprod(a, b) for a in x] for b in x])
        moment = [math.sumprod(a, y) for a in x]
        beta = [math.sumprod(row, moment) for row in inv]
        squares = []
        for r, v in zip(design, y, strict=True):
            weights = [math.sumprod(a, r) for a in inv]
            h = math.sumprod(r, weights)
            if h >= 1 - 1e-8:
                raise ValueError("Extreme leverage")
            squares.append((weights[1] * (v - math.sumprod(r, beta)) / (1 - h)) ** 2)
        width = critical(n - len(x)) * math.sqrt(math.fsum(squares))
        if width <= 1e-12 * max(abs(beta[1]), 1e-15):
            raise ValueError("Degenerate residuals")
    estimates = [(beta[1] + offset) / unit for offset in (0, -width, width)]
    if binary:
        estimates = list(map(math.exp, estimates))
    if any(not math.isfinite(v) or abs(v) >= 1e100 or (binary and v <= 0) for v in estimates):
        raise ValueError("Unstable estimate")
    return [term, n, *estimates]


def references(matrix, binary):
    complete = [r for r in matrix if None not in r]
    if not complete:
        raise ValueError("No complete rows")
    cols = list(zip(*complete, strict=True))
    primary = fit(cols, binary)
    crude = fit(cols[:2], binary)

    def optional(data, term=0):
        try:
            return fit(data, binary, term)
        except (ArithmeticError, ValueError):
            return None

    checks = [primary]
    for term in range(1, len(cols)):
        if term == 1 and len(set(cols[1])) < 5:
            continue
        if row := optional(cols, term):
            checks.append(row)

    def alone(row):
        return [row] if row else None

    available = None
    if len(matrix) > len(complete):
        available = alone(optional(list(zip(*matrix, strict=True))[:2]))
    omissions = [
        alone(optional(cols[:i] + cols[i + 1 :])) if len(cols) > 3 else None
        for i in range(2, len(cols))
    ]
    joint = None
    if len(cols) < 6 and len(checks) > 2 and checks[1][0] == 1:
        expanded = cols + [[v * v for v in centered(cols[1])]]
        fits = [optional(expanded, t[0]) for t in checks if t[0] != 1]
        if all(fits):
            joint = fits
    return checks, dict(crude=[crude], available=available, omissions=omissions, joint=joint)
