"""Random intercept and slope REML from schedule-specific sufficient statistics."""

import json
import math
from itertools import combinations_with_replacement
from pathlib import Path

if __package__:
    from . import clinical
else:
    import clinical

STAGES = ("linear", "quadratic", "retained")
dot = math.sumprod


def basis(t, nc, quadratic):
    # (input index, multiplier) for every fixed-effect column. The first
    # nc columns in the stored second moments are 1, optional arm and controls.
    powers = [1.0, t, t * t] if quadratic else [1.0, t]
    return [(j, v) for j in range(min(2, nc)) for v in powers] + [(j, 1.0) for j in range(2, nc)]


def prepare(rows, scale, quadratic):
    """Accumulate W'W and W'Z columns by schedule, W=[y,X], Z=[1,time]."""
    nc = rows[0]["nc"]
    center, unit = scale
    dim = len(basis(0, nc, quadratic)) + 1
    pairs = list(combinations_with_replacement(range(dim), 2))
    total = [0.0] * len(pairs)
    blocks = []
    for row in rows:
        times = [(t - center) / unit for t in row["times"]]
        m = row["matrix"]
        layout = [[(nc + j, 1.0), *basis(t, nc, quadratic)] for j, t in enumerate(times)]
        # sums per person for the first and second columns of Z
        sums = []
        for power in (0, 1):
            cols = []
            for col in zip(*layout, strict=True):
                weights = {}
                for (j, v), t in zip(col, times, strict=True):
                    weights[j] = weights.get(j, 0.0) + v * t**power
                cols.append(weights)
            sums.append(cols)

        def cross(a, b, m=m):
            return math.fsum(v * w * m[j][k] for j, v in a.items() for k, w in b.items())

        terms = []
        for pos, (j, k) in enumerate(pairs):
            for x in layout:
                a, v = x[j]
                b, w = x[k]
                total[pos] += v * w * m[a][b]
            u, v = sums
            terms.append(
                (cross(u[j], u[k]), cross(u[j], v[k]) + cross(v[j], u[k]), cross(v[j], v[k]))
            )
        blocks.append((m[0][0], len(times), math.fsum(times), dot(times, times), terms))
    return total, blocks, pairs, dim


def inverse_and_logdet(a):
    """Gauss-Jordan elimination on the small positive definite fixed-effect block."""
    p = len(a)
    scales = [math.sqrt(a[i][i]) for i in range(p)]
    mat = [
        [v / scales[i] / scales[j] for j, v in enumerate(row)] + [float(i == j) for j in range(p)]
        for i, row in enumerate(a)
    ]
    logdet = 0.0
    for j in range(p):
        d = mat[j][j]
        if d < 1e-10:
            raise ValueError("Collinear predictors.")
        logdet += math.log(d) + 2 * math.log(scales[j])
        pivot = mat[j] = [v / d for v in mat[j]]
        for k in range(p):
            if k != j:
                mat[k] = [v - mat[k][j] * u for v, u in zip(mat[k], pivot, strict=True)]
    return [
        [v / scales[i] / scales[j] for j, v in enumerate(row[p:])] for i, row in enumerate(mat)
    ], logdet


