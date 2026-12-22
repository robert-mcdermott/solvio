import { siteNotes } from './trajectorySites.ts'
import {
  track,
  basis,
  fitCandidates,
  subjectFit,
  meanAt,
  changeOver,
  modelName,
  parameters,
  reasons,
  type Candidate,
} from './trajectoryFit.ts'
import { imputeTrajectories, pooledNotes } from './trajectoryInference.ts'
import { externalStudy, externalNotes } from './trajectoryExternal.ts'
import { cvSummary, checkNotes, missingVisits, validateParticipants } from './trajectoryChecks.ts'
import { isSample, snapshot } from './resultSummary.ts'
import type { Dataset } from './dataset.ts'
import type { MixedPlan, Person } from './mixed.ts'

export const fmt = (n: number) => String(+n.toPrecision(6))
export type Trajectory = ReturnType<typeof compare>['figure']
export function compare(
  table: Dataset,
  p: MixedPlan,
  people: Map<string, Person>,
  center: number,
  validation?: Dataset,
) {
  if (table.rows.length > 10000)
    throw Error('Use at most 10,000 rows for browser trajectory comparison.')
  if (p.delta !== null) throw Error('A final outcome shift requires a common visit schedule.')
  const ids = [...people.keys()]
  const rows = ids.map((id) => {
    const person = people.get(id)!
    const values = [...person.values]
      .filter((v): v is [number, number] => v[1] !== null)
      .sort((a, b) => a[0] - b[0])
    if (!values.length)
      throw Error(
        'Each participant needs a measured outcome. Review participants with no observations.',
      )
    return { name: person.name, values }
  })
  if (rows.length > 1000) throw Error('Browser model comparison supports up to 1,000 participants.')
  const groups = [...new Set(rows.map((r) => r.name))].sort().map((name) => {
    const members = rows.filter((r) => r.name === name)
    const times = members.flatMap((r) => r.values.map((pair) => pair[0]))
    const repeated = members.filter((r) => r.values.length >= 2).length
    const triples = members.filter((r) => r.values.length >= 3).length
    const distinct = new Set(times).size
    if (repeated < 8 || distinct < 3)
      throw Error(
        'Each group needs at least eight participants with repeat measurements and three distinct times.',
      )
    return {
      name,
      n: members.length,
      observations: times.length,
      distinct,
      repeated,
      triples,
      first: Math.min(...times),
      last: Math.max(...times),
    }
  })
  const start = Math.min(...groups.map((g) => g.first)),
    end = Math.max(...groups.map((g) => g.last))
  const lo = Math.max(...groups.map((g) => g.first)),
    hi = Math.min(...groups.map((g) => g.last))
  if (!(hi > lo)) throw Error('Groups need overlapping observed time ranges to compare change.')
  const scaled = (t: number) => (2 * (t - start)) / (end - start) - 1
  const data = rows.map((r) =>
    track(
      groups.findIndex((g) => g.name === r.name),
      r.values.map(([t, y]) => {
        const x = scaled(t)
        return [1, x, x * x, y - center]
      }),
    ),
  )
  const comparison = fitCandidates(
    data,
    groups.length,
    groups.every((g) => g.distinct >= 4 && g.triples >= 5),
    groups.every((g) => g.triples >= 8),
    p.investigate ? groups.every((g) => g.distinct >= 5 && g.triples >= 8) : undefined,
  )
  const fit = comparison.fits.find((f) => f.id === comparison.selected)!
  const individuals = data.map((t, i) => ({
    id: ids[i],
    arm: t.arm,
    ...subjectFit(t, fit),
    values: rows[i].values,
  }))
  const changes = groups.map((_, j) => changeOver(fit, j, scaled(lo), scaled(hi)))
  const effect = changes.length === 1 ? changes[0].value : changes[1].value - changes[0].value
  const half = 1.959963984540054 * Math.sqrt(changes.reduce((s, c) => s + c.variance, 0))
  const label = groups.length === 1 ? 'Overall' : groups[1].name + ' minus ' + groups[0].name
  const time = table.columns[p.time] + (p.timeUnit?.trim() ? ' (' + p.timeUnit.trim() + ')' : '')
  const outcome =
    table.columns[p.outcome] + (p.outcomeUnit?.trim() ? ' (' + p.outcomeUnit.trim() + ')' : '')
  if (time.length > 64 || outcome.length > 64)
    throw Error('Shorten time or outcome labels including units to 64 characters.')
  const local = rows.map((r, i) => ({ id: ids[i], arm: data[i].arm, values: r.values }))
  const check = p.investigate
    ? {
        folds: validateParticipants(local, groups),
        missing: missingVisits(local, people, groups, fit, !!p.sharedSchedule, scaled),
      }
    : undefined
  if (!!p.external !== !!validation)
    throw Error('Choose the original validation table for the saved analysis.')
  const pooled =
    p.pool && check ? imputeTrajectories(people, groups, center, scaled, fit, check) : undefined
  const { external, transfer } =
    validation && check
      ? externalStudy(table, validation, p, people, groups, center, scaled, fit)
      : {}
  const rate = (b: number[], t: number) =>
    fmt((2 * basis(b.length, scaled(t), true).reduce((s, v, i) => s + v * b[i], 0)) / (end - start))
  const figure = {
    ...(check ? { check } : {}),
    ...(pooled ? { pooled } : {}),
    ...(external ? { external } : {}),
    ...(transfer ? { transfer } : {}),
    kind: 'trajectory' as const,
    groups,
    ...comparison,
    time,
    outcome,
    center,
    omitted: table.rows.length - data.reduce((s, t) => s + t.raw.length, 0),
    effect,
    half,
  }
  const best = Math.min(...comparison.fits.map((f) => f.aic))
  const compact = !!(pooled || external)
  const notes = [
    'Results',
    modelName(fit.id) +
      ' selected. ' +
      label +
      ' change in ' +
      outcome +
      ' from ' +
      time +
      ' ' +
      fmt(lo) +
      ' to ' +
      fmt(hi) +
      ' was ' +
      fmt(effect) +
      ' (conditional 95% CI ' +
      fmt(effect - half) +
      ' to ' +
      fmt(effect + half) +
      ').',
    ...(compact
      ? groups.map(
          (g, i) =>
            g.name +
            ' · ' +
            g.n +
            ' participants, ' +
            g.observations +
            ' measurements. Estimated change ' +
            fmt(changes[i].value) +
            '.',
        )
      : groups.map(
          (g, i) =>
            g.name +
            ' · ' +
            g.n +
            ' participants, ' +
            g.observations +
            ' measurements, ' +
            g.distinct +
            ' distinct times. Estimated change ' +
            fmt(changes[i].value) +
            '. ' +
            (fit.blocks[i].beta.length >= 3
              ? 'Fitted rate of change goes from ' +
                rate(fit.blocks[i].beta, lo) +
                ' to ' +
                rate(fit.blocks[i].beta, hi) +
                ' per time unit over the comparison range.'
              : 'Fitted rate of change ' +
                fmt((2 * fit.blocks[i].beta[1]) / (end - start)) +
                ' per time unit.'),
        )),
    ...(transfer && check
      ? siteNotes(transfer, cvSummary(check.folds).rmse, groups.length === 2)
      : external && check
        ? externalNotes(external, groups, cvSummary(check.folds).rmse)
        : []),
    ...(pooled ? pooledNotes(pooled) : []),
    ...(check ? checkNotes(check, fit, effect, half, !!pooled, compact) : []),
    ...(compact
      ? [
          'Methods',
          'Gaussian maximum likelihood with shared variance components. Prefer fewer parameters within 2 AIC units. Residual SD ' +
            fmt(Math.sqrt(fit.noise)) +
            '. ' +
            figure.omitted +
            ' missing outcomes omitted from primary fit. Assumes independent participants and ignorable missingness and timing.',
          'Spline knots at thirds of the training range. Five folds rotate by sorted participant ID within group. Training repeats scaling and selection. Intervals exclude selection uncertainty.',
        ]
      : [
          'Diagnostics',
          'Residual SD ' +
            fmt(Math.sqrt(fit.noise)) +
            '. Random intercept SD at midpoint ' +
            fmt(Math.sqrt(fit.random.a * fit.noise)) +
            '. ' +
            (fit.random.c
              ? 'Participant slope SD ' +
                fmt((2 * Math.sqrt(fit.random.c * fit.noise)) / (end - start)) +
                ' per time unit. Intercept–slope correlation ' +
                fmt(fit.random.b / Math.sqrt(fit.random.a * fit.random.c)) +
                '.'
              : 'No participant slope in the selected model.'),
          ...comparison.fits.map(
            (f) =>
              modelName(f.id) +
              ' · ' +
              parameters(f) +
              ' parameters · AIC ' +
              fmt(f.aic) +
              ' · Δ ' +
              fmt(f.aic - best),
          ),
          ...comparison.skipped.map(
            (s) => modelName(s.id) + ' withheld. ' + reasons[s.reason] + '.',
          ),
          'Methods',
          ...(check
            ? [
                'Natural cubic splines use interior knots at one and two thirds of the training time span. Five folds are assigned cyclically by sorted participant ID within group. Scaling, fitting and selection repeat inside each training set.',
              ]
            : []),
          'Gaussian maximum likelihood on identical rows, with group-specific time trends and shared variance components. Among fits within 2 AIC units of the minimum, prefer fewer parameters, then lower AIC.' +
            (comparison.fits.length === 1 ? ' Only one eligible model. No ranking possible.' : ''),
          'Times use recorded values. ' +
            figure.omitted +
            ' missing outcomes omitted. A time recorded for one participant does not imply a scheduled visit for others. Assumes ignorable visit timing and missingness, independent participants and constant residual variance.',
          'The contrast uses the overlap of observed ranges. Check support within this span. Pointwise Wald intervals exclude model-selection uncertainty. AIC describes relative fit and cannot establish causality or external predictive accuracy.',
        ]),
  ]
  const summary = snapshot(
    'Longitudinal model comparison',
    outcome + ' · change over common time range',
    [{ label, value: effect }],
    notes,
    isSample(table),
  )
  return { snapshot: summary, figure, report: figure, individuals }
}
export function selectedFit(f: Trajectory): Candidate {
  return f.fits.find((fit) => fit.id === f.selected)!
}
export function trajectoryPoint(f: Trajectory, index: number) {
  const arm = Math.floor(index / 11),
    g = f.groups[arm]
  const start = Math.min(...f.groups.map((v) => v.first)),
    end = Math.max(...f.groups.map((v) => v.last))
  const t = g.first + ((g.last - g.first) * (index % 11)) / 10
  const { mean, half } = meanAt(selectedFit(f), arm, (2 * (t - start)) / (end - start) - 1)
  return {
    index,
    label: g.name + ' · ' + f.time + ' ' + fmt(t),
    detail:
      'Fitted ' +
      f.outcome +
      ' ' +
      fmt(mean + f.center) +
      ' (95% CI ' +
      fmt(mean + f.center - half) +
      ' to ' +
      fmt(mean + f.center + half) +
      ')',
  }
}
