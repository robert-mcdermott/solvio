import type { Dataset } from './dataset'
import type { Curve, SurvivalPlan, SurvivalReport } from './survival'
import { measurement } from './descriptive.ts'
import { csvCell } from './csv.ts'

export type Comparison = {
  logRank: boolean
  cox: boolean
  reference: string
  covariates: number[]
  kmCheck?: boolean
}
export const coefficientLimit = 6

// Upper incomplete gamma ratio Q(df/2, x/2) for small integer degrees of freedom.
// Sum the lower series near zero and use the upper continued fraction in the tail.
export function chiTail(statistic: number, df: number) {
  if (!(statistic >= 0) || !Number.isInteger(df) || df < 1 || df > coefficientLimit)
    throw Error('Invalid chi-square inputs.')
  if (!statistic) return 1
  const a = df / 2,
    x = statistic / 2
  if (x > 800) return 0
  let gamma = df % 2 ? Math.sqrt(Math.PI) : 1
  for (let k = a - 1; k > 0; k--) gamma *= k
  const scale = Math.exp(a * Math.log(x) - x) / gamma
  if (x < a + 1) {
    let term = 1 / a,
      sum = term
    for (let k = 1; k <= 200; k++) {
      term *= x / (a + k)
      sum += term
      if (term < sum * 1e-16) return Math.max(0, 1 - scale * sum)
    }
  } else {
    let b = x + 1 - a,
      c = 1e200,
      d = 1 / b,
      value = d
    for (let i = 1; i <= 200; i++) {
      const v = i * (a - i)
      b += 2
      c = b + v / c
      d = 1 / (b + v * d)
      const delta = c * d
      value *= delta
      if (Math.abs(delta - 1) < 1e-15) return scale * value
    }
  }
  throw Error('Chi-square tail failed to converge.')
}
export const zeros = (n: number): number[] => Array(n).fill(0)
export const matrix = (n: number) => Array.from({ length: n }, () => zeros(n))
export const dot = (a: number[], b: number[]) => a.reduce((s, v, i) => s + v * b[i], 0)
const product = (a: number[][], v: number[]) => a.map((r) => dot(r, v))

// Cholesky solves for positive definite information matrices. Do not silently
// drop a coefficient or regularize a singular comparison.
export function factor(a: number[][]) {
  const n = a.length,
    l = matrix(n)
  const max = Math.max(...a.map((r, i) => r[i]))
  for (let i = 0; i < n; i++)
    for (let j = 0; j <= i; j++) {
      let v = a[i][j]
      for (let k = 0; k < j; k++) v -= l[i][k] * l[j][k]
      if (i === j && !(v > max * 1e-10))
        throw Error(
          'Insufficient independent information. Check for collinear predictors, separation or non-overlapping risk sets.',
        )
      l[i][j] = i === j ? Math.sqrt(v) : v / l[j][j]
    }
  return (rhs: number[]) => {
    const b = rhs.slice()
    for (let i = 0; i < n; i++) {
      for (let j = 0; j < i; j++) b[i] -= l[i][j] * b[j]
      b[i] /= l[i][i]
    }
    for (let i = n - 1; i >= 0; i--) {
      for (let j = i + 1; j < n; j++) b[i] -= l[j][i] * b[j]
      b[i] /= l[i][i]
    }
    return b
  }
}
function test(statistic: number, df: number) {
  if (!Number.isFinite(statistic) || statistic < 0) throw Error('Test statistic unavailable.')
  return { statistic, df, p: chiTail(statistic, df) }
}

function logRank(curves: Curve[]) {
  const n = curves.length,
    df = n - 1
  if (n < 2) throw Error('A log-rank test needs at least two cohorts.')
  const risk = curves.map((c) => c.n),
    expected = zeros(n),
    cov = matrix(df)
  const rows = curves
    .flatMap((c, i) => c.steps.map((s) => ({ ...s, i })))
    .sort((a, b) => a.time - b.time)
  for (let start = 0; start < rows.length;) {
    let end = start,
      d = 0
    while (end < rows.length && rows[end].time === rows[start].time) d += rows[end++].events
    const total = risk.reduce((s, r) => s + r, 0)
    const fraction = risk.map((r) => r / total)
    // Multivariate hypergeometric covariance for all failures at this time.
    const weight = total > 1 ? (d * (total - d)) / (total - 1) : 0
    for (let i = 0; i < n; i++) {
      expected[i] += d * fraction[i]
      if (i < df)
        for (let j = 0; j < df; j++)
          cov[i][j] += weight * fraction[i] * ((i === j ? 1 : 0) - fraction[j])
    }
    while (start < end) {
      const r = rows[start++]
      risk[r.i] -= r.events + r.censored
    }
  }
  const score = curves.slice(0, df).map((c, i) => c.events - expected[i])
  const result = test(dot(score, factor(cov)(score)), df)
  return { ...result, expected }
}

