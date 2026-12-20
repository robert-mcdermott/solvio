import { bandAt, curveChecks, type CurveChecks } from './curveChecks.ts'
import type { Dataset } from './dataset'
import type { Curve, SurvivalPlan } from './survival'
import {
  accumulate,
  attempt,
  checkComparison,
  chiTail,
  cox,
  dot,
  factor,
  matrix,
  moments,
  phInterpretation,
  zeros,
} from './survivalInference.ts'
import { csvCell } from './csv.ts'

export type RiskSettings = {
  uncertainty?: true
  fineGray: boolean
  causeSpecific: boolean
  reference: string
  covariates: number[]
}
export type Adjusted = { times: number[]; values: number[][]; checks?: CurveChecks }

export function checkRisks(t: Dataset, plan: SurvivalPlan, names: string[], spec: RiskSettings) {
  if (
    (spec.uncertainty !== undefined && (!spec.fineGray || spec.uncertainty !== true)) ||
    !plan.competing ||
    plan.comparison ||
    typeof spec.fineGray !== 'boolean' ||
    typeof spec.causeSpecific !== 'boolean' ||
    !(spec.fineGray || spec.causeSpecific)
  )
    throw Error('Select a competing-risk model and review both event types.')
  checkComparison(t, plan, names, { ...spec, cox: true, logRank: false })
}

type Row = { time: number; event: boolean; other: boolean; x: number[] }
type Block = { time: number; rows: Row[]; g: number }

// Left limit of the pooled censoring survival. Both failure types leave the
// risk set before censorings at the same recorded time.
function blocks(rows: Row[]) {
  const out: Block[] = []
  let g = 1
  for (let i = 0; i < rows.length;) {
    const time = rows[i].time,
      start = i
    let censored = 0
    while (i < rows.length && rows[i].time === time) {
      const r = rows[i++]
      if (!r.event && !r.other) censored++
    }
    out.push({ time, rows: rows.slice(start, i), g })
    if (censored) g *= (rows.length - i) / (rows.length - i + censored)
  }
  return out
}

// The ordinary risk sums are suffixes. Earlier competing events remain in
// the subdistribution risk set, weighted by G(t-)/G(T_i-).
function evaluate(data: Block[], beta: number[]) {
  const p = beta.length,
    risk = moments(p),
    retained = moments(p)
  const score = zeros(p),
    info = matrix(p)
  let likelihood = 0
  const sums = data.map(() => moments(p))
  for (let i = data.length - 1; i >= 0; i--) {
    for (const r of data[i].rows) {
      const eta = dot(r.x, beta)
      if (!Number.isFinite(eta) || Math.abs(eta) > 180)
        throw Error('Unstable Fine–Gray fit. Review predictor scales and separation.')
      accumulate(risk, r.x, Math.exp(eta))
    }
    sums[i] = {
      weight: risk.weight,
      first: risk.first.slice(),
      second: risk.second.map((r) => r.slice()),
    }
  }
  const steps = data.map(({ g, time, rows }, i) => {
    const s = sums[i],
      denom = s.weight + g * retained.weight
    const mean = s.first.map((v, j) => (v + g * retained.first[j]) / denom)
    let d = 0
    for (const r of rows) {
      if (!r.event) continue
      d++
      likelihood += dot(r.x, beta) - Math.log(denom)
      for (let j = 0; j < p; j++) score[j] += r.x[j] - mean[j]
    }
    for (let j = 0; j < p; j++)
      for (let k = 0; k <= j; k++) {
        info[j][k] += d * ((s.second[j][k] + g * retained.second[j][k]) / denom - mean[j] * mean[k])
        info[k][j] = info[j][k]
      }
    // Only later target events use these retained participants.
    for (const r of rows) if (r.other) accumulate(retained, r.x, Math.exp(dot(r.x, beta)) / g)
    return { time, mean, jump: d / denom }
  })
  return { score, info, steps, likelihood }
}

