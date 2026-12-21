import { sum } from './descriptive.ts'

// The model has at most eleven columns including the intercept and five planned extensions. Solve on a
// standardized design and reject weak pivots instead of adding a penalty.
export function inverse(matrix: number[][]) {
  const n = matrix.length
  const l = matrix.map((row) => row.slice())
  for (let j = 0; j < n; j++) {
    for (let i = j; i < n; i++) {
      let v = matrix[i][j]
      for (let k = 0; k < j; k++) v -= l[i][k] * l[j][k]
      if (i === j && !(v > matrix[0][0] * 1e-11))
        throw Error(
          'The fit cannot distinguish these predictors. Check for collinearity, sparse categories or separation.',
        )
      l[i][j] = i === j ? Math.sqrt(v) : v / l[j][j]
    }
  }
  return matrix.map((_, j) => {
    const x = Array<number>(n).fill(0)
    x[j] = 1
    for (let i = 0; i < n; i++) {
      for (let k = 0; k < i; k++) x[i] -= l[i][k] * x[k]
      x[i] /= l[i][i]
    }
    for (let i = n - 1; i >= 0; i--) {
      for (let k = i + 1; k < n; k++) x[i] -= l[k][i] * x[k]
      x[i] /= l[i][i]
    }
    return x
  })
}

const dot = (a: number[], b: number[]) => sum(a.map((v, i) => v * b[i]))
const separation =
  'No stable logistic estimate. The outcomes may be separated by the predictors. Check sparse categories and coding before fitting a simpler model.'

export function logisticModel(y: number[], predictors: number[][], extended = false) {
  const n = y.length,
    k = predictors.length + 1
  if (
    k < 2 ||
    k > (extended ? 11 : 6) ||
    n <= k ||
    !y.every((v) => v === 0 || v === 1) ||
    predictors.some((x) => x.length !== n)
  )
    throw Error('Use a binary outcome and aligned independent observations.')
  const events = sum(y)
  if (Math.min(events, n - events) < 2)
    throw Error(
      'Too few events or non-events among complete rows. Both groups need at least two observations.',
    )
  const scales: number[] = []
  const design = [
    Array<number>(n).fill(1),
    ...predictors.map((x) => {
      const diff = x.map((v) => v - x[0])
      const mean = sum(diff) / n
      const scale = Math.sqrt(sum(diff.map((v) => (v - mean) ** 2)) / n)
      if (!scale || !Number.isFinite(scale))
        throw Error('A predictor is constant or invalid on complete rows.')
      scales.push(scale)
      return diff.map((v) => (v - mean) / scale)
    }),
  ]
  const rows = y.map((_, i) => design.map((x) => x[i]))
  const cross = (w: number[]) =>
    design.map((a) => design.map((b) => sum(a.map((v, i) => v * b[i] * w[i]))))
  const vif = inverse(cross(design[0]))
  function evaluate(b: number[]) {
    const eta = rows.map((x) => dot(x, b))
    const loss = sum(eta.map((v, i) => Math.max(0, y[i] ? -v : v) + Math.log1p(Math.exp(-Math.abs(v)))))
    const prob = eta.map((v) => 1 / (1 + Math.exp(-v)))
    return { loss, prob }
  }
  let beta = design.map((_, i) => (i === 0 ? Math.log(events / (n - events)) : 0))
  let fit = evaluate(beta)
  for (let step = 0; step < 50; step++) {
    const { prob, loss } = fit
    const w = prob.map((p) => p * (1 - p))
    const cov = inverse(cross(w))
    const residual = y.map((v, i) => v - prob[i])
    const score = design.map((x) => dot(x, residual))
    const delta = cov.map((row) => dot(row, score))
    if (delta.every((v) => Math.abs(v) < 1e-9)) {
      const leverage = rows.map(
        (row, i) =>
          w[i] *
          dot(
            row,
            cov.map((c) => dot(c, row)),
          ),
      )
      if (w.some((v) => v < 1e-14) || leverage.some((h) => h >= 1 - 1e-9)) throw Error(separation)
      // One-step binomial GLM influence, followed by an actual deletion refit.
      const cooks = leverage.map((h, i) => (h * residual[i] ** 2) / (k * w[i] * (1 - h) ** 2))
      const terms = scales.map((scale, i) => {
        const slope = beta[i + 1] / scale
        const se = Math.sqrt(cov[i + 1][i + 1]) / scale
        const width = 1.959963984540054 * se
        const lower = Math.exp(slope - width),
          upper = Math.exp(slope + width)
        if (!(lower >= 1e-100 && upper <= 1e100 && upper > lower))
          throw Error(
            'An odds ratio is outside the reportable range. Check separation and rescale continuous predictors.',
          )
        return { estimate: Math.exp(slope), lower, upper, se, vif: n * vif[i + 1][i + 1] }
      })
      return {
        terms,
        events,
        prob,
        leverage,
        cooks,
        deviance: 2 * loss,
        brier: dot(residual, residual) / n,
      }
    }
    let accepted = false
    for (let fraction = 1; fraction >= 1 / 1024; fraction /= 2) {
      const next = beta.map((v, i) => v + fraction * delta[i])
      const trial = evaluate(next)
      if (trial.loss <= loss + 1e-12 * (1 + loss)) {
        beta = next
        fit = trial
        accepted = true
        break
      }
    }
    if (!accepted) break
  }
  throw Error(separation)
}
