import type { Dataset } from './dataset.ts'
import type { Recalculated } from './chatReplay.ts'
import type { Check, Fit, Proposal, interpret } from './reconciliation.ts'
import { isMissing, profile } from './descriptive.ts'
import { regressionFields } from './regressionPlan.ts'
import { runMixed, type MixedFigure } from './mixed.ts'
import { survivalReport, type SurvivalReport } from './survival.ts'
import { phInterpretation } from './survivalInference.ts'

function hazard(report: SurvivalReport): Fit {
  const attempt = report.inference?.cox
  const fit = attempt?.result
  if (!fit) throw Error(attempt?.error || 'The Cox model could not be fitted.')
  const term = fit.coefficients[0]
  const tests = [
    fit.ph,
    ...fit.coefficients.map((t) => t.ph),
    ...(fit.km ? [fit.km.global, ...fit.km.individual] : []),
  ]
  return {
    estimate: term.hr,
    lower: term.lower,
    upper: term.upper,
    n: report.curves[0].n,
    diagnostic: phInterpretation(fit),
    caution: tests.some((t) => !t || t.p < 0.05),
  }
}

function slope(figure: MixedFigure): Fit {
  const arm = figure.arms[0]
  const span = figure.times.at(-1)! - figure.times[0]
  const half = 1.959963984540054 * Math.sqrt(arm.v11)
  return {
    estimate: arm.change / span,
    lower: (arm.change - half) / span,
    upper: (arm.change + half) / span,
    n: arm.n,
  }
}

const normalize = (s: string) =>
  s
    .toLowerCase()
    .replace(/[_\s]+/g, ' ')
    .trim()
type TimeResult = Extract<Recalculated, { kind: 'survival' | 'mixed' }>
type Rows = Dataset['rows']