def profile(prepared, theta):
    """Profile out fixed effects and residual variance. Differentiate REML
    with respect to the Cholesky factor of the relative random covariance."""
    total, blocks, pairs, dim = prepared
    if max(map(abs, theta)) > 20:
        raise ValueError("Unstable variance ratio.")
    a, b, c = math.exp(theta[0]), theta[1], math.exp(theta[2])
    g, h, k = a * a, a * b, b * b + c * c
    det = (a * c) ** 2
    tri = total.copy()
    logdet = 0.0
    nobs = 0
    parts = []
    for people, n, s, q, terms in blocks:
        # Woodbury correction A=(I+G Z'Z)^-1 G
        d = 1 + g * n + 2 * h * s + k * q + det * (n * q - s * s)
        logdet += people * math.log(d)
        nobs += people * n
        x, y, z = (g + det * q) / d, (h - det * s) / d, (k + det * n) / d
        for i, (u, v, w) in enumerate(terms):
            tri[i] -= x * u + y * v + z * w
        parts.append((people, n, s, q, terms, x, y, z))
    m = [[0.0] * dim for _ in range(dim)]
    for (i, j), v in zip(pairs, tri, strict=True):
        m[i][j] = m[j][i] = v
    inv, logx = inverse_and_logdet([r[1:] for r in m[1:]])
    beta = [dot(row, m[0][1:]) for row in inv]
    rss = m[0][0] - dot(beta, m[0][1:])
    if rss <= 1e-11 * m[0][0]:
        raise ValueError("Insufficient residual variation.")
    df = nobs - len(beta)
    var = rss / df
    # Contract d(W'V^-1 W) with the residual contrast and trace term.
    contrast = [-1.0, *beta]
    weights = [
        (contrast[i] * contrast[j] / var + (inv[i - 1][j - 1] if i and j else 0.0))
        * (1 if i == j else 2)
        for i, j in pairs
    ]
    dg = dh = dk = 0.0
    for people, n, s, q, terms, x, y, z in parts:
        # dA=(I-A Z'Z) dG (I-Z'Z A)
        left, r, u, v = 1 - x * n - y * s, -x * s - y * q, -y * n - z * s, 1 - y * s - z * q
        xx, xy, yy = (dot(weights, t) for t in zip(*terms, strict=True))
        dg += people * (n * left + s * u) - xx * left * left - xy * left * u - yy * u * u
        dh += (
            2 * people * (s * left + q * u)
            - 2 * xx * left * r
            - xy * (left * v + r * u)
            - 2 * yy * u * v
        )
        dk += people * (s * r + q * v) - xx * r * r - xy * r * v - yy * v * v
    grad = [(2 * g * dg + h * dh) / nobs, (a * dh + 2 * b * dk) / nobs, 2 * c * c * dk / nobs]
    value = (logdet + logx + df * math.log(var)) / nobs
    if not all(map(math.isfinite, [value, *grad])):
        raise ValueError("Invalid likelihood.")
    return value, grad, beta, inv, var, (g, h, k)


def optimize(prepared):
    # Inverse BFGS, with an Armijo backtrack and a score stopping rule.
    theta = [0.0, 0.0, -0.5]
    state = profile(prepared, theta)
    H = [[float(i == j) for j in range(3)] for i in range(3)]
    for _ in range(90):
        f, grad = state[:2]
        if max(map(abs, grad)) < 1e-5:
            # Near a stationary point, decreases in deviance can be smaller
            # than roundoff. Refine the analytic score by Newton iteration.
            jac = []
            for i in range(3):
                eps = 1e-5
                plus, minus = theta.copy(), theta.copy()
                plus[i] += eps
                minus[i] -= eps
                a = profile(prepared, plus)[1]
                b = profile(prepared, minus)[1]
                jac.append([(x - y) / (2 * eps) for x, y in zip(a, b, strict=True)])
            delta, _ = clinical.solve(jac, grad, 0)
            if max(map(abs, delta)) > 0.25:
                raise ValueError("Unstable variance solution.")
            theta = [v - d for v, d in zip(theta, delta, strict=True)]
            state = profile(prepared, theta)
            if max(map(abs, delta)) > 1e-7 or max(map(abs, state[1])) > 2e-11:
                continue
            g, h, k = state[-1]
            if min(g, k) < 1e-7 or g * k - h * h < 1e-6 * g * k:
                raise ValueError("Random effects on a boundary.")
            return state
        move = [-dot(r, grad) for r in H]
        for _ in range(22):
            trial = [u + v for u, v in zip(theta, move, strict=True)]
            try:
                new = profile(prepared, trial)
                if new[0] <= f + 1e-4 * dot(grad, move) + 2e-14:
                    break
            except (ArithmeticError, ValueError):
                pass
            move = [v / 2 for v in move]
        else:
            break
        diff = [v - u for u, v in zip(grad, new[1], strict=True)]
        norm = dot(move, diff)
        if norm > 1e-25:
            hd = [dot(r, diff) for r in H]
            c = (1 + dot(diff, hd) / norm) / norm
            for i in range(3):
                for j in range(3):
                    H[i][j] += c * move[i] * move[j] - (hd[i] * move[j] + hd[j] * move[i]) / norm
        theta, state = trial, new
    raise ValueError("No stable random-slope solution.")


def interval(beta, inv, var, x):
    return clinical.interval(dot(beta, x), math.sqrt(var * dot(x, [dot(r, x) for r in inv])))


