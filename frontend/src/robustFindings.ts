import type { Run } from './LabCompute'

type Output = Run['results'][number]['output']
const sign = (v: number) => (Math.abs(v) <= 1e-12 ? 0 : Math.sign(v))

// The runner returns one five-number block per group in the approved coding order.
export function groupChecks(output: Output, refit?: Output) {
  const values = output.checks!
  const changes = []
  let pair = 0
  for (let i = 0; i < output.series.length; i++) {
    for (let j = i + 1; j < output.series.length; j++) {
      const a = i * 5,
        b = j * 5
      const median = values[a] - values[b]
      const bounds =
        values[a + 1] && values[b + 1]
          ? [values[a + 2] - values[b + 3], values[a + 3] - values[b + 2]]
          : undefined
      const trimmed =
        Math.min(output.series[i][0], output.series[j][0]) >= 5
          ? values[a + 4] - values[b + 4]
          : undefined
      const original = output.metrics[pair][0]
      const signs = [original, median]
      if (trimmed !== undefined) signs.push(trimmed)
      if (refit) signs.push(refit.metrics[pair][0])
      const directions = signs.map(sign)
      const reversed = directions.includes(-1) && directions.includes(1)
      const uncertain = !bounds || (bounds[0] <= 0 && bounds[1] >= 0)
      const verdict = reversed
        ? 'Direction reverses'
        : directions.includes(0)
          ? 'No consistent direction'
          : uncertain
            ? 'Same sign, median difference uncertain'
            : 'Direction holds across checks'
      changes.push({ median, bounds, trimmed, verdict, reversed, uncertain })
      pair++
    }
  }
  return changes
}

export function curveChecks(output: Output, refit?: Output) {
  const [n, , rho, pivot, left, okLeft, low, right, okRight, high] = output.checks!
  const split = pivot !== undefined
  const values = [rho, output.metrics[0][3]]
  if (refit) values.push(refit.metrics[0][3])
  if (okLeft) values.push(low)
  if (okRight) values.push(high)
  const directions = values.map(sign)
  const verdict =
    okLeft && okRight && sign(low) * sign(high) < 0
      ? 'Rank trends reverse across the two ranges. A single slope obscures the pattern.'
      : directions.includes(-1) && directions.includes(1)
        ? 'Direction depends on the method, range or omitted observation.'
        : split && !(okLeft && okRight)
          ? 'Too little variation or coverage to check both ranges. The shape remains unresolved.'
          : directions.includes(0)
            ? 'The checks do not establish a consistent direction.'
            : 'The estimated directions agree. This checks the sign only, not the strength or precision of the association.'
  return { n, rho, pivot, split, left, right, low, high, okLeft, okRight, verdict }
}
