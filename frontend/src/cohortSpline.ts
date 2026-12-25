import { statistics, sum } from './descriptive.ts'
import { checkFit } from './checkFit.ts'
import { linearModel } from './linearModel.ts'
import { inverse, logisticModel } from './logisticModel.ts'
import { critical95 } from './studyAnalysis.ts'
import { basis } from './trajectoryFit.ts'

export type SplineCurve = {
  x: string
  y: string
  // Exposure, additive prediction, spline prediction, pointwise lower and upper.
  points: number[][]
}
type Columns = number[][]
const fmt = (v: number) => String(+v.toPrecision(4))
const mean = (v: number[]) => sum(v) / v.length
const dot = (v: number[], w: number[]) => sum(v.map((x, j) => x * w[j]))
const row = (xs: Columns, i: number) => xs.map((c) => c[i])

// The basis, scaling, adjustment distribution and both fits come from A alone.
// Rebuild all of them from scratch in each training fold.
export function trainSpline([y, x, ...z]: Columns, binary: boolean) {
  const n = y.length
  const p = z.length + 4
  if (
    n < Math.max(24, 5 * p) ||
    new Set(x).size < 8 ||
    (binary && Math.min(sum(y), n - sum(y)) < 5 * (p - 1))
  )
    throw Error('support')
  const sorted = [...x].sort((u, v) => u - v)
  const quantile = (q: number) => {
    const k = q * (n - 1)
    return sorted[Math.floor(k)] * (1 - (k % 1)) + sorted[Math.ceil(k)] * (k % 1)
  }
  const lo = quantile(0.05),
    hi = quantile(0.95)
  if (!(hi > lo)) throw Error('range')
  const expand = (v: number) => basis(4, 2 * ((v - lo) / (hi - lo)) - 1).slice(1)
  const expanded = x.map(expand)
  const design = [...[0, 1, 2].map((j) => expanded.map((v) => v[j])), ...z]
  const fit = (cols: Columns) => (binary ? logisticModel(y, cols, true) : linearModel(y, cols))
  const base = fit([x, ...z]),
    flexible = fit(design)
  const line = checkFit(y, [x, ...z], base.terms, base)
  const spline = checkFit(y, design, flexible.terms, flexible)
  return { lo, hi, design, expand, flexible, line, spline }
}

// Standardize both predictions to the empirical distribution of the training
// covariates. Use the full covariance including intercept and cross terms.
function predictions(m: ReturnType<typeof trainSpline>, [y, , ...z]: Columns) {
  const { lo, hi, design, expand, flexible, line, spline } = m
  const n = y.length
  const centers = design.map(mean)
  const scales = design.map((c, j) => Math.sqrt(mean(c.map((v) => (v - centers[j]) ** 2))))
  const standard = (r: number[]) => [1, ...r.map((v, j) => (v - centers[j]) / scales[j])]
  const X = y.map((_, i) => standard(row(design, i)))
  const weights = 'prob' in flexible ? flexible.prob.map((p) => p * (1 - p)) : y.map(() => 1)
  const bread = inverse(
    X[0].map((_, j) => X[0].map((_, k) => sum(X.map((r, i) => r[j] * r[k] * weights[i])))),
  )
  const deleted =
    'residuals' in flexible
      ? flexible.residuals.map((e, i) => e / (1 - flexible.leverage[i]))
      : null
  const critical = 'df' in flexible ? critical95(flexible.df) : 1.959963984540054
  const mix = y.map((_, i) => row(z, i))
  return Array.from({ length: 41 }, (_, j) => {
    const v = lo + ((hi - lo) * j) / 40
    const expanded = expand(v)
    const linear = mean(mix.map((r) => line([v, ...r])))
    const values = mix.map((r) => spline([...expanded, ...r]))
    const value = mean(values)
    const gradient = X[0].map(() => 0)
    mix.forEach((r, i) => {
      const w = deleted ? 1 : values[i] * (1 - values[i])
      standard([...expanded, ...r]).forEach((u, k) => {
        gradient[k] += (w * u) / n
      })
    })
    const mapped = bread.map((r) => dot(r, gradient))
    const variance = deleted
      ? sum(X.map((r, i) => (dot(r, mapped) * deleted[i]) ** 2))
      : dot(gradient, mapped)
    const width = critical * Math.sqrt(variance)
    const point = [
      v,
      linear,
      value,
      deleted ? value - width : Math.max(0, value - width),
      deleted ? value + width : Math.min(1, value + width),
    ]
    if (!(width > 0) || !point.every((x) => Number.isFinite(x) && Math.abs(x) <= 1e100))
      throw Error('uncertainty')
    return point
  })
}

function losses(m: ReturnType<typeof trainSpline>, [y, x, ...z]: Columns) {
  return y.map((v, i) => {
    const r = row(z, i)
    const a = (m.line([x[i], ...r]) - v) ** 2
    const b = (m.spline([...m.expand(x[i]), ...r]) - v) ** 2
    if (![a, b].every((t) => t <= 1e100)) throw Error('scale')
    return [a, b, b - a]
  })
}

function internal(rows: Columns) {
  let state = 7523
  const order = rows[0].map((_, i) => i)
  for (let j = order.length - 1; j > 0; j--) {
    state = (state * 16807) % 2147483647
    const k = Math.floor(((j + 1) * state) / 2147483647)
    ;[order[j], order[k]] = [order[k], order[j]]
  }
  return rows[0].map((_, i) => order[i] % 5)
}

