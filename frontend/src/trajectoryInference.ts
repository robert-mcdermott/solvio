import { inverse } from './logisticModel.ts'
import { normalStream, poolTerm } from './pooledRegression.ts'
import { basis, innovations, update, type Candidate } from './trajectoryFit.ts'
import type { Check } from './trajectoryChecks.ts'
import type { Person } from './mixed.ts'

type Group = { name: string; first: number; last: number; observations: number }
const dot = (row: number[], x: number[]) => row.reduce((s, v, i) => s + v * x[i], 0)
const matrix = (n: number) => Array.from({ length: n }, () => Array<number>(n).fill(0))
const multiply = (a: number[][], x: number[]) => a.map((row) => dot(row, x))
const fmt = (x: number) => String(+x.toPrecision(5))

// Draw a zero-mean Gaussian with covariance sigma² A. Rows are in model
// column order so an independent R implementation can use the same stream.
function perturb(a: number[][], normal: () => number, sigma: number) {
  const l = matrix(a.length)
  const z = a.map(normal)
  return l.map((row, i) => {
    for (let j = 0; j <= i; j++) {
      let v = a[i][j]
      for (let k = 0; k < j; k++) v -= row[k] * l[j][k]
      row[j] = i === j ? Math.sqrt(v) : v / l[j][j]
    }
    return sigma * dot(row, z)
  })
}

export function imputeTrajectories(
  people: Map<string, Person>,
  groups: Group[],
  center: number,
  scale: (t: number) => number,
  fit: Candidate,
  check: Check,
) {
  const { blocks, shared } = check.missing
  const missing = blocks.reduce((s, b) => s + b.gaps + b.terminal, 0)
  if (!missing) return
  const d = fit.blocks[0].beta.length,
    p = d * groups.length
  const n = groups.reduce((s, g) => s + g.observations, 0)
  const schedule = shared
    ? [...new Set([...people.values()].flatMap((r) => [...r.values.keys()]))]
    : null
  const start = basis(d, scale(Math.max(...groups.map((g) => g.first))))
  const contrast = basis(d, scale(Math.min(...groups.map((g) => g.last)))).map(
    (v, i) => v - start[i],
  )
  const sd = Math.sqrt(fit.noise)
  const arms = groups.map((g, a) => {
    const sign = a === groups.length - 1 ? 1 : -1
    const observed = fit.blocks[a]
    const covariance = observed.cov.map((r) => r.map((x) => x / fit.noise))
    const complete = inverse(blocks[a].gram.slice(0, d).map((r) => r.slice(0, d)))
    const tracks = [...people.values()]
      .filter((r) => r.name === g.name)
      .map((person) => {
        const last = Math.max(...[...person.values].filter(([, y]) => y != null).map(([t]) => t))
        const rows = [...(schedule ?? person.values.keys())]
          .filter((t) => t >= g.first && t <= g.last)
          .sort((x, y) => x - y)
          .map((t) => {
            const y = person.values.get(t)
            const w = t < last ? blocks[a].gapWeight : blocks[a].terminalWeight
            return {
              x: basis(d, scale(t)),
              y: y == null ? null : y - center,
              delta: y == null ? sign * Math.sign(w) * sd : 0,
            }
          })
        const m = matrix(2)
        for (const { x, y } of rows)
          if (y !== null) {
            m[0][0]++
            m[0][1] += x[1]
            m[1][1] += x[1] * x[1]
          }
        const { aa, ab, bb } = update(m, fit.random)
        const post = fit.random.c
          ? [
              [aa, ab],
              [ab, bb],
            ]
          : [[aa]]
        return { rows, post }
      })
    return { sign, observed, covariance, complete, tracks }
  })
  const { normal } = normalStream()
  const factor = arms.reduce((s, a) => s + dot(contrast, multiply(a.complete, contrast)), 0)
  const estimates: number[] = [],
    variances: number[][] = []
  for (let draw = 0; draw < 20; draw++) {
    let chi = 0
    for (let j = 0; j < n - p; j++) chi += normal() ** 2
    const sigma = Math.sqrt((fit.noise * n) / chi)
    const rss = [0, 0, 0]
    let effect = 0
    for (const { observed, covariance, complete, tracks, sign } of arms) {
      const beta = perturb(covariance, normal, sigma).map((v, j) => observed.beta[j] + v)
      const gram = matrix(d + 3)
      for (const { rows, post } of tracks) {
        // Random effects conditional on this person's observed history and
        // this draw of the population parameters. Share the draw across visits.
        const rhs = post.map((_, k) =>
          rows.reduce((s, r) => s + (r.y === null ? 0 : r.x[k] * (r.y - dot(r.x, beta))), 0),
        )
        const deviation = perturb(post, normal, sigma).map((v, k) => v + dot(post[k], rhs))
        const design = rows.map(({ x, y, delta }) => {
          const v = y ?? dot(x, beta) + dot(deviation, x) + sigma * normal()
          return [...x, v, v - delta, v + delta]
        })
        innovations(gram, design, fit.random)
      }
      for (let k = 0; k < 3; k++) {
        const b = multiply(complete, gram[d + k])
        rss[k] += gram[d + k][d + k] - dot(b, gram[d + k])
        if (k === 0) effect += sign * dot(contrast, b)
      }
    }
    estimates.push(effect)
    variances.push(rss.map((v) => (factor * v) / (n + missing - p)))
  }
  // The two shifts are deterministic at fixed covariance ratios. All three
  // contrasts have the same between-imputation variance, but distinct residuals.
  const width =
    sd * blocks.reduce((s, b) => s + Math.abs(b.gapWeight) + Math.abs(b.terminalWeight), 0)
  const pooled = [0, -width, width].map((delta, j) =>
    poolTerm(
      estimates.map((v) => v + delta),
      variances.map((v) => v[j]),
      people.size - p,
      false,
    ),
  )
  return { estimates, variances, pooled }
}

export type Imputation = NonNullable<ReturnType<typeof imputeTrajectories>>
export function pooledNotes(result: Imputation) {
  const [main, low, high] = result.pooled
  const direction = (v: typeof main) => (v.lower > 0 ? 1 : v.upper < 0 ? -1 : 0)
  return [
    'Pooled uncertainty',
    ...result.pooled.map(
      (v, i) =>
        ['Missing at random', 'Lower contrast scenario', 'Higher contrast scenario'][i] +
        ' · ' +
        fmt(v.estimate) +
        ' (95% CI ' +
        fmt(v.lower) +
        ' to ' +
        fmt(v.upper) +
        ').',
    ),
    direction(main) !== direction(low) || direction(main) !== direction(high)
      ? 'The interval conclusion depends on the missing outcomes. Review plausible shifts before claiming a difference.'
      : direction(main) === 0
        ? 'All three intervals include zero. The data do not establish a direction.'
        : 'The pooled intervals stay on the same side of zero in these scenarios.',
    'Within-imputation variance ' +
      fmt(main.within) +
      ', between-imputation variance ' +
      fmt(main.between) +
      ', Monte Carlo SE of the pooled estimate ' +
      fmt(Math.sqrt(main.between / result.estimates.length)) +
      '.',
    '20 Gaussian conditional imputations draw residual scale, population coefficients, participant effects and visit noise. Each completed fit re-estimates coefficients and scale at fixed random-to-residual covariance ratios. Rubin pooling uses approximate participant-based degrees of freedom. The shifted fits use opposing one-SD bounds by group and pattern. Model selection and covariance ratio uncertainty are excluded.',
  ]
}