function fitGray(data: Block[], p: number) {
  let beta = zeros(p),
    fit = evaluate(data, beta)
  for (let iter = 0; iter < 35; iter++) {
    const solve = factor(fit.info),
      step = solve(fit.score)
    if (Math.max(...step.map(Math.abs)) < 1e-8) return { beta, solve, steps: fit.steps }
    let scale = 1
    for (;;) {
      const next = beta.map((b, j) => b + scale * step[j])
      if (next.every((b) => Math.abs(b) < 80)) {
        const candidate = evaluate(data, next)
        if (candidate.likelihood >= fit.likelihood - 1e-10) {
          beta = next
          fit = candidate
          break
        }
      }
      scale /= 2
      if (scale < 1e-7) throw Error('Fine–Gray fit stalled. Check separation and collinearity.')
    }
  }
  throw Error('Fine–Gray fit failed to converge. Review the event counts and predictors.')
}

// Sum weighted score residuals over each participant's full follow-up,
// including their retained intervals. Treat the censoring weights as fixed.
function robustSE(data: Block[], fit: ReturnType<typeof fitGray>) {
  const { beta, steps, solve } = fit,
    p = beta.length,
    variance = zeros(p)
  const prefix = zeros(p),
    suffix = zeros(p)
  let base = 0,
    tail = 0
  steps.forEach(({ jump, mean }, i) => {
    const w = jump * data[i].g
    tail += w
    for (let j = 0; j < p; j++) suffix[j] += w * mean[j]
  })
  data.forEach(({ rows, g }, i) => {
    const { mean, jump } = steps[i]
    base += jump
    tail -= jump * g
    for (let j = 0; j < p; j++) {
      prefix[j] += jump * mean[j]
      suffix[j] -= jump * g * mean[j]
    }
    for (const r of rows) {
      const weight = Math.exp(dot(r.x, beta))
      const u = r.x.map(
        (x, j) =>
          (r.event ? x - mean[j] : 0) -
          weight * (x * base - prefix[j] + (r.other ? (x * tail - suffix[j]) / g : 0)),
      )
      solve(u).forEach((v, j) => (variance[j] += v * v))
    }
  })
  return variance.map(Math.sqrt)
}

function fineGray(table: Dataset, plan: SurvivalPlan, curves: Curve[], spec: RiskSettings) {
  const { columns: c } = plan
  const contrasts = curves.length === 1 ? [] : curves.filter((g) => g.name !== spec.reference)
  const names = [
    ...contrasts.map((g) => g.name + ' vs ' + spec.reference),
    ...spec.covariates.map((i) => table.columns[i]),
  ]
  const p = names.length,
    events = table.rows.filter((row) => row[c.status] === plan.event).length
  if (curves.some((g) => !g.events) || events <= p)
    throw Error(
      'Too few target events. Each cohort needs observed target events and the total must exceed the coefficient count.',
    )
  const rows = table.rows.map((r) => ({
    time: Number(r[c.time]),
    event: r[c.status] === plan.event,
    other: r[c.status] === plan.competing!.code,
    x: [
      ...contrasts.map((g) => Number(r[c.group] === g.name)),
      ...spec.covariates.map((i) => Number(r[i])),
    ],
  }))
  const scales = names.map((_, j) => {
    const col = rows.map((r) => r.x[j]),
      low = Math.min(...col),
      span = Math.max(...col) - low
    for (const r of rows) r.x[j] = (r.x[j] - low) / span - 0.5
    return span
  })
  const data = blocks(rows.sort((a, b) => a.time - b.time))
  const fit = fitGray(data, p),
    se = robustSE(data, fit)
  const coefficients = names.map((name, j) => {
    const estimate = fit.beta[j] / scales[j],
      error = se[j] / scales[j]
    const hr = Math.exp(estimate),
      lower = Math.exp(estimate - 1.959963984540054 * error),
      upper = Math.exp(estimate + 1.959963984540054 * error)
    if (!(lower > 0 && upper > lower && Number.isFinite(upper) && se[j] > 0 && se[j] < 100))
      throw Error('Unstable subdistribution hazard ratio. Check separation and predictor units.')
    return { name, estimate, hr, lower, upper, se: error, p: chiTail((estimate / error) ** 2, 1) }
  })
  // Direct standardization over all baseline profiles, changing only cohort.
  const times: number[] = [],
    hazards: number[] = []
  let h = 0
  for (const step of fit.steps)
    if (step.jump) {
      h += step.jump
      times.push(step.time)
      hazards.push(h)
    }
  if (times.length * rows.length * curves.length > 20000000)
    throw Error(
      'Too many prediction evaluations for this browser. Use a dedicated statistical environment for this fit.',
    )
  const values = curves.map((g) => {
    const group = contrasts.map((a) => Number(g.name === a.name) - 0.5)
    const weights = rows.map((r) => Math.exp(dot([...group, ...r.x.slice(group.length)], fit.beta)))
    return hazards
      .slice(0, times.filter((t) => t <= g.steps[g.steps.length - 1].time).length)
      .map((v) => weights.reduce((sum, w) => sum - Math.expm1(-w * v), 0) / rows.length)
  })
  const adjusted: Adjusted = { times, values }
  return { coefficients, adjusted }
}

