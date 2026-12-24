import { validationInput } from './externalValidation.ts'
import { timeAnalysis } from './timeReconciliation.ts'
import { replayCalculation } from './chatReplay.ts'
import { checkFit } from './checkFit.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement, profile } from './descriptive.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { regressionFields, regressionInput } from './regressionPlan.ts'
import type { Snapshot } from './resultSummary.ts'

type Interval = { estimate: number; lower: number; upper: number }
type Scale = { factor: number; original: string; target: string }
export type Proposal = {
  source: number
  pmid: string
  passage: string
  context: string[]
  published: Interval
  changes: {
    completeVisits?: boolean
    age?: { low: number; high: number }
    sex?: 'female' | 'male'
    adjust?: string[]
    exposureScale?: Scale
    outcomeScale?: Scale
    threshold?: { value: number; inclusive: boolean; unit: string }
  }
}
export type BaselineProbe = Pick<Proposal, 'source' | 'pmid' | 'passage' | 'context'> & {
  probe: 'baseline'
  changes: { adjust: ['age', 'sex'] }
}
export type SensitivityRequest = Proposal | BaselineProbe
export type Fit = Interval & {
  n: number
  diagnostic?: string
  caution?: boolean
}
export type Check = {
  label: string
  fit?: Fit
  control?: Fit
  interpretation: string
}
export type Rerun = { proposal: Proposal; checks: Check[] }
const normalized = (name: string) =>
  name.replaceAll('_', ' ').trim().toLowerCase().replace(/\s+/g, ' ')
const side = (v: Interval, zero: number) => (v.lower > zero ? 1 : v.upper < zero ? -1 : 0)
const interval = ({ estimate, lower, upper }: Interval, n: number): Fit => ({
  estimate,
  lower,
  upper,
  n,
})

function fit(y: number[], xs: number[][], binary: boolean): Fit {
  if (y.length < Math.max(12, 5 * xs.length + 5) || xs.some((x) => new Set(x).size < 2))
    throw Error('Too few observations or too little predictor variation in this subset.')
  if (binary) {
    const events = y.filter(Boolean).length
    if (Math.min(events, y.length - events) < 5 * xs.length)
      throw Error('Too few events or non-events for this adjustment set.')
    const model = logisticModel(y, xs)
    checkFit(y, xs, model.terms, model)
    return interval(model.terms[0], y.length)
  }
  if (new Set(y).size < 3) throw Error('Insufficient outcome variation in this subset.')
  const model = linearModel(y, xs)
  checkFit(y, xs, model.terms, model)
  return interval(model.terms[0], y.length)
}

export function interpret(before: Fit, after: Fit, target: Interval, zero: number) {
  if (before.caution || after.caution)
    return 'The proportional hazards diagnostics require review. Direction remains unresolved.'
  if (!side(after, zero))
    return 'The refit interval includes the null. The disagreement is unresolved.'
  if (side(before, zero) === side(target, zero) && side(after, zero) !== side(target, zero))
    return 'This cohort already pointed in the published direction. The change moves it away.'
  if (side(after, zero) !== side(target, zero))
    return 'The refit interval still points away from the published direction.'
  if (side(before, zero) === side(target, zero))
    return 'The original model already points in the published direction on these rows. Check sample selection.'
  if (!side(before, zero))
    return 'The refit points in the published direction. The same-row baseline is inconclusive.'
  return 'The direction reverses toward the published result in this sensitivity check. The change is a possible explanation.'
}

export function eligibleAnalysis(saved: Snapshot) {
  const settings = saved.run?.settings
  if (saved.chart.synthetic || saved.pipelineResult) return false
  if (settings?.kind === 'survival') {
    const p = settings.plan
    return (
      !!p.comparison?.cox &&
      !p.competing &&
      p.columns.group === -1 &&
      saved.figure?.kind === 'survival' &&
      saved.figure.hazards?.[0]?.model === 'cox'
    )
  }
  if (settings?.kind === 'mixed')
    return settings.plan.group === -1 && !settings.plan.compare && saved.figure?.kind === 'mixed'
  return (
    settings?.kind === 'regression' &&
    !settings.plan.pool &&
    !settings.plan.transport &&
    saved.figure?.kind === 'regression'
  )
}