def fit(rows, scale, quadratic):
    nc = rows[0]["nc"]
    n = sum(r["matrix"][0][0] for r in rows)
    repeated = [0.0, 0.0] if nc > 1 else [0.0]
    for r in rows:
        if len(r["times"]) >= 3:
            m = r["matrix"]
            repeated[0] += m[0][0]
            if nc > 1:
                repeated[1] += m[0][1]
                repeated[0] -= m[0][1]
    if min(repeated) < 10 or sum(repeated) < 30:
        return dict(
            warning="Need 30 people with at least three complete visits and at least ten per group.",
            people=n,
        )
    _, _, beta, inv, var, (g, h, k) = optimize(prepare(rows, scale, quadratic))
    center, unit = scale
    target = (3 if quadratic else 2) if nc > 1 else 0

    def component(i):
        return interval(
            beta, inv, var, [float(j == target + i) / unit**i for j in range(len(beta))]
        )

    out = dict(
        people=n,
        beta=beta,
        scale=scale,
        residual=var,
        slopeSD=math.sqrt(k * var) / unit,
        interceptSD=math.sqrt(g * var),
        correlation=h / math.sqrt(g * k),
        effect=component(1),
    )
    if quadratic:
        out["curvature"] = component(2)
    # Fixed-effect contrasts in change from the first observed time.
    out["curve"] = []
    for i in range(21):
        t = i / 10 - 1
        x = [0.0] * len(beta)
        x[target + 1] = t + 1
        if quadratic:
            x[target + 2] = t * t - 1
        out["curve"].append(dict(time=center + t * unit, **interval(beta, inv, var, x)))
    return out


def execute(stage, rows):
    if stage not in STAGES:
        raise ValueError("Unknown model")
    if not rows:
        return dict(warning="No complete observations.")
    lo = min(r["times"][0] for r in rows)
    hi = max(r["times"][-1] for r in rows)
    scale = [(hi + lo) / 2, (hi - lo) / 2]
    if stage == "retained":
        keep = [
            r for r in rows if not r["missing"] and r["times"][0] == lo and r["times"][-1] == hi
        ]
        if len(keep) == len(rows):
            return dict(
                warning="All contributing participants span the observation window with complete recorded rows."
            )
        if not keep:
            return dict(
                warning="No participants with complete recorded rows span both ends of the window."
            )
        rows = keep
    try:
        return fit(rows, scale, stage == "quadratic")
    except (ArithmeticError, ValueError):
        return dict(
            warning="Random-slope fit withheld. Check visit coverage, variation and convergence."
        )


def validate(train, rows):
    """Frozen marginal predictions, scored without estimating subject effects in B."""
    center, unit = train["linear"]["scale"]
    total = used = 0
    sse = {"linear": 0.0, "quadratic": 0.0}
    for r in rows:
        m, nc = r["matrix"], r["nc"]
        for j, time in enumerate(r["times"]):
            total += m[0][0]
            t = (time - center) / unit
            if abs(t) > 1 + 1e-12:
                continue
            used += m[0][0]
            for key in sse:
                v = [0.0] * len(m)
                v[nc + j] = 1.0
                for b, (i, x) in zip(
                    train[key]["beta"], basis(t, nc, key == "quadratic"), strict=True
                ):
                    v[i] -= b * x
                sse[key] += dot(v, [dot(v, a) for a in m])
    if not used or min(sse.values()) < 0:
        return dict(
            warning="No overlapping visits or insufficient numerical precision for prediction."
        )
    return dict(used=used, total=total, **{k: math.sqrt(x / used) for k, x in sse.items()})


def report(groups, specs, saved=False):
    cohorts = []
    for g in groups:
        data = g["endpoints"][0]
        out = {k: v for k, v in data.items() if k not in ("rows", "outputs")}
        for stage in STAGES:
            out[stage] = data["outputs"][stage] if saved else execute(stage, data["rows"])
        cohorts.append(dict(total=g["total"], complete=g["complete"], endpoints=[out]))
    result = dict(cohorts=cohorts)
    if len(groups) == 2:
        train = cohorts[0]["endpoints"][0]
        if all("beta" in train[k] for k in ("linear", "quadratic")):
            result["validation"] = validate(train, groups[1]["endpoints"][0]["rows"])
        else:
            result["validation"] = dict(
                warning="Both source models must be estimable for validation."
            )
    return result


if __name__ == "__main__":
    saved = json.loads(Path("moments.json").read_text())
    actual = report(saved["groups"], saved["endpoints"])
    if not clinical.matches(saved["report"], actual):
        raise ValueError("Replay differs")
    print(json.dumps(actual, allow_nan=False))
    print("All estimates reproduced from batch statistics.")
