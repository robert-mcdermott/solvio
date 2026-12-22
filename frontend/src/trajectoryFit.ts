import { inverse } from './logisticModel.ts'

export type ModelId =
  'linear' | 'quadratic' | 'linearSlope' | 'quadraticSlope' | 'spline' | 'splineSlope'
export const models: ModelId[] = ['linear', 'quadratic', 'linearSlope', 'quadraticSlope']
export const modelName = (id: ModelId) =>
  (id.startsWith('spline')
    ? 'Natural cubic spline'
    : id.startsWith('quadratic')
      ? 'Quadratic'
      : 'Linear') + (id.endsWith('Slope') ? ' · random intercept and slope' : ' · random intercept')
type Matrix = number[][]
type Random = { a: number; b: number; c: number }
export type Track = { arm: number; raw: number[][]; gram: Matrix }
export type Candidate = {
  id: ModelId
  noise: number
  random: Random
  moment: Random
  logdet: number
  aic: number
  blocks: { gram: Matrix; beta: number[]; cov: Matrix }[]
}
type Rejection = { id: ModelId; reason: 'support' | 'boundary' | 'unstable' }
export const reasons = {
  support: 'Too few repeated visits',
  boundary: 'Variance on a boundary',
  unstable: 'No stable verified fit',
}
const zero = (n: number) => Array.from({ length: n }, () => Array<number>(n).fill(0))
const dot = (a: number[], b: number[]) => a.reduce((s, v, i) => s + v * b[i], 0)
export function track(arm: number, raw: number[][]): Track {
  const size = raw[0].length
  const gram = zero(size)
  for (const row of raw)
    for (let j = 0; j < size; j++) for (let k = 0; k < size; k++) gram[j][k] += row[j] * row[k]
  return { arm, raw, gram }
}

// For V = I + Z D Z', compute (I + D Z'Z)^-1 D and log|V|
// from the first two columns (intercept and centered time).
export function update(m: Matrix, { a, b, c }: Random) {
  const n = m[0][0],
    s = m[0][1],
    q = m[1][1]
  const d = a * c - b * b,
    det = 1 + a * n + 2 * b * s + c * q + d * (n * q - s * s)
  return { aa: (a + d * q) / det, ab: (b - d * s) / det, bb: (c + d * n) / det, log: Math.log(det) }
}
function accumulate(block: Matrix, m: Matrix, D: Random) {
  const { aa, ab, bb, log } = update(m, D)
  for (let i = 0; i < block.length; i++) {
    const l = aa * m[0][i] + ab * m[1][i],
      r = ab * m[0][i] + bb * m[1][i]
    for (let j = 0; j < block.length; j++) block[i][j] += m[i][j] - l * m[0][j] - r * m[1][j]
  }
  return log
}

// Independent sequential whitening at the proposed solution. No matrix
// inversion lemma or participant cross-products in this calculation.
export function innovations(block: Matrix, raw: number[][], { a, b, c }: Random) {
  let determinant = 0
  const level = Array<number>(block.length).fill(0),
    slope = level.slice()
  for (const row of raw) {
    const x = row[1],
      l = a + b * x,
      r = b + c * x,
      v = 1 + l + x * r
    determinant += Math.log(v)
    const e = row.map((y, i) => y - level[i] - x * slope[i])
    for (let i = 0; i < block.length; i++) {
      level[i] += (l * e[i]) / v
      slope[i] += (r * e[i]) / v
      for (let j = 0; j < block.length; j++) block[i][j] += (e[i] * e[j]) / v
    }
    a -= (l * l) / v
    b -= (l * r) / v
    c -= (r * r) / v
  }
  return determinant
}