export function riskModels(t: Dataset, plan: SurvivalPlan, curves: Curve[], spec: RiskSettings) {
  checkRisks(
    t,
    plan,
    curves.map((c) => c.name),
    spec,
  )
  const options = { ...spec, logRank: false, cox: true, kmCheck: true }
  const other = curves.map((c) => ({
    ...c,
    events: c.steps.reduce((n, s) => n + s.incidence!.competing, 0),
  }))
  return {
    gray: spec.fineGray
      ? attempt(() => {
          const fit = fineGray(t, plan, curves, spec)
          if (spec.uncertainty)
            fit.adjusted.checks = curveChecks(t, plan, curves, spec, fit.adjusted, fineGray)
          return fit
        })
      : undefined,
    target: spec.causeSpecific ? attempt(() => cox(t, plan, curves, options)) : undefined,
    other: spec.causeSpecific
      ? attempt(() => cox(t, { ...plan, event: plan.competing!.code }, other, options))
      : undefined,
  }
}
export type RiskModels = ReturnType<typeof riskModels>
export function adjustedAt(a: Adjusted, index: number, time: number) {
  let lo = 0,
    hi = a.values[index].length
  while (lo < hi) {
    const mid = (lo + hi) >>> 1
    if (a.times[mid] <= time) lo = mid + 1
    else hi = mid
  }
  return lo ? a.values[index][lo - 1] : 0
}