export function timeAnalysis(table: Dataset, result: TimeResult, compare: typeof interpret) {
  const cox = result.kind === 'survival' ? result.report : undefined
  const mixed =
    result.kind === 'mixed' && result.figure.kind === 'mixed' ? result.figure : undefined
  if (!cox && !mixed) throw Error('Use a single linear trajectory or a Cox regression.')
  const subject = result.kind === 'mixed' ? result.plan.subject : result.report.plan.columns.id
  const adjustment = cox?.plan.comparison?.covariates.slice(1) ?? []
  const exposure = cox?.plan.comparison?.covariates[0]
  const zero = cox ? 1 : 0
  const original = cox ? hazard(cox) : slope(mixed!)
  const description = {
    exposure: cox ? table.columns[exposure!] : mixed!.time,
    outcome: cox ? cox.plan.endpoint : mixed!.outcome,
    measure: cox ? 'Cox hazard ratio' : 'Change per unit of ' + mixed!.time,
    adjustment: adjustment.map((j) => table.columns[j]),
  }
  const cols = profile(table, 'common')
  const protectedFields =
    result.kind === 'mixed'
      ? [subject, result.plan.time, result.plan.outcome]
      : [...Object.values(result.report.plan.columns), exposure]
  function refit(rows: Rows, factors = adjustment): Fit {
    if (result.kind === 'survival') {
      const p = result.report.plan
      return hazard(
        survivalReport(
          { ...table, rows },
          { ...p, comparison: { ...p.comparison!, covariates: [exposure!, ...factors] } },
        ),
      )
    }
    const { figure } = runMixed({ ...table, rows }, result.plan)
    if (figure.kind !== 'mixed' || figure.times.join() !== mixed!.times.join())
      throw Error('The subset changes the observed visit schedule.')
    return slope(figure)
  }
  function restrict(column: number, accept: (value: string) => boolean) {
    if (protectedFields.includes(column))
      throw Error('Cannot restrict on the exposure, outcome, ID or follow-up field.')
    const values = new Map<string, string>()
    for (const r of table.rows) {
      const value = isMissing(r[column], 'common') ? '' : normalize(r[column])
      if (values.has(r[subject]) && values.get(r[subject]) !== value)
        throw Error(
          'The selection field varies within participant. Supply a consistent baseline value.',
        )
      values.set(r[subject], value)
    }
    const keep = new Set([...values].filter(([, v]) => v && accept(v)).map(([id]) => id))
    if (keep.size === values.size) throw Error('All participants already meet the restriction.')
    return table.rows.filter((r) => keep.has(r[subject]))
  }
  function run(proposal: Proposal) {
    const checks: Check[] = []
    const { age, sex, adjust, completeVisits } = proposal.changes
    function attempt(label: string, test: () => { fit: Fit; control?: Fit; note: string }) {
      try {
        const { fit, control, note } = test()
        checks.push({
          label,
          fit,
          control,
          interpretation:
            compare(
              original.caution ? original : (control ?? original),
              fit,
              proposal.published,
              zero,
            ) +
            ' ' +
            note,
        })
      } catch (e) {
        checks.push({ label, interpretation: e instanceof Error ? e.message : 'Refit failed.' })
      }
    }
    if (age)
      attempt('Ages ' + age.low + '–' + age.high + ' years, inclusive', () => {
        const matches = cols.filter((c) =>
          /^(?:baseline )?age(?: \(?years\)?)?$/.test(normalize(c.name)),
        )
        if (matches.length !== 1 || matches[0].invalid || matches[0].distinct < 3)
          throw Error('No unique numeric baseline age in years.')
        const rows = restrict(matches[0].index, (v) => {
          if (!Number.isInteger(+v) || +v < 0 || +v > 120) throw Error('Expected completed years.')
          return +v >= age.low && +v <= age.high
        })
        return {
          fit: refit(rows),
          note: 'Assumes baseline age in years. Excludes missing ages and keeps participants intact.',
        }
      })
    if (sex)
      attempt('Participants recorded as ' + sex, () => {
        const fields = cols.filter((c) => normalize(c.name) === 'sex')
        if (fields.length !== 1) throw Error('No unique sex field.')
        const j = fields[0].index
        const rows = restrict(j, (v) => {
          if (!['male', 'female'].includes(v))
            throw Error('Explicit male and female values required.')
          return v === sex
        })
        const remaining = adjustment.filter((k) => k !== j)
        return {
          fit: refit(rows, remaining),
          note:
            'Excludes missing sex. A subgroup shift alone cannot establish effect modification.' +
            (remaining.length !== adjustment.length ? ' Omitted the constant sex term.' : ''),
        }
      })
    if (adjust && cox)
      attempt(adjust.length ? 'Adjust for ' + adjust.join(', ') : 'Remove adjustments', () => {
        const fields = regressionFields(cols)
        const factors = adjust.map((name) => {
          const matches = fields.filter((c) => normalize(c.name) === normalize(name))
          if (
            matches.length !== 1 ||
            matches[0].invalid ||
            protectedFields.includes(matches[0].index)
          )
            throw Error('No unique numeric baseline covariate for ' + name + '.')
          return matches[0].index
        })
        if (factors.length > 4 || new Set(factors).size !== factors.length)
          throw Error('Unsupported adjustment set.')
        const rows = table.rows.filter((r) => factors.every((j) => !isMissing(r[j], 'common')))
        const control = rows.length === table.rows.length ? original : refit(rows)
        return {
          fit: refit(rows, factors),
          control,
          note: 'Both models use the same risk sets and censoring. Verify that all covariates were measured at baseline.',
        }
      })
    if (completeVisits && result.kind === 'mixed')
      attempt('Participants observed at every scheduled visit', () => {
        const counts = new Map<string, number>()
        for (const r of table.rows)
          if (!isMissing(r[result.plan.outcome], 'common'))
            counts.set(r[subject], (counts.get(r[subject]) ?? 0) + 1)
        const rows = table.rows.filter((r) => counts.get(r[subject]) === mixed!.times.length)
        if (rows.length === table.rows.length) throw Error('All participants had complete visits.')
        return {
          fit: refit(rows),
          note: 'Requiring complete follow-up can introduce selection bias.',
        }
      })
    if (!checks.length) throw Error('No supported time-model check for this passage.')
    return { proposal, checks }
  }
  return { description, zero, original, run }
}