function profile(
  data: Track[],
  groups: number,
  n: number,
  id: ModelId,
  theta: number[],
  check = false,
): Candidate {
  const a = Math.exp(2 * theta[0]),
    c = theta.length === 3 ? Math.exp(2 * theta[1]) : 0
  const random = { a, b: c ? Math.sqrt(a * c) * Math.tanh(theta[2]) : 0, c }
  const d = id.startsWith('spline') ? 4 : id.startsWith('quadratic') ? 3 : 2
  const y = Math.max(d, 3)
  const grams = Array.from({ length: groups }, () => zero(y + 1))
  let logdet = 0,
    rss = 0
  for (const t of data)
    logdet += check
      ? innovations(grams[t.arm], t.raw, random)
      : accumulate(grams[t.arm], t.gram, random)
  const blocks = grams.map((g) => {
    const cov = inverse(g.slice(0, d).map((row) => row.slice(0, d)))
    const beta = cov.map((row) => dot(row, g[y]))
    rss += g[y][y] - dot(beta, g[y])
    const keys = [...beta.keys(), y]
    return { gram: keys.map((i) => keys.map((j) => g[i][j])), beta, cov }
  })
  const noise = rss / n
  const aic = n * (1 + Math.log(2 * Math.PI * noise)) + logdet + 2 * (d * groups + theta.length + 1)
  if (!Number.isFinite(aic) || noise <= 0) throw Error('Degenerate likelihood')
  for (const block of blocks)
    for (const row of block.cov) for (let i = 0; i < d; i++) row[i] *= noise
  const fit = { id, aic, noise, random, blocks, logdet, moment: { a: 0, b: 0, c: 0 } }
  if (check)
    for (const t of data) {
      const { base, slope } = subjectFit(t, fit)
      fit.moment.a += base * base
      fit.moment.b += base * slope
      fit.moment.c += slope * slope
    }
  return fit
}

