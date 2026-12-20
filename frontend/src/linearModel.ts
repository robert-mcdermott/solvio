import { sum } from './descriptive.ts'
import { twoSidedT } from './expressionStats.ts'
import { critical95 } from './studyAnalysis.ts'

const dot = (a: number[], b: number[]) => sum(a.map((v, i) => v * b[i]))
function center(x: number[]) {
  const offset = x.map((v) => v - x[0])
  const mean = sum(offset) / x.length
  return offset.map((v) => v - mean)
}

// QR by modified Gram-Schmidt with reorthogonalization. Work on centered,
// unit-length columns so the rank check doesn't depend on measurement units.
export function linearModel(y: number[], predictors: number[][]) {
  const n = y.length,
    p = predictors.length + 1,
    df = n - p
  if (df < 2 || !predictors.length || predictors.some((x) => x.length !== n))
    throw Error('Too few complete rows for these terms.')
  const q: number[][] = [],
    norms: number[] = [],
    r: number[][] = []
  for (const x of predictors) {
    const col = center(x)
    const norm = Math.sqrt(dot(col, col))
    if (!norm)
      throw Error('A predictor is constant on complete rows. Remove it or check missing values.')
    norms.push(norm)
    const v = col.map((z) => z / norm)
    const weights = q.map(() => 0)
    for (let pass = 0; pass < 2; pass++) {
      q.forEach((axis, j) => {
        const w = dot(axis, v)
        weights[j] += w
        for (let i = 0; i < n; i++) v[i] -= w * axis[i]
      })
    }
    const length = Math.sqrt(dot(v, v))
    if (!(length > 1e-8))
      throw Error(
        'Predictors are linearly dependent or nearly so. Check for duplicate or derived variables.',
      )
    r.push([...weights, length])
    q.push(v.map((z) => z / length))
  }
  // r stores columns of R. Each row of R^-1 Q' gives the weights for
  // one slope. Their squared norms give VIF on the normalized design.
  const inverse = q.map((x) => x.slice())
  for (let j = q.length - 1; j >= 0; j--) {
    for (let i = 0; i < n; i++) {
      for (let k = j + 1; k < q.length; k++) inverse[j][i] -= r[k][j] * inverse[k][i]
      inverse[j][i] /= r[j][j]
    }
  }
  const outcome = center(y)
  const total = dot(outcome, outcome)
  const projections = q.map((axis) => dot(axis, outcome))
  const residuals = outcome.map((v, i) => v - sum(q.map((axis, j) => axis[i] * projections[j])))
  const rss = dot(residuals, residuals),
    variance = rss / df
  if (!total || !(rss > total * 1e-24))
    throw Error(
      'No measurable residual variation. Check for a constant outcome or a predictor derived from it.',
    )
  const leverage = y.map((_, i) => 1 / n + sum(q.map((axis) => axis[i] ** 2)))
  if (leverage.some((h) => h >= 1 - 1e-10))
    throw Error('A row determines its own fitted value. Check sparse categories and extreme predictors.')
  const deleted = residuals.map((e, i) => e / (1 - leverage[i]))
  const cooks = deleted.map((v, i) => (v ** 2 * leverage[i]) / (p * variance))
  const critical = critical95(df)
  const terms = inverse.map((weights, j) => {
    const vif = dot(weights, weights)
    const beta = dot(weights, outcome) / norms[j]
    const se = Math.sqrt(variance * vif) / norms[j]
    const robust = Math.sqrt(sum(weights.map((w, i) => (w * deleted[i]) ** 2))) / norms[j]
    const interval = (error: number) => ({
      estimate: beta,
      lower: beta - critical * error,
      upper: beta + critical * error,
    })
    const term = { ...interval(se), se, p: twoSidedT(beta / se, df), vif, hc3: interval(robust) }
    if (
      ![se, vif, term.p, ...Object.values(interval(se)), ...Object.values(term.hc3)].every(
        Number.isFinite,
      ) ||
      !se ||
      !robust
    )
      throw Error(
        'Unstable uncertainty estimates. Check the scale and variation of the selected measurements.',
      )
    return term
  })
  return {
    terms,
    df,
    r2: 1 - rss / total,
    adjustedR2: 1 - ((rss / total) * (n - 1)) / df,
    residualSD: Math.sqrt(variance),
    leverage,
    cooks,
    residuals,
  }
}
