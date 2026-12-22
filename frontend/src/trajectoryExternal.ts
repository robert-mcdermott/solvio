import { siteAudit } from './trajectorySites.ts'
import type { Dataset } from './dataset.ts'
import type { MixedPlan, Person } from './mixed.ts'
import { boundedMeasurement, isMissing } from './descriptive.ts'
import { basis, type Candidate } from './trajectoryFit.ts'
import { critical95 } from './studyAnalysis.ts'

type Group = { name: string; first: number; last: number }
export function externalStudy(
  table: Dataset,
  second: Dataset,
  p: MixedPlan,
  people: Map<string, Person>,
  groups: Group[],
  center: number,
  scale: (t: number) => number,
  fit: Candidate,
) {
  if (second.rows.length > 10000) throw Error('Use at most 10,000 validation rows.')
  if (!second.sha256 || p.external !== second.sha256 || second.sha256 === table.sha256)
    throw Error('Choose a separate validation file with the matching fingerprint.')
  const column = (index: number) => {
    const name = table.columns[index]
    const j = second.columns.indexOf(name)
    if (j < 0) throw Error('Validation table needs the column ' + name + '.')
    return j
  }
  const id = column(p.subject),
    time = column(p.time),
    outcome = column(p.outcome),
    group = p.group < 0 ? -1 : column(p.group)
  const audit = p.site ? siteAudit(table, second, p, people, groups) : undefined
  const clients = new Map<
    string,
    { id: string; arm: number; times: Map<number, number | null>; errors: number[] }
  >()
  const totals = groups.map(() => ({
    participants: 0,
    unscored: 0,
    missing: 0,
    outside: 0,
    observations: 0,
    signed: 0,
    squaredBias: 0,
    absolute: 0,
    squared: 0,
  }))
  const names = new Set([...people.keys()].map((x) => x.trim().toLowerCase()))
  for (const row of second.rows) {
    const key = row[id].trim().toLowerCase()
    const t = boundedMeasurement(row[time], 17)
    const arm = group < 0 ? 0 : groups.findIndex((g) => g.name === row[group])
    if (isMissing(key, 'common') || t === null || Math.abs(t) > 1e8 || arm < 0)
      throw Error('Check validation IDs, time units and group labels against training.')
    if (names.has(key))
      throw Error(
        'Participant IDs overlap. Resolve identity and verify cohort independence before validation.',
      )
    const client = clients.get(key) ?? {
      id: row[id],
      arm,
      times: new Map<number, number | null>(),
      errors: [] as number[],
    }
    if (client.id !== row[id])
      throw Error(
        'Validation IDs that differ only in case are ambiguous. Check participant identity.',
      )
    if (client.arm !== arm || client.times.has(t))
      throw Error('Validation needs one fixed group and one row per participant and time.')
    audit?.row(key, row)
    client.times.set(t, null)
    clients.set(key, client)
    const g = groups[arm],
      a = totals[arm]
    if (isMissing(row[outcome], 'common')) {
      a.missing++
      continue
    }
    const y = boundedMeasurement(row[outcome], 17)
    if (y === null || Math.abs(y) > 1e12)
      throw Error('Use numeric validation outcomes in the same units.')
    client.times.set(t, y)
    if (t < g.first || t > g.last) {
      a.outside++
      continue
    }
    const b = fit.blocks[arm].beta
    const prediction = basis(b.length, scale(t)).reduce((s, x, j) => s + x * b[j], center)
    client.errors.push(prediction - y)
    a.observations++
  }
  for (const [key, { arm, errors, times }] of clients) {
    audit?.person(key, arm, times, errors)
    const a = totals[arm]
    if (!errors.length) {
      a.unscored++
      continue
    }
    const mean = errors.reduce((s, e) => s + e, 0) / errors.length
    a.participants++
    a.signed += mean
    a.squaredBias += mean * mean
    a.absolute += errors.reduce((s, e) => s + Math.abs(e), 0) / errors.length
    a.squared += errors.reduce((s, e) => s + e * e, 0) / errors.length
  }
  if (totals.some((a) => a.participants < 8))
    throw Error(
      'Validation needs at least eight independent participants per training group with observations inside its time range.',
    )
  const external = totals.map((a) => {
    const n = a.participants
    const half =
      critical95(n - 1) * Math.sqrt(Math.max(0, a.squaredBias - a.signed ** 2 / n) / (n * (n - 1)))
    return { ...a, half }
  })
  return { external, transfer: audit?.finish() }
}
export type ExternalStudy = ReturnType<typeof externalStudy>['external']
export function externalNotes(totals: ExternalStudy, groups: Group[], internal: number | null) {
  const fmt = (x: number) => String(+x.toPrecision(5))
  const n = totals.reduce((s, a) => s + a.participants, 0)
  const rmse = Math.sqrt(totals.reduce((s, a) => s + a.squared, 0) / n)
  return [
    'Independent cohort',
    'Frozen model · ' +
      n +
      ' participants · RMSE ' +
      fmt(rmse) +
      (internal !== null
        ? ' versus ' +
          fmt(internal) +
          ' for internal selection. Differences can reflect sampling, visit timing or population shifts.'
        : '.'),
    ...totals.map((a, i) => {
      const n = a.participants,
        bias = a.signed / n
      return (
        groups[i].name +
        ' · ' +
        n +
        ' participants, ' +
        a.observations +
        ' measurements. RMSE ' +
        fmt(Math.sqrt(a.squared / n)) +
        ', mean absolute error ' +
        fmt(a.absolute / n) +
        ', prediction minus observation ' +
        fmt(bias) +
        ' (95% CI ' +
        fmt(bias - a.half) +
        ' to ' +
        fmt(bias + a.half) +
        '). ' +
        (bias > a.half
          ? 'Check systematic overprediction.'
          : bias < -a.half
            ? 'Check systematic underprediction.'
            : 'Average bias is uncertain.') +
        ' Excluded ' +
        a.outside +
        ' outside-range measurements and ' +
        a.missing +
        ' missing outcomes. ' +
        a.unscored +
        ' participants had no eligible observations.'
      )
    }),
    'Training knots, coefficients and group ranges remain fixed. No validation outcome informs selection, imputation or predictions. Participants receive equal weight. Bias intervals condition on the fitted model and use participant means.',
  ]
}