export function checkComparison(t: Dataset, plan: SurvivalPlan, names: string[], spec: Comparison) {
  if (
    typeof spec.logRank !== 'boolean' ||
    typeof spec.cox !== 'boolean' ||
    (!spec.logRank && !spec.cox)
  )
    throw Error('Select a comparison method.')
  if (spec.logRank && names.length < 2)
    throw Error('Choose a cohort column with two to four groups for the log-rank test.')
  const { reference, covariates } = spec
  if (
    !Array.isArray(covariates) ||
    covariates.length > coefficientLimit ||
    new Set(covariates).size !== covariates.length
  )
    throw Error('Choose distinct baseline predictors.')
  if (!spec.cox) {
    if (covariates.length || reference !== '')
      throw Error('Clear Cox settings for a log-rank test alone.')
    return
  }
  if (names.length > 1 ? !names.includes(reference) : reference !== '')
    throw Error('Choose a reference cohort.')
  const count = names.length - 1 + covariates.length
  if (!count || count > coefficientLimit)
    throw Error('Use one to six coefficients, counting each non-reference cohort.')
  for (const j of covariates) {
    if (
      !Number.isInteger(j) ||
      j < 0 ||
      j >= t.columns.length ||
      Object.values(plan.columns).includes(j)
    )
      throw Error('Choose baseline predictors distinct from the survival fields.')
    if (/[\p{Cc}\p{Cf}\p{Cs}\uFFFE\uFFFF]/u.test(t.columns[j]))
      throw Error('Use plain text for predictor names.')
    const invalid = t.rows.findIndex((r) => measurement(r[j]) === null)
    if (invalid >= 0)
      throw Error(
        'Data row ' +
          (invalid + 1) +
          ' · ' +
          t.columns[j] +
          ' must be numeric and complete. No rows were removed.',
      )
    if (t.rows.every((r) => Number(r[j]) === Number(t.rows[0][j])))
      throw Error(t.columns[j] + ' is constant. Choose another predictor.')
  }
}

type Row = { time: number; event: boolean; x: number[] }
export function moments(n: number) {
  return { weight: 0, first: zeros(n), second: matrix(n) }
}
export function accumulate(dest: ReturnType<typeof moments>, x: number[], weight: number) {
  dest.weight += weight
  for (let j = 0; j < x.length; j++) {
    const wx = weight * x[j]
    dest.first[j] += wx
    for (let k = 0; k <= j; k++) dest.second[j][k] += wx * x[k]
  }
}

// Sweep backwards by time. All members of a tie enter the risk set together.
// Only the event subset is fractionally removed in each Efron denominator.
function evaluate(
  rows: Row[],
  beta: number[],
  diagnose = false,
  clock?: Map<number, number>,
  ties: 'efron' | 'breslow' = 'efron',
) {
  const p = beta.length,
    score = zeros(p),
    info = matrix(p),
    risk = moments(p)
  const slope = zeros(p),
    cross = matrix(p),
    trend = matrix(p)
  let loglik = 0
  const end = rows[0].time
  for (let i = 0; i < rows.length;) {
    const time = rows[i].time,
      g = clock?.get(time) ?? time / end
    const deaths = moments(p)
    let d = 0
    while (i < rows.length && rows[i].time === time) {
      const { x, event } = rows[i++]
      const eta = dot(x, beta)
      if (!Number.isFinite(eta) || Math.abs(eta) > 200)
        throw Error('Unstable Cox fit. Check separation or rescale predictors.')
      const weight = Math.exp(eta)
      accumulate(risk, x, weight)
      if (event) {
        d++
        loglik += eta
        accumulate(deaths, x, weight)
        for (let j = 0; j < p; j++) {
          score[j] += x[j]
          if (diagnose) slope[j] += g * x[j]
        }
      }
    }
    for (let l = 0; l < d; l++) {
      const f = ties === 'breslow' ? 0 : l / d,
        denom = risk.weight - f * deaths.weight
      loglik -= Math.log(denom)
      const mean = risk.first.map((v, j) => (v - f * deaths.first[j]) / denom)
      for (let j = 0; j < p; j++) {
        score[j] -= mean[j]
        if (diagnose) slope[j] -= g * mean[j]
        for (let k = 0; k <= j; k++) {
          const v = (risk.second[j][k] - f * deaths.second[j][k]) / denom - mean[j] * mean[k]
          info[j][k] += v
          info[k][j] = info[j][k]
          if (diagnose) {
            cross[j][k] += g * v
            trend[j][k] += g * g * v
            cross[k][j] = cross[j][k]
            trend[k][j] = trend[j][k]
          }
        }
      }
    }
  }
  return { loglik, score, info, slope, cross, trend }
}

