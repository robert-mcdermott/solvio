// Independent two-group log2 expression models, with a common residual df
// across genes. The same complete sample columns must be used for every row.
export function average(values: number[]) {
  return values.reduce((a, b) => a + b, 0) / values.length
}
export function variance(values: number[]) {
  const m = average(values)
  return values.reduce((sum, x) => sum + (x - m) ** 2, 0) / (values.length - 1)
}

// Recurrence to a large positive argument, then Bernoulli expansions.
function psi(x: number) {
  let d = 0,
    t = 0
  while (x < 16) {
    d -= 1 / x
    t += 1 / (x * x)
    x++
  }
  const inv = 1 / x,
    z = inv * inv
  return {
    digamma:
      d +
      Math.log(x) -
      inv / 2 -
      z * (1 / 12 - z * (1 / 120 - z * (1 / 252 - z * (1 / 240 - z / 132)))),
    trigamma:
      t +
      inv +
      z / 2 +
      inv * z * (1 / 6 - z * (1 / 30 - z * (1 / 42 - z * (1 / 30 - (z * 5) / 66)))),
  }
}

export function variancePrior(values: number[], df: number) {
  if (values.length < 10)
    throw Error(
      'Variance moderation needs at least 10 testable genes in this preview. Choose Welch for a small panel.',
    )
  const logs = values.map(Math.log)
  const { digamma, trigamma } = psi(df / 2)
  const target = variance(logs) - trigamma
  // No excess dispersion after accounting for the sampling variance.
  if (target <= 0) return { df: null, scale: average(values) }
  let lo = 0,
    hi = 1 + 1 / target
  for (let i = 0; i < 85; i++) {
    const mid = (lo + hi) / 2
    if (psi(mid).trigamma > target) lo = mid
    else hi = mid
  }
  const prior = (hi + lo) / 2
  const scale = Math.exp(
    average(logs) - digamma + Math.log(df / 2) + psi(prior).digamma - Math.log(prior),
  )
  if (!Number.isFinite(scale) || scale <= 0)
    throw Error('Could not estimate a stable prior. Check the input scale and variances.')
  return { df: 2 * prior, scale }
}

// log(Gamma(a + 1/2) / Gamma(a)). The expansion avoids cancellation
// for a large pooled df, where the two separate log-gammas nearly agree.
function logRatio(a: number) {
  let shift = 0
  while (a < 16) {
    shift -= Math.log1p(0.5 / a)
    a++
  }
  const z = 1 / (a * a)
  return (
    shift +
    Math.log(a) / 2 +
    (-1 / 8 + z * (1 / 192 + z * (-1 / 640 + z * (17 / 14336 - (z * 31) / 18432)))) / a
  )
}

// Continued fraction of the incomplete beta, evaluated on the convergent side.
function fraction(a: number, b: number, x: number) {
  const guard = (v: number) => (Math.abs(v) < 1e-200 ? 1e-200 : v)
  let c = 1,
    d = 1 / guard(1 - ((a + b) * x) / (a + 1)),
    value = d
  for (let i = 1; i <= 300; i++) {
    const n = a + 2 * i
    const even = (i * (b - i) * x) / ((n - 1) * n)
    const odd = (-(a + i) * (a + b + i) * x) / (n * (n + 1))
    for (const term of [even, odd]) {
      d = 1 / guard(1 + term * d)
      c = guard(1 + term / c)
      value *= d * c
    }
    if (Math.abs(d * c - 1) < 1e-14) return value
  }
  throw Error('Student t probability did not converge. Check the expression values.')
}
export function twoSidedT(t: number, df: number) {
  if (!Number.isFinite(t) || !Number.isFinite(df) || df <= 0)
    throw Error('Invalid test statistic or degrees of freedom.')
  if (t === 0) return 1
  const a = df / 2,
    r = (t * t) / df
  if (r === 0) return 1
  if (!Number.isFinite(r)) return 0
  const x = 1 / (1 + r),
    y = r / (1 + r)
  const factor = Math.exp(logRatio(a) - Math.log(Math.PI) / 2 - a * Math.log1p(r) + Math.log(y) / 2)
  const p =
    x < (a + 1) / (a + 2.5)
      ? (factor * fraction(a, 0.5, x)) / a
      : 1 - 2 * factor * fraction(0.5, a, y)
  if (!Number.isFinite(p)) throw Error('Invalid Student t probability.')
  return Math.min(1, Math.max(0, p))
}
export type Correction = 'BH' | 'Bonferroni'
export function adjustP(p: number[], method: Correction) {
  if (p.some((v) => !Number.isFinite(v) || v < 0 || v > 1))
    throw Error('Expected raw p-values between 0 and 1.')
  if (method === 'Bonferroni') return p.map((v) => Math.min(1, p.length * v))
  if (method !== 'BH') throw Error('Unknown adjustment method.')
  const indices = p.map((_, i) => i).sort((a, b) => p[a] - p[b])
  const adjusted = Array<number>(p.length)
  let ceiling = 1
  for (let i = p.length - 1; i >= 0; i--) {
    const j = indices[i]
    ceiling = Math.min(ceiling, (p[j] * p.length) / (i + 1))
    adjusted[j] = ceiling
  }
  return adjusted
}
