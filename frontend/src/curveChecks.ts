import type { Dataset } from './dataset'
import type { Curve, SurvivalPlan } from './survival'
import type { Adjusted, RiskSettings } from './competingModels'

export const replicates = 500
export const bootstrapSeed = 1729
export type CurveChecks = {
  predictors: string[]
  seed: number
  attempted: number
  valid: number
  through: number | null
  radius: number | null
  reduced?: number[][]
  sensitivityError?: string
  reason?: string
}

type Refit = (
  t: Dataset,
  plan: SurvivalPlan,
  curves: Curve[],
  spec: RiskSettings,
) => { adjusted: Adjusted }

// Use the same event-time grid for every draw, including target times that
// disappear from a resample. A simultaneous band needs one maximum per draw.
export function maximumDeviation(original: Adjusted, draw: Adjusted, end: number) {
  let worst = 0,
    j = 0
  for (let k = 0; k < original.times.length && original.times[k] <= end; k++) {
    while (j < draw.times.length && draw.times[j] <= original.times[k]) j++
    for (let i = 0; i < original.values.length; i++) {
      const value = j ? draw.values[i][j - 1] : 0
      worst = Math.max(worst, Math.abs(original.values[i][k] - value))
    }
  }
  return worst
}
export function curveChecks(
  t: Dataset,
  plan: SurvivalPlan,
  curves: Curve[],
  spec: RiskSettings,
  a: Adjusted,
  refit: Refit,
): CurveChecks {
  const out: CurveChecks = {
    predictors: spec.covariates.map((i) => t.columns[i]),
    seed: bootstrapSeed,
    attempted: 0,
    valid: 0,
    through: null,
    radius: null,
  }
  if (curves.length > 1 && spec.covariates.length) {
    try {
      const reduced = refit(t, plan, curves, { ...spec, covariates: [] }).adjusted
      out.reduced = reduced.values
    } catch {
      out.sensitivityError = 'The cohort-only sensitivity fit was unstable.'
    }
  } else
    out.sensitivityError =
      'The cohort-only sensitivity check requires multiple cohorts and a baseline predictor.'
  // Avoid extrapolation and extremely sparse tails in the simultaneous band.
  const end = Math.min(...curves.map((c) => c.steps.filter((s) => s.risk >= 10).at(-1)?.time ?? -1))
  if (end <= 0 || a.times[0] > end) {
    out.reason = 'No shared target-event window with at least ten at risk per cohort.'
    return out
  }
  if (t.rows.length > 2000 || t.rows.length * a.times.length * curves.length > 500000) {
    out.reason =
      'Bootstrap exceeds the browser work limit. The original model and sensitivity results remain available.'
    return out
  }
  const c = plan.columns
  const groups = curves.map((g) => t.rows.filter((row) => c.group < 0 || row[c.group] === g.name))
  let state = bootstrapSeed
  const maxima: number[] = []
  for (let b = 0; b < replicates; b++) {
    out.attempted++
    const sampled = groups.map((group) =>
      group.map(() => {
        state = (state * 48271) % 2147483647
        return group[Math.floor((state / 2147483647) * group.length)]
      }),
    )
    if (
      sampled.some(
        (group) =>
          !group.some((r) => r[c.status] === plan.event) ||
          !group.some((r) => Number(r[c.time]) >= end),
      )
    )
      continue
    try {
      // The resampled participants also define the standardization population.
      // Original curve labels/order and common grid are fixed across draws.
      const next = refit({ ...t, rows: sampled.flat() }, plan, curves, spec).adjusted
      const delta = maximumDeviation(a, next, end)
      if (Number.isFinite(delta)) maxima.push(delta)
    } catch {
      // Failed resamples stay in the reported denominator.
    }
  }
  out.valid = maxima.length
  if (maxima.length < 0.9 * replicates) {
    out.reason = 'Fewer than 90% of draws retained follow-up, target events and a stable fit.'
    return out
  }
  maxima.sort((a, b) => a - b)
  out.through = end
  out.radius = maxima[Math.ceil(0.95 * maxima.length) - 1]
  return out
}

export function bandAt(a: Adjusted, time: number, value: number) {
  const b = a.checks
  if (!b || b.radius === null || b.through === null || time < a.times[0] || time > b.through)
    return null
  return [Math.max(0, value - b.radius), Math.min(1, value + b.radius)] as const
}