const fmt = (n: number) => String(+n.toPrecision(4))
function formatEstimate(a: Adjusted, i: number, time: number) {
  const v = adjustedAt(a, i, time),
    bounds = bandAt(a, time, v)
  return (
    fmt(100 * v) +
    '%' +
    (bounds ? ' [' + fmt(bounds[0] * 100) + '–' + fmt(bounds[1] * 100) + '%]' : '')
  )
}
export function modelEntries(models: RiskModels, plan: SurvivalPlan) {
  return [
    { title: 'Fine–Gray · ' + plan.endpoint, measure: 'sHR', fit: models.gray },
    { title: 'Cause-specific · ' + plan.endpoint, measure: 'HR', fit: models.target },
    { title: 'Cause-specific · ' + plan.competing!.name, measure: 'HR', fit: models.other },
  ].filter((m) => !!m.fit)
}
export function modelNotes(
  models: RiskModels,
  plan: SurvivalPlan,
  curves: Curve[],
  time: number,
  tableVisible = false,
) {
  const lines: string[] = []
  const gray = models.gray?.result
  const target = models.target?.result
  if (models.gray)
    lines.push(
      'Fine–Gray sHR describes the target subdistribution hazard. Breslow ties, pooled censoring weights, participant sandwich intervals treating weights as fixed.',
    )
  if (models.target)
    lines.push(
      'Cause-specific Cox HR describes the instantaneous rate among those still event-free. Efron ties. Each fit removes the alternate event at its occurrence.',
    )
  for (const { title, measure, fit } of modelEntries(models, plan)) {
    if (!fit?.result) {
      lines.push(title + ' unavailable. ' + fit?.error)
      continue
    }
    const model = fit.result
    const events = curves.reduce(
      (sum, c) =>
        sum +
        (fit === models.other ? c.steps.reduce((n, s) => n + s.incidence!.competing, 0) : c.events),
      0,
    )
    lines.push(
      title +
        ' · ' +
        events +
        ' events' +
        (tableVisible
          ? ''
          : ' · ' +
            measure +
            ' (95% CI) · ' +
            model.coefficients
              .map((c) => c.name + ' ' + fmt(c.hr) + ' (' + fmt(c.lower) + '–' + fmt(c.upper) + ')')
              .join(', ')),
    )
    if (events < 10 * model.coefficients.length)
      lines.push('Few events per coefficient. Estimates may be unstable.')
    if ('ph' in model) lines.push(phInterpretation(model))
  }
  if (gray) {
    const a = gray.adjusted,
      b = a.checks
    if (b) {
      lines.push(
        'Participant bootstrap within cohorts · ' +
          b.valid +
          '/' +
          b.attempted +
          ' usable draws · seed ' +
          b.seed +
          '. ' +
          (b.reason ??
            'Approximate simultaneous 95% band across cohorts from ' +
              a.times[0] +
              ' to ' +
              b.through +
              ' ' +
              plan.unit +
              '.'),
      )
      if (b.reduced) {
        const reduced = { times: a.times, values: b.reduced }
        lines.push(
          'Sensitivity at ' +
            time +
            ' ' +
            plan.unit +
            ' · standardized minus cohort-only Fine–Gray (percentage points) · ' +
            curves
              .flatMap((c, i) =>
                time > c.steps[c.steps.length - 1].time
                  ? []
                  : [
                      c.name +
                        ' ' +
                        fmt(100 * (adjustedAt(a, i, time) - adjustedAt(reduced, i, time))),
                    ],
              )
              .join(', ') +
            '. This shift cannot establish confounding.',
        )
      } else if (b.sensitivityError) lines.push(b.sensitivityError)
    }
    lines.push(
      'Fine–Gray estimates standardized to the pooled baseline profiles at ' +
        time +
        ' ' +
        plan.unit +
        (bandAt(a, time, 0) ? ' (95% band) · ' : ' (point estimates only) · ') +
        curves
          .map(
            (c, i) =>
              c.name +
              ' ' +
              (time > c.steps[c.steps.length - 1].time
                ? 'beyond follow-up'
                : formatEstimate(a, i, time)),
          )
          .join(', '),
    )
    if (target) {
      const discordant = gray.coefficients.filter(
        (g, i) => g.estimate * target.coefficients[i].estimate < 0,
      )
      if (discordant.length)
        lines.push(
          'Opposite point-estimate directions for ' +
            discordant.map((g) => g.name).join(', ') +
            '. The models use different risk sets. Inspect the competing event and uncertainty before interpreting the difference.',
        )
    }
  }
  const focus = gray ?? target
  if (focus) {
    const term = focus.coefficients[0]
    const label = gray ? 'subdistribution hazard' : 'cause-specific hazard'
    lines.push(
      'For ' +
        term.name +
        ', the estimated ' +
        label +
        ' of ' +
        plan.endpoint +
        (term.lower <= 1 && term.upper >= 1
          ? ' has an interval including 1. Direction remains uncertain.'
          : term.hr > 1
            ? ' is higher.'
            : ' is lower.') +
        ' These associations do not establish causation. Check covariate overlap, censoring and proportionality.',
    )
  }
  return lines
}
export function modelsCSV(models: RiskModels, plan: SurvivalPlan) {
  const rows: (string | number)[][] = [
    [
      'Model',
      'Measure',
      'Term',
      'Log estimate',
      'SE',
      'Ratio',
      'Lower 95%',
      'Upper 95%',
      'Wald p',
      'Error',
    ],
  ]
  for (const { title, measure, fit } of modelEntries(models, plan)) {
    if (fit?.result)
      for (const c of fit.result.coefficients)
        rows.push([title, measure, c.name, c.estimate, c.se, c.hr, c.lower, c.upper, c.p, ''])
    else rows.push([title, measure, '', '', '', '', '', '', '', fit?.error ?? 'Unavailable'])
  }
  return rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
export function predictionsCSV(data: Adjusted, curves: Curve[], plan: SurvivalPlan) {
  return (
    [
      [
        'Cohort',
        'Endpoint',
        'Time',
        'Unit',
        'Standardized probability',
        'Simultaneous 95% lower',
        'Simultaneous 95% upper',
        'Cohort-only probability',
      ],
      ...data.values.flatMap((values, i) =>
        values.map((v, j) => [
          curves[i].name,
          plan.endpoint,
          data.times[j],
          plan.unit,
          v,
          ...(bandAt(data, data.times[j], v) ?? [null, null]),
          data.checks?.reduced?.[i][j] ?? null,
        ]),
      ),
    ]
      .map((row) => row.map(csvCell).join(','))
      .join('\r\n') + '\r\n'
  )
}
