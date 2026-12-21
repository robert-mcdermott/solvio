import { sum } from './descriptive.ts'
import { inverse } from './logisticModel.ts'

const mean = (v: number[]) => sum(v) / v.length
const dot = (x: number[], y: number[]) => sum(x.map((v, i) => v * y[i]))
const sigmoid = (x: number) => 1 / (1 + Math.exp(-x))

// Average squared loss / 2 or average binomial log loss, plus lambda * ||b||² / 2.
// Standardization and intercept are learned solely on the training observations.
export const penalties = [0.001, 0.01, 0.1, 1, 10] as const
export function ridge(training: number[][], binary: boolean, lambda: number) {
  const [y, ...x] = training
  const center = x.map(mean)
  const scale = x.map((col, j) => Math.sqrt(mean(col.map((v) => (v - center[j]) ** 2))))
  const standardize = (cols: number[][]) => [
    Array<number>(cols[0].length).fill(1),
    ...cols.map((c, j) => c.map((v) => (v - center[j]) / scale[j])),
  ]
  const design = standardize(x)
  const predict = (cols: number[][], b: number[]) =>
    cols[0].map((_, i) => {
      const eta = sum(cols.map((c, j) => c[i] * b[j]))
      if (!Number.isFinite(eta)) throw Error('Unstable ridge predictions. Check predictor scales.')
      return binary ? sigmoid(eta) : eta
    })
  const average = mean(y)
  const tolerance = 1e-10 * (binary ? 1 : y.reduce((m, v) => Math.max(m, Math.abs(v)), 0))
  const b = [binary ? Math.log(average / (1 - average)) : average, ...x.map(() => 0)]
  // Damped Newton iteration with an independent score-equation stopping test.
  function objective(beta: number[]) {
    return (
      mean(
        y.map((v, i) => {
          const z = sum(design.map((c, j) => c[i] * beta[j]))
          return Math.max(0, v ? -z : z) + Math.log1p(Math.exp(-Math.abs(z)))
        }),
      ) +
      (lambda * dot(beta.slice(1), beta.slice(1))) / 2
    )
  }
  for (let step = 0; step < 50; step++) {
    const p = predict(design, b)
    const residual = y.map((v, i) => v - p[i])
    const grad = design.map((c, j) => dot(c, residual) / y.length - (j ? lambda * b[j] : 0))
    if ((binary || step > 0) && grad.every((v) => Math.abs(v) <= tolerance)) {
      return (cols: number[][]) => predict(standardize(cols), b)
    }
    const hessian = design.map((c, j) => {
      const w = binary ? c.map((v, i) => v * p[i] * (1 - p[i])) : c
      return design.map((d, k) => dot(w, d) / y.length + (j && j === k ? lambda : 0))
    })
    const delta = inverse(hessian).map((row) => dot(row, grad))
    let fraction = 1
    if (binary) {
      const start = objective(b)
      while (
        fraction > 1 / 1024 &&
        objective(b.map((v, j) => v + fraction * delta[j])) > start + 1e-13
      )
        fraction /= 2
    }
    b.forEach((_, j) => {
      b[j] += fraction * delta[j]
    })
  }
  throw Error('Ridge fit failed its numerical check. Review measurement scales.')
}

export function selectRidge(train: number[][], cal: number[][], binary: boolean) {
  const fits = penalties.map((lambda) => ridge(train, binary, lambda))
  const scores = fits.map((predict) => {
    const pred = predict(cal.slice(1))
    const mse = mean(cal[0].map((y, i) => (y - pred[i]) ** 2))
    return binary ? mse : Math.sqrt(mse)
  })
  const selected = scores.reduce((a, b, i) => (b < scores[a] * (1 - 1e-10) ? i : a), 0)
  return { scores, lambda: penalties[selected], predict: fits[selected] }
}

export const imputations = 20
// Missing predictors are drawn jointly from one complete training row per
// recipient. Bayesian bootstrap weights are shared within each completed dataset.
// No outcomes or test-derived summaries enter matching or donor selection.
export function imputePredictions(
  train: number[][],
  cuts: number[],
  rows: (number | null)[][],
  predict: (x: number[][]) => number[],
) {
  const pools = new Map<string, number[]>()
  const keys = rows.map((row) => {
    const key = row.map((v, j) => (v === null ? '*' : v > cuts[j] ? '1' : '0')).join('')
    if (!pools.has(key)) {
      const indices = train[0].flatMap((_, i) =>
        row.every((v, j) => v === null || v > cuts[j] === train[j][i] > cuts[j]) ? [i] : [],
      )
      pools.set(key, indices)
    }
    return key
  })
  // Do not silently drop hard-to-impute rows or borrow from a different stratum.
  if ([...pools.values()].some((pool) => pool.length < 5)) return
  let seed = 1701
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  const pooled = rows.map(() => 0)
  for (let draw = 0; draw < imputations; draw++) {
    const weights = train[0].map(() => -Math.log(random()))
    const cumulative = new Map<string, number[]>()
    for (const [key, indices] of pools) {
      let total = 0
      cumulative.set(
        key,
        indices.map((i) => (total += weights[i])),
      )
    }
    const completed = train.map(() => [] as number[])
    rows.forEach((row, i) => {
      const key = keys[i],
        cdf = cumulative.get(key)!
      const u = random() * cdf[cdf.length - 1]
      let lo = 0,
        hi = cdf.length - 1
      while (lo < hi) {
        const mid = (lo + hi) >> 1
        if (cdf[mid] < u) lo = mid + 1
        else hi = mid
      }
      const donor = pools.get(key)![lo]
      row.forEach((v, j) => completed[j].push(v ?? train[j][donor]))
    })
    predict(completed).forEach((v, i) => {
      pooled[i] += v / imputations
    })
  }
  return pooled
}
