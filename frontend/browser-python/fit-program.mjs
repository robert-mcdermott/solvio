// The page and worker independently build the script from the same closed vocabulary.
// No labels, data or caller-supplied expressions are interpolated into the program.
export function fitProgram(recipe) {
  const { operation, xScale, yScale } = recipe
  if (
    Object.keys(recipe).length !== 3 ||
    !['ols', 'theil_sen'].includes(operation) ||
    ![xScale, yScale].every((s) => s === 'linear' || s === 'log10')
  )
    throw Error('Invalid fit settings.')
  const x = xScale === 'log10' ? 'math.log10(a)' : 'a'
  const y = yScale === 'log10' ? 'math.log10(b)' : 'b'
  const ols = operation === 'ols'
  const estimate = ols
    ? `    mx, my = math.fsum(dx) / n, math.fsum(dy) / n
    xx = math.fsum((a - mx) ** 2 for a in dx)
    xy = math.fsum((a - mx) * (b - my) for a, b in zip(dx, dy))
    slope = xy / xx
    offset = my - slope * mx`
    : `    # Theil-Sen with joint intercept. Tied predictors give no slope.
    slope = median(
        (y[j] - y[i]) / (x[j] - x[i])
        for i in range(n) for j in range(i)
        if x[i] != x[j]
    )
    offset = median(b - slope * a for a, b in zip(dx, dy))`
  return `# Solvio · ${ols ? 'Ordinary least squares' : 'Theil-Sen'} · read complete [x, y] pairs from standard input
import json
import math
import sys
from statistics import median


def analyze(pairs):
    n = len(pairs)
    if not 3 <= n <= ${ols ? 2000 : 300}:
        raise ValueError("Invalid pair count")
    x = [${x} for a, b in pairs]
    y = [${y} for a, b in pairs]
    if min(x) == max(x):
        raise ValueError("X must vary")
    # Translate before fitting to preserve small differences at large offsets.
    x0, y0 = median(x), median(y)
    dx = [a - x0 for a in x]
    dy = [b - y0 for b in y]
${estimate}
    intercept = math.fsum([y0, offset, -slope * x0])
    fitted = [math.fsum([y0, offset, slope * a]) for a in dx]
    residuals = [math.fsum([b, -offset, -slope * a]) for a, b in zip(dx, dy)]
    rmse = math.hypot(*residuals) / math.sqrt(n)
    return dict(slope=slope, intercept=intercept, rmse=rmse,
                x=x, y=y, fitted=fitted, residuals=residuals)


if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
`
}

export function fitPayload(operation, rows) {
  const limit = operation === 'ols' ? 2000 : operation === 'theil_sen' ? 300 : 0
  if (
    !Array.isArray(rows) ||
    rows.length < 3 ||
    rows.length > limit ||
    !rows.every(
      (p) =>
        Array.isArray(p) &&
        p.length === 2 &&
        [p[0], p[1]].every(
          (v) => Number.isFinite(v) && Math.abs(v) <= 1e100 && (v === 0 || Math.abs(v) >= 1e-100),
        ),
    )
  )
    throw Error('Invalid numeric pairs.')
  return JSON.stringify(rows)
}
