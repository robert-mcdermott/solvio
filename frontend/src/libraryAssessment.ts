import type { StudyOption } from './libraryStudy.ts'
import type { Dataset } from './dataset.ts'
import { calculate, planningFields } from './computationalPlan.ts'
import { profile, isMissing } from './descriptive.ts'
import { eventFor, regressionInput } from './regressionPlan.ts'
import { localExploration } from './exploration.ts'
import { index, schema } from './dataPlans.ts'
import type { Settings } from './chatReplay.ts'

export function assessStudy(table: Dataset, option: StudyOption) {
  const file = option.files[0]
  const version = file.versions[0]
  if (option.files.length !== 1 || !table.sha256 || version.sha256 !== table.sha256)
    throw Error('The file could not be verified. Check the library version and ask again.')
  const eligible = planningFields(table)
  const cols = profile(table, 'common')
  const fields = option.fields.map((name, position) => {
    const f = eligible.find((f) => f.label === name)
    if (!f || (f.kind === 'category' && (position !== 0 || option.fields.length > 2)))
      throw Error(
        name +
          ' needs numeric or two-level values with variation. Check missing values, category coding and precision (up to 15 significant digits).',
      )
    return { ...f, col: cols[index(f.id)] }
  })
  const [x, y, ...adjust] = fields
  if (new Set(option.fields).size !== fields.length || adjust.length > 4)
    throw Error('Use one predictor, one outcome and up to four distinct adjustments.')
  if (x.kind === 'category' && y.kind === 'binary')
    throw Error('For a binary outcome choose a numeric or two-level predictor.')
  const complete = table.rows.filter((row) =>
    fields.every((f) => !isMissing(row[f.col.index], 'common')),
  )
  const coverage = complete.length + ' of ' + table.rows.length + ' complete rows'
  const missing = fields
    .filter((f) => f.col.missing)
    .map((f) => f.label + ' missing in ' + f.col.missing)
  const info = [coverage, ...missing]
  for (const f of fields) {
    const levels = new Set(complete.map((row) => row[f.col.index]))
    if (levels.size < (f.kind === 'binary' ? 2 : 3))
      throw Error(
        coverage + '. Insufficient variation in ' + f.label + ' after removing incomplete rows.',
      )
  }
  let settings: Extract<Settings, { kind: 'regression' | 'exploratory' }>
  if (y.kind === 'binary' || adjust.length) {
    const plan = {
      exposure: x.id,
      outcome: y.id,
      adjust: adjust.map((a) => a.id),
      ...(adjust.length ? { investigation: true as const } : {}),
      ...eventFor(y.col),
    }
    if (y.kind === 'binary') {
      if (plan.event === undefined)
        throw Error(
          'Which level of ' +
            y.label +
            ' is the event? Recode it as 1 and the other level as 0 before fitting.',
        )
      const events = complete.filter(
        (row) => row[y.col.index] === y.col.examples[plan.event!],
      ).length
      info.push(
        'Logistic regression',
        events + ' events (' + y.label + ' = ' + y.col.examples[plan.event] + ')',
      )
      if (Math.min(events, complete.length - events) < 10 * (1 + adjust.length))
        info.push('Sparse outcome class. Estimates may be unstable.')
    } else info.push('Adjusted linear regression')
    if (adjust.length) info.push('Compare adjusted and unadjusted estimates on the same rows')
    regressionInput(table, plan)
    settings = { kind: 'regression', plan }
  } else {
    const method = x.kind !== 'continuous' ? 'groups' : 'curve'
    localExploration({ method, names: [y.label, x.label] }, schema(table), table)
    info.push(method === 'groups' ? 'Welch group comparisons' : 'Linear and quadratic fits')
    settings = { kind: 'exploratory', plan: { predictor: x.id, outcome: y.id, method } }
  }
  return { summary: info.join(' · '), settings }
}

export async function fitStudy(table: Dataset, option: StudyOption) {
  const { settings } = assessStudy(table, option)
  const file = option.files[0]
  const { id, number } = file.versions[0]
  const result = await calculate(table, settings)
  if (option.mapping) {
    const method =
      settings.kind === 'exploratory'
        ? settings.plan.method
        : settings.plan.event === undefined
          ? 'linear'
          : 'logistic'
    if (method === 'auto') throw Error('Choose a specific analysis first.')
    result.run.planning = {
      method,
      diagnostics: [],
      action:
        settings.kind === 'regression' && settings.plan.adjust.length ? 'compare' : 'automatic',
    }
  }
  result.run.files = [{ id, number, format: /\.tsv$/i.test(file.name) ? 'tsv' : 'csv' }]
  return result
}