// Nelder–Mead in log random SD ratios and Fisher's correlation coordinate.
// The residual variance is profiled analytically. Bounds are numerical
// stops only. Fits at the stops are ineligible for selection.
function minimize(fn: (t: number[]) => number, start: number[]) {
  const point = (v: number[]) => ({
    v,
    f: v.some((x, i) => Math.abs(x) > (i === 2 ? 6 : 8)) ? Infinity : fn(v),
  })
  const k = start.length
  const simplex = [
    point(start),
    ...start.map((_, i) => point(start.map((x, j) => (i === j ? x + 0.55 : x)))),
  ]
  for (let iter = 0; iter < 360; iter++) {
    simplex.sort((a, b) => a.f - b.f)
    const best = simplex[0],
      worst = simplex[k]
    if (
      Number.isFinite(best.f) &&
      simplex.every((p) => p.v.every((x, j) => Math.abs(x - best.v[j]) < 1e-7))
    )
      return best
    const mid = start.map((_, i) => simplex.slice(0, k).reduce((s, p) => s + p.v[i], 0) / k)
    const trial = (factor: number) => point(mid.map((x, i) => x + factor * (x - worst.v[i])))
    const reflected = trial(1)
    if (reflected.f < best.f) {
      const expanded = trial(2)
      simplex[k] = expanded.f < reflected.f ? expanded : reflected
    } else if (reflected.f < simplex[k - 1].f) simplex[k] = reflected
    else {
      const contracted = trial(reflected.f < worst.f ? 0.5 : -0.5)
      if (contracted.f < Math.min(worst.f, reflected.f)) simplex[k] = contracted
      else
        for (let i = 1; i <= k; i++)
          simplex[i] = point(simplex[i].v.map((x, j) => (x + best.v[j]) / 2))
    }
  }
}
// Natural cubic regression spline with two fixed interior knots. The truncated
// power differences cancel the quadratic and cubic terms beyond the boundary.
export function basis(d: number, x: number, rate = false): number[] {
  const start = rate ? [0, 1] : [1, x]
  if (d === 2) return start
  if (d === 3) return [...start, rate ? 2 * x : x * x]
  if (x > 1) {
    if (rate) return basis(4, 1, true)
    const slope = basis(4, 1, true)
    return basis(4, 1).map((v, i) => v + (x - 1) * slope[i])
  }
  const hinge = (k: number) => ((rate ? 3 : 1) * Math.max(0, x - k) ** (rate ? 2 : 3)) / (1 - k)
  return [...start, hinge(-1) - hinge(1 / 3), hinge(-1 / 3) - hinge(1 / 3)]
}
function splineTrack(t: Track) {
  return track(
    t.arm,
    t.raw.map((row) => [...basis(4, row[1]), row[3]]),
  )
}
export const expanded: ModelId[] = [...models, 'spline', 'splineSlope']
export function fitCandidates(
  original: Track[],
  groups: number,
  quadratic: boolean,
  slopes: boolean,
  splines?: boolean,
) {
  const n = original.reduce((v, t) => v + t.raw.length, 0)
  const fits: Candidate[] = [],
    skipped: Rejection[] = []
  const curved = splines ? original.map(splineTrack) : []
  for (const id of splines === undefined ? models : expanded) {
    const spline = id.startsWith('spline')
    const data = spline ? curved : original
    const slope = id.endsWith('Slope')
    if ((spline && !splines) || (!quadratic && id.startsWith('quadratic')) || (!slopes && slope)) {
      skipped.push({ id, reason: 'support' })
      continue
    }
    const objective = (v: number[]) => {
      try {
        return profile(data, groups, n, id, v).aic
      } catch {
        return Infinity
      }
    }
    const starts = slope
      ? [
          [0, -0.5, 0],
          [1, 1, 0.35],
        ]
      : [[0]]
    const result = starts
      .map((v) => minimize(objective, v))
      .filter((v) => !!v)
      .sort((a, b) => a.f - b.f)[0]
    if (!result) {
      skipped.push({ id, reason: 'unstable' })
      continue
    }
    const theta = result.v
    if (theta.some((v, i) => Math.abs(v) > (i === 2 ? 3.8 : 7.95))) {
      skipped.push({ id, reason: 'boundary' })
      continue
    }
    try {
      const fit = profile(data, groups, n, id, theta, true)
      if (
        Math.abs(result.f - fit.aic) > 1e-6 ||
        theta.some((_, j) =>
          [-0.005, 0.005].some(
            (dx) => objective(theta.map((x, i) => (i === j ? x + dx : x))) < result.f - 1e-7,
          ),
        )
      )
        throw Error('Fit verification failed')
      fits.push(fit)
    } catch {
      skipped.push({ id, reason: 'unstable' })
    }
  }
  if (!fits.length)
    throw Error(
      'No stable mixed model. Check for sparse observations, nearly constant outcomes or negligible between-participant variation.',
    )
  const best = Math.min(...fits.map((f) => f.aic))
  const selected = fits
    .filter((f) => f.aic <= best + 2)
    .sort((a, b) => parameters(a) - parameters(b) || a.aic - b.aic)[0]
  return { fits, skipped, selected: selected.id }
}
export function parameters(fit: Candidate) {
  return fit.blocks.length * fit.blocks[0].beta.length + (fit.random.c ? 4 : 2)
}

export function subjectFit(t: Track, fit: Candidate) {
  const beta = fit.blocks[t.arm].beta
  const m = beta.length === 4 && t.gram.length === 4 ? splineTrack(t).gram : t.gram
  const y = m.length - 1
  const l = m[0][y] - dot(beta, m[0]),
    r = m[1][y] - dot(beta, m[1])
  const { aa, ab, bb } = update(m, fit.random)
  return { base: aa * l + ab * r, slope: ab * l + bb * r }
}
export function meanAt(fit: Candidate, arm: number, x: number) {
  const { beta, cov } = fit.blocks[arm]
  const row = basis(beta.length, x)
  const half =
    1.959963984540054 *
    Math.sqrt(
      dot(
        row,
        cov.map((v) => dot(v, row)),
      ),
    )
  return { mean: dot(beta, row), half }
}
export function changeOver(fit: Candidate, arm: number, lo: number, hi: number) {
  const { beta, cov } = fit.blocks[arm]
  const start = basis(beta.length, lo)
  const row = basis(beta.length, hi).map((v, i) => v - start[i])
  return {
    value: dot(beta, row),
    variance: dot(
      row,
      cov.map((v) => dot(v, row)),
    ),
  }
}
