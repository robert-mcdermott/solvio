import { sum } from './descriptive.ts'

// Check published slopes on the original scale, separately from the QR and
// Newton solvers. Centering on a reference row cancels the unknown intercept.
export function checkFit(
  y: number[],
  predictors: number[][],
  terms: { estimate: number; lower: number; upper: number }[],
  fit: { residuals: number[] } | { prob: number[] },
) {
  const error =
    'The fitted values failed a numerical check. Review scaling and collinearity before interpreting this model.'
  const binary = 'prob' in fit
  const residuals = binary ? y.map((v, i) => v - fit.prob[i]) : fit.residuals
  const anchor = binary
    ? fit.prob.reduce((j, p, i) => (Math.abs(p - 0.5) < Math.abs(fit.prob[j] - 0.5) ? i : j), 0)
    : 0
  const slopes = terms.map((t) => {
    if (!(t.lower <= t.estimate && t.estimate <= t.upper)) throw Error(error)
    return binary ? Math.log(t.estimate) : t.estimate
  })
  const offset = binary ? Math.log(fit.prob[anchor] / (1 - fit.prob[anchor])) : 0
  const span = binary ? 1 : Math.max(...y) - Math.min(...y)
  for (let i = 0; i < y.length; i++) {
    const delta = sum(predictors.map((x, j) => (x[i] - x[anchor]) * slopes[j]))
    const discrepancy = binary
      ? fit.prob[i] - 1 / (1 + Math.exp(-offset - delta))
      : y[i] - y[anchor] - (residuals[i] - residuals[anchor]) - delta
    if (!(Math.abs(discrepancy) <= 1e-7 * span)) throw Error(error)
  }
  // At the solution each predictor and the intercept have zero residual
  // score. Normalize to make this check independent of the measurement units.
  const tolerance = 1e-7 * span * y.length
  if (!(Math.abs(sum(residuals)) <= tolerance)) throw Error(error)
  for (const x of predictors) {
    const width = Math.max(...x) - Math.min(...x)
    const score = sum(residuals.map((r, i) => r * ((x[i] - x[anchor]) / width)))
    if (!(Math.abs(score) <= tolerance)) throw Error(error)
  }
  // Predict from a checked training row, preserving the training intercept.
  const reference = binary ? offset : y[anchor] - residuals[anchor]
  return (row: number[]) => {
    const eta = reference + sum(slopes.map((b, j) => b * (row[j] - predictors[j][anchor])))
    if (!Number.isFinite(eta)) throw Error(error)
    return binary ? 1 / (1 + Math.exp(-eta)) : eta
  }
}