function diagnostics(fit: ReturnType<typeof evaluate>, solve: (rhs: number[]) => number[]) {
  // Efficient score for coefficient-by-elapsed-time interactions, adjusting
  // the interaction information for estimation of the baseline coefficients.
  const { slope, trend, cross, score } = fit
  const adjustment = product(cross, solve(score))
  const u = slope.map((v, j) => v - adjustment[j])
  const efficient = trend.map((r, i) => {
    const correction = product(cross, solve(cross[i]))
    return r.map((v, j) => v - correction[j])
  })
  const individual = u.map((v, j) =>
    efficient[j][j] > 1e-12 * fit.info[j][j] ? test((v * v) / efficient[j][j], 1) : null,
  )
  let global = null
  if (individual.every((v) => v !== null)) {
    try {
      global = test(dot(u, factor(efficient)(u)), u.length)
    } catch {
      /* insufficient independent time variation */
    }
  }
  return { global, individual }
}

// Left-continuous pooled KM transform used by the default cox.zph score check.
// Each tied set uses the survival just before its events and censorings.
function failureClock(rows: Row[]) {
  const clock = new Map<number, number>()
  let remaining = 1
  for (let i = rows.length - 1; i >= 0;) {
    const time = rows[i].time,
      risk = i + 1
    clock.set(time, 1 - remaining)
    let events = 0
    while (i >= 0 && rows[i].time === time) if (rows[i--].event) events++
    remaining *= 1 - events / risk
  }
  return clock
}

export function cox(table: Dataset, plan: SurvivalPlan, curves: Curve[], spec: Comparison) {
  const contrasts = curves.length === 1 ? [] : curves.filter((c) => c.name !== spec.reference)
  const names = [
    ...contrasts.map((c) => c.name + ' vs ' + spec.reference),
    ...spec.covariates.map((j) => table.columns[j]),
  ]
  const c = plan.columns
  if (curves.some((r) => !r.events))
    throw Error('A cohort has no events. A finite hazard ratio cannot be established.')
  const rows = table.rows.map((r) => ({
    time: Number(r[c.time]),
    event: r[c.status] === plan.event,
    x: [
      ...contrasts.map((a) => Number(a.name === r[c.group])),
      ...spec.covariates.map((j) => Number(r[j])),
    ],
  }))
  return fitCoxRows(rows, names, 'efron', spec.kmCheck)
}

// Takes ownership of the rows for scaling and risk-set ordering.
export function fitCoxRows(
  rows: Row[],
  names: string[],
  ties: 'efron' | 'breslow',
  kmCheck = false,
) {
  const p = names.length
  if (rows.filter((r) => r.event).length <= p)
    throw Error(
      'Too few events for the requested coefficients. Reduce the model or obtain more follow-up.',
    )
  if (!rows.some((r) => !r.event || r.time !== rows[0].time))
    throw Error('All participants had the event at the same time. No event ordering is available.')
  const scales = names.map((_, j) => {
    const values = rows.map((r) => r.x[j])
    const low = Math.min(...values),
      span = Math.max(...values) - low
    for (const r of rows) r.x[j] = (r.x[j] - low) / span - 0.5
    return span
  })
  rows.sort((a, b) => b.time - a.time)
  let beta = zeros(p),
    fit = evaluate(rows, beta, false, undefined, ties)
  const initial = fit.loglik
  for (let iteration = 0; iteration < 35; iteration++) {
    const solve = factor(fit.info)
    const step = solve(fit.score)
    if (Math.max(...step.map(Math.abs)) < 1e-8) {
      const final = evaluate(rows, beta, true, undefined, ties)
      const ph = diagnostics(final, solve)
      const coefficients = names.map((name, j) => {
        const unit = zeros(p)
        unit[j] = 1
        const se = Math.sqrt(solve(unit)[j]) / scales[j],
          estimate = beta[j] / scales[j]
        const hr = Math.exp(estimate),
          lower = Math.exp(estimate - 1.959963984540054 * se),
          upper = Math.exp(estimate + 1.959963984540054 * se)
        if (
          !Number.isFinite(upper) ||
          !(upper > lower) ||
          lower <= 0 ||
          !Number.isFinite(se) ||
          se * scales[j] > 100
        )
          throw Error('Unstable coefficient or interval. Check separation and predictor units.')
        return {
          name,
          estimate,
          se,
          hr,
          lower,
          upper,
          p: chiTail((estimate / se) ** 2, 1),
          ph: ph.individual[j],
        }
      })
      return {
        coefficients,
        ph: ph.global,
        ...(kmCheck
          ? { km: diagnostics(evaluate(rows, beta, true, failureClock(rows), ties), solve) }
          : {}),
        likelihoodRatio: test(Math.max(0, 2 * (final.loglik - initial)), p),
      }
    }
    let scale = 1
    while (true) {
      const next = beta.map((b, j) => b + scale * step[j])
      if (next.every((b) => Math.abs(b) < 80)) {
        const candidate = evaluate(rows, next, false, undefined, ties)
        if (candidate.loglik >= fit.loglik - 1e-10) {
          beta = next
          fit = candidate
          break
        }
      }
      scale /= 2
      if (scale < 1e-7) throw Error('Cox fit stalled. Check separation or reduce the model.')
    }
  }
  throw Error('Cox fit did not converge. Check separation and the chosen predictors.')
}