function discover(a: Columns, binary: boolean) {
  const model = trainSpline(a, binary)
  const points = predictions(model, a)
  if (points.some(([v], i) => i && v <= points[i - 1][0])) throw Error('resolution')
  const folds = internal(a)
  let cv: number | null = null
  try {
    const paired = []
    for (let j = 0; j < 5; j++) {
      const subset = (test: boolean) => a.map((c) => c.filter((_, i) => (folds[i] === j) === test))
      paired.push(...losses(trainSpline(subset(false), binary), subset(true)).map((r) => r[2]))
    }
    cv = mean(paired)
  } catch {
    /* A sparse fold invalidates the entire internal estimate. */
  }
  const ranges = a.slice(1).map((c) => [Math.min(...c), Math.max(...c)])
  return { model, points, cv, ranges }
}

export function investigateSpline(a: Columns, b: Columns, binary: boolean, names: string[]) {
  const notes = ['Prediction in cohort B']
  let discovery
  try {
    discovery = discover(a, binary)
  } catch {
    notes.push(
      'Spline withheld. Check complete rows, exposure variation, event counts and model stability in A.',
    )
    return { curve: 'unavailable' as const, notes }
  }
  const { model, points, cv, ranges } = discovery
  const curve: SplineCurve = { x: names[1], y: names[0], points }
  const metric = binary ? 'Brier score' : 'mean squared error'
  const n = b[0].length
  const outside = b[0].map((_, i) =>
    ranges.some(([lo, hi], j) => b[j + 1][i] < lo || b[j + 1][i] > hi),
  )
  const count = outside.filter(Boolean).length
  const score = (data: number[][]) => {
    const { mean: change, sampleSD } = statistics(data.map((r) => r[2]))
    const width = (critical95(data.length - 1) * sampleSD!) / Math.sqrt(data.length)
    return { change, low: change - width, high: change + width }
  }
  const summary = (s: ReturnType<typeof score>) =>
    fmt(s.change) + ' [' + fmt(s.low) + ', ' + fmt(s.high) + ']'
  const methods = [
    'Change in ' +
      metric +
      ' · spline minus additive. Lower is better. Five-fold change in A · ' +
      (cv === null ? 'withheld because a fold lacked support' : fmt(cv)) +
      '.',
    'A only · natural cubic spline, two equally spaced interior knots between the 5th and 95th percentiles (' +
      fmt(model.lo) +
      ' to ' +
      fmt(model.hi) +
      '), linear tails. Each training fold resets the knots. Curves average over A’s complete adjustment profiles with pointwise 95% ' +
      (binary ? 'delta-method intervals clipped to [0, 1].' : 'HC3 t intervals.'),
    'Both prediction models were fixed in A before scoring complete B rows. Separate B association fits do not enter predictions. Paired 95% t intervals condition on the training fits. Check independence, measurement compatibility and whether B was previously used. Predictive gains cannot establish causation.',
  ]
  let scores
  try {
    scores = losses(model, b)
  } catch {
    return {
      curve,
      notes: [...notes, 'External scoring withheld because predictions were unstable.', ...methods],
    }
  }
  const stable = (rows: number[][]) =>
    rows.length >= 30 &&
    (!binary || [0, 1].every((v) => rows.filter((r) => r[3] === v).length >= 10))
  const paired = scores.map((r, i) => [...r, b[0][i]])
  const supported = paired.filter((_, i) => !outside[i])
  const all = stable(paired) ? score(paired) : null
  const inside = count && stable(supported) ? score(supported) : null
  let conclusion = 'B has too few complete rows or events for a reliable comparison.'
  if (all) {
    if (!stable(supported))
      conclusion = 'Too little shared predictor support to conclude that the spline generalizes.'
    else if (all.low > 0)
      conclusion =
        cv !== null && cv < 0
          ? 'The gain in A reversed in B. The spline increased prediction error.'
          : 'The spline increased prediction error in B.'
    else if (all.high >= 0)
      conclusion =
        (cv !== null && cv < 0 ? 'The spline reduced error in cross-validation in A. ' : '') +
        'In B, the 95% interval includes zero. Neither model has a clear advantage.'
    else if (inside && inside.high >= 0)
      conclusion =
        'The gain is uncertain after excluding extrapolated predictions. Replication remains unresolved.'
    else
      conclusion =
        cv !== null && cv < 0
          ? 'The spline reduced prediction error in both A cross-validation and B.'
          : 'The spline reduced error in B. An internal gain in A was not established.'
  }
  notes.push(
    conclusion,
    'B · ' +
      n +
      ' complete rows. Additive ' +
      metric +
      ' ' +
      fmt(mean(scores.map((r) => r[0]))) +
      ', spline ' +
      fmt(mean(scores.map((r) => r[1]))) +
      '.' +
      (all ? ' Change (spline − additive, 95% CI) ' + summary(all) + '.' : ''),
    count +
      ' B rows outside at least one A predictor range.' +
      (count
        ? ' Within all ranges (n=' +
          supported.length +
          ') · ' +
          (inside ? summary(inside) : 'interval withheld') +
          '.'
        : ''),
    ...methods,
  )
  return { curve, notes, cv, all, inside, count }
}