export async function reconcile(
  table: Dataset,
  saved: Snapshot,
  requests: SensitivityRequest[],
  validation?: Dataset,
) {
  const proposals = requests.filter((p): p is Proposal => !('probe' in p))
  if (!eligibleAnalysis(saved) || !table.sha256 || !requests.length || requests.length > 3)
    throw Error('Select a supported original fit and up to three published estimates.')
  const { rebuilt } = await replayCalculation(table, saved, validation)
  const fingerprints = { input: table.sha256, output: saved.run!.output }
  if (proposals.length !== requests.length) {
    const probe = requests[0]
    if (
      requests.length !== 1 ||
      rebuilt.kind !== 'survival' ||
      !('probe' in probe) ||
      probe.probe !== 'baseline' ||
      probe.changes.adjust.join() !== 'age,sex'
    )
      throw Error('Unexpected exploratory adjustment request.')
    const spec = timeAnalysis(table, rebuilt, interpret)
    const check = spec.baselineCheck()
    return {
      ...fingerprints,
      ...spec.description,
      original: spec.original,
      cohorts: undefined,
      results: [{ proposal: probe, checks: [check] }],
      conclusion:
        'This paper mentions adjustment for age and sex. The local check tests those two factors alone. Other covariates, populations and contrasts may differ. No published estimate is used as a target.',
    }
  }
  if (rebuilt.kind === 'survival' || rebuilt.kind === 'mixed') {
    const spec = timeAnalysis(table, rebuilt, interpret)
    checkDirection(proposals, spec.original, spec.zero)
    const results = proposals.map(spec.run)
    return {
      ...fingerprints,
      ...spec.description,
      original: spec.original,
      results,
      cohorts: undefined,
      conclusion: conclude(results, spec.original, spec.zero),
    }
  }
  if (rebuilt.kind !== 'regression' || !rebuilt.figure)
    throw Error('Could not verify the saved fit.')
  const plan = rebuilt.plan,
    binary = plan.event !== undefined,
    zero = binary ? 1 : 0
  const input = regressionInput(table, plan)
  const { selected, values, n } = input
  const original = interval(rebuilt.figure.intervals[0], n)
  checkDirection(proposals, original, zero)
  const results = regressions(table, selected, values, original, binary, proposals)
  let conclusion = conclude(results, original, zero)
  let cohorts
  if (validation && plan.external) {
    // This explores the association anew. Never update the frozen prediction or its scores.
    const other = validationInput(table, validation, input, 'Validation')
    const fields = selected.map((c) => ({
      ...c,
      index: validation.columns.indexOf(c.name),
    }))
    const baseline = fit(other.values[0], other.values.slice(1), binary)
    const repeats = regressions(
      validation,
      fields,
      other.values,
      baseline,
      binary,
      proposals,
      regressionFields(profile(table, 'common')),
    )
    cohorts = { baseline, input: plan.external, idsChecked: other.idsChecked }
    const shared: string[] = []
    for (const [i, result] of results.entries()) {
      const second = repeats[i]
      for (const check of result.checks) {
        const match = second.checks.find((c) => c.label === check.label)
        if (
          match &&
          reversed(check, original, result.proposal, zero) &&
          reversed(match, baseline, result.proposal, zero)
        )
          shared.push(check.label + ' (PMID ' + result.proposal.pmid + ')')
      }
      result.checks = [
        ...result.checks.map((c) => ({ ...c, label: 'Training · ' + c.label })),
        ...second.checks.map((c) => ({
          ...c,
          label: 'Validation · ' + c.label,
        })),
      ]
    }
    conclusion =
      'Training cohort — ' +
      conclusion +
      ' Validation cohort — ' +
      conclude(repeats, baseline, zero) +
      ' ' +
      (shared.length
        ? 'The same reversal appeared in both cohorts for ' + shared.join(', ') + '.'
        : 'No reversal was verified in both cohorts for the same check.') +
      ' These exploratory refits leave the original prediction scores unchanged.'
  }
  return {
    ...fingerprints,
    conclusion,
    original,
    results,
    cohorts,
    measure: binary ? 'Odds ratio' : 'Linear coefficient',
    adjustment: selected.slice(2).map((c) => c.name),
    exposure: rebuilt.figure.exposure,
    outcome: rebuilt.figure.outcome,
  }
}

function checkDirection(proposals: Proposal[], original: Fit, zero: number) {
  for (const { published } of proposals) {
    if (
      !Object.values(published).every(Number.isFinite) ||
      !(published.lower < published.estimate && published.estimate < published.upper) ||
      (zero === 1 && published.lower <= 0)
    )
      throw Error('Check the published confidence interval.')
    if (!side(original, zero) || side(original, zero) !== -side(published, zero))
      throw Error('The two intervals no longer indicate opposing directions.')
  }
}