export function attempt<T>(run: () => T) {
  try {
    return { result: run(), error: '' }
  } catch (e) {
    return { result: null, error: (e as Error).message }
  }
}
export function comparisons(t: Dataset, plan: SurvivalPlan, curves: Curve[], settings: Comparison) {
  checkComparison(
    t,
    plan,
    curves.map((c) => c.name),
    settings,
  )
  return {
    logRank: settings.logRank ? attempt(() => logRank(curves)) : null,
    cox: settings.cox ? attempt(() => cox(t, plan, curves, settings)) : null,
  }
}

export type CoxFit = ReturnType<typeof cox>
export function phInterpretation(fit: CoxFit) {
  const flagged = (v: typeof fit.ph) => v !== null && v.p < 0.05
  const terms = fit.coefficients.filter(
    (c, i) => flagged(c.ph) || flagged(fit.km?.individual[i] ?? null),
  )
  const global = flagged(fit.ph) || flagged(fit.km?.global ?? null)
  const unavailable = !fit.ph || (fit.km && !fit.km.global)
  const scope = fit.km ? 'elapsed time and pooled Kaplan–Meier time' : 'elapsed time'
  return (
    'PH score checks using ' +
    scope +
    ' (exploratory, unadjusted). ' +
    (global || terms.length
      ? 'Time dependence flagged at p < 0.05 for ' +
        [...(global ? ['the overall model'] : []), ...terms.map((c) => c.name)].join(', ') +
        '. A constant hazard ratio may obscure change. Review the curves and consider time-varying effects.'
      : unavailable
        ? 'Insufficient time variation for a full assessment. Treat constant hazard ratios cautiously.'
        : 'No time trend flagged at p < 0.05. These checks cannot establish proportional hazards.')
  )
}

type Test = ReturnType<typeof test>
export function inferenceCSV(report: SurvivalReport) {
  const { plan, curves, inference } = report
  if (!inference) throw Error('No comparisons selected.')
  const common = [
    report.sha256,
    report.synthetic ? 'Synthetic' : '',
    plan.endpoint,
    plan.origin,
    plan.unit,
    plan.comparison?.reference ?? '',
  ]
  const rows: (number | string | null)[][] = [
    [
      'Source SHA-256',
      'Example',
      'Endpoint',
      'Origin',
      'Unit',
      'Reference',
      'Method',
      'Term',
      'N',
      'Observed',
      'Expected',
      'Coefficient',
      'SE',
      'HR',
      'Lower 95%',
      'Upper 95%',
      'Chi-square',
      'df',
      'p',
      'Note',
    ],
  ]
  function add(method: string, term: string, t: Test | null, note = '') {
    rows.push([
      ...common,
      method,
      term,
      null,
      null,
      null,
      null,
      null,
      null,
      null,
      null,
      t?.statistic ?? null,
      t?.df ?? null,
      t?.p ?? null,
      note,
    ])
  }
  const { logRank, cox } = inference
  if (logRank) {
    add('Log-rank', 'Global', logRank.result, logRank.error)
    const rank = logRank.result
    if (rank)
      curves.forEach((c, i) =>
        rows.push([
          ...common,
          'Log-rank',
          c.name,
          c.n,
          c.events,
          rank.expected[i],
          null,
          null,
          null,
          null,
          null,
          null,
          null,
          null,
          '',
        ]),
      )
  }
  if (cox) {
    const fit = cox.result
    add('Cox likelihood ratio (Efron)', 'Global', fit?.likelihoodRatio ?? null, cox.error)
    if (fit) {
      for (const term of fit.coefficients) {
        rows.push([
          ...common,
          'Cox Wald (Efron)',
          term.name,
          null,
          null,
          null,
          term.estimate,
          term.se,
          term.hr,
          term.lower,
          term.upper,
          null,
          1,
          term.p,
          'Per unit or versus reference',
        ])
        add('PH score (elapsed time)', term.name, term.ph, term.ph ? '' : 'Unavailable')
      }
      if (fit.km) {
        const km = fit.km
        fit.coefficients.forEach((term, i) =>
          add('PH score (KM time)', term.name, km.individual[i]),
        )
        add('PH score (KM time)', 'Global', km.global)
      }
      add('PH score (elapsed time)', 'Global', fit.ph, fit.ph ? '' : 'Unavailable')
    }
  }
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