function regressions(
  table: Dataset,
  selected: ReturnType<typeof regressionInput>['selected'],
  values: number[][],
  original: Fit,
  binary: boolean,
  proposals: Proposal[],
  trainingFields?: ReturnType<typeof regressionFields>,
) {
  const n = original.n,
    zero = binary ? 1 : 0
  const cols = profile(table, 'common')
  const fields = regressionFields(cols)
  const [y, x, ...covariates] = values
  // Keep the full-table reference categories and event order for every subset.
  const rows = table.rows.filter((row) => selected.every((c) => !isMissing(row[c.index], 'common')))
  if (rows.length !== n) throw Error('Complete rows could not be reproduced.')
  const all = rows.map((_, i) => i)
  const select = (v: number[], ids: number[]) => ids.map((i) => v[i])
  const refit = (ids: number[], exposure = x, factors = covariates, outcome = y) =>
    fit(
      select(outcome, ids),
      [exposure, ...factors].map((v) => select(v, ids)),
      binary,
    )
  const results: Rerun[] = []
  for (const proposal of proposals) {
    const { published, changes } = proposal
    const checks: Check[] = []
    function attempt(label: string, run: () => Omit<Check, 'label'>) {
      try {
        checks.push({ label, ...run() })
      } catch (e) {
        checks.push({
          label,
          interpretation: e instanceof Error ? e.message : 'Unable to verify this refit.',
        })
      }
    }
    const age = changes.age
    if (age)
      attempt('Ages ' + age.low + '–' + age.high + ' years, inclusive', () => {
        const columns = cols.filter((c) => /^age(?: \(?years\)?)?$/.test(normalized(c.name)))
        if (columns.length !== 1 || columns[0].invalid || columns[0].distinct < 3)
          throw Error('No unambiguous numeric age column. Check age units and eligibility.')
        const column = columns[0].index
        if (column === selected[0].index) throw Error('Cannot select a population by its outcome.')
        const ages = rows.map((r) => measurement(r[column]))
        if (ages.some((v) => v !== null && (!Number.isInteger(v) || v < 0 || v > 120)))
          throw Error('Age must be recorded in completed years for this check.')
        const ids = all.filter(
          (i) => ages[i] !== null && ages[i]! >= age.low && ages[i]! <= age.high,
        )
        if (ids.length === n) throw Error('All original observations are already in this age band.')
        const result = refit(ids)
        const missing = ages.filter((v) => v === null).length
        return {
          fit: result,
          interpretation:
            interpret(original, result, published, zero) +
            ' Assumes age in years. ' +
            missing +
            ' missing ages. A subgroup shift alone cannot establish effect modification.',
        }
      })
    const sex = changes.sex
    if (sex)
      attempt('Participants recorded as ' + sex + ' in the sex column', () => {
        const columns = cols.filter((c) => normalized(c.name) === 'sex')
        if (columns.length !== 1 || selected.slice(0, 2).some((c) => c.index === columns[0].index))
          throw Error('No unique sex field separate from the exposure and outcome.')
        const column = columns[0].index
        const levels = rows.map((r) =>
          isMissing(r[column], 'common') ? '' : r[column].toLowerCase(),
        )
        if (
          !levels.includes('male') ||
          !levels.includes('female') ||
          levels.some((v) => v && v !== 'male' && v !== 'female')
        )
          throw Error(
            'This check needs explicit female and male values. No other coding was inferred.',
          )
        const ids = all.filter((i) => levels[i] === sex)
        const rest = covariates.filter((_, j) => selected[j + 2].index !== column)
        const result = refit(ids, x, rest)
        return {
          fit: result,
          interpretation:
            interpret(original, result, published, zero) +
            (rest.length !== covariates.length
              ? ' The sex term is constant within the subset and was omitted.'
              : '') +
            ' ' +
            levels.filter((v) => !v).length +
            ' missing values. A subgroup shift alone cannot establish effect modification.',
        }
      })
    const adjust = changes.adjust
    if (adjust)
      attempt(adjust.length ? 'Adjust for ' + adjust.join(', ') : 'Remove adjustments', () => {
        const targets = adjust.map((name) => {
          const matched = fields.filter((c) => normalized(c.name) === normalized(name))
          if (
            matched.length !== 1 ||
            selected.slice(0, 2).some((c) => c.index === matched[0].index)
          )
            throw Error('No unique eligible covariate for ' + name + '. No proxy substituted.')
          if (trainingFields) {
            const origin = trainingFields.filter((c) => normalized(c.name) === normalized(name))
            const target = matched[0]
            if (
              origin.length !== 1 ||
              origin[0].name !== target.name ||
              (origin[0].distinct === 2) !== (target.distinct === 2) ||
              (target.distinct === 2 &&
                !target.examples.every((v) => origin[0].examples.includes(v)))
            )
              throw Error(
                'Check the name, measurement scale and levels of ' + name + ' across cohorts.',
              )
          }
          return matched[0]
        })
        if (targets.length > 4 || new Set(targets).size !== targets.length)
          throw Error('The adjustment set is ambiguous or too large.')
        const ids = all.filter((i) => targets.every((c) => !isMissing(rows[i][c.index], 'common')))
        const factors = targets.map((c) =>
          rows.map((r) => (c.distinct === 2 ? c.examples.indexOf(r[c.index]) : Number(r[c.index]))),
        )
        const control = ids.length === n ? original : refit(ids)
        const result = refit(ids, x, factors)
        return {
          fit: result,
          control,
          interpretation:
            interpret(control, result, published, zero) +
            ' Both models use the same ' +
            ids.length +
            ' rows. ' +
            (n - ids.length) +
            ' additional rows excluded. Check the timing and causal role of each covariate.',
        }
      })
    const threshold = changes.threshold
    if (threshold)
      attempt(
        'Exposure ' +
          (threshold.inclusive ? '≥' : '>') +
          ' ' +
          threshold.value +
          ' ' +
          threshold.unit +
          ' vs remaining observations',
        () => {
          if (selected[1].levels) throw Error('The saved exposure is already categorical.')
          const indicator = x.map((v) =>
            Number(threshold.inclusive ? v >= threshold.value : v > threshold.value),
          )
          const high = indicator.filter(Boolean).length
          if (Math.min(high, n - high) < 5)
            throw Error('Too few observations on one side of the threshold.')
          const result = refit(all, indicator)
          return {
            fit: result,
            interpretation:
              interpret(original, result, published, zero) +
              ' This contrasts two groups instead of estimating a slope. Magnitudes are not comparable.',
          }
        },
      )
    for (const key of ['exposureScale', 'outcomeScale'] as const) {
      const scale = changes[key]
      if (!scale) continue
      const exposure = key === 'exposureScale'
      attempt(
        (exposure ? 'Exposure' : 'Outcome') + ' from ' + scale.original + ' to ' + scale.target,
        () => {
          if ((exposure && selected[1].levels) || (!exposure && binary) || !(scale.factor > 0))
            throw Error('Cannot convert this categorical contrast.')
          const factor = scale.factor
          const converted = (exposure ? x : y).map((v) => v * factor)
          const result = exposure ? refit(all, converted) : refit(all, x, covariates, converted)
          const multiplier = exposure ? 1 / factor : factor
          for (const field of ['estimate', 'lower', 'upper'] as const) {
            const expected = binary
              ? Math.pow(original[field], multiplier)
              : original[field] * multiplier
            if (
              !Number.isFinite(expected) ||
              Math.abs(result[field] - expected) > 1e-7 * Math.max(1, Math.abs(expected))
            )
              throw Error('The scale identity failed. Check units and numerical precision.')
          }
          return {
            fit: result,
            interpretation:
              'Verified by refitting and by scale conversion. A positive unit change affects magnitude and cannot reverse direction.',
          }
        },
      )
    }
    results.push({ proposal, checks })
  }
  return results
}

function reversed(c: Check, original: Fit, proposal: Proposal, zero: number) {
  const before = c.control ?? original
  return (
    c.fit &&
    !original.caution &&
    !before.caution &&
    !c.fit.caution &&
    side(c.fit, zero) === side(proposal.published, zero) &&
    side(before, zero) === -side(proposal.published, zero) &&
    side(original, zero) === side(before, zero)
  )
}
function conclude(results: Rerun[], original: Fit, zero: number) {
  const reversals = results.flatMap(({ proposal, checks }) =>
    checks
      .filter((c) => reversed(c, original, proposal, zero))
      .map((c) => c.label + ' (PMID ' + proposal.pmid + ')'),
  )
  if (original.caution)
    return 'The original proportional hazards checks require review. A constant hazard ratio may be misleading.'
  return reversals.length
    ? 'The following changes reversed the interval direction toward the published finding — ' +
        reversals.join(' · ') +
        '.'
    : 'No completed check demonstrated a reversal toward the published direction against its baseline.'
}

export type Reconciliation = Awaited<ReturnType<typeof reconcile>>
