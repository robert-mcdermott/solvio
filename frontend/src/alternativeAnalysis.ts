import { average, variance } from './expressionStats.ts'
import { boundedMeasurement, isMissing } from './descriptive.ts'
import { readDataset, type Dataset } from './dataset.ts'
import { analyzeExpression, direction, type ExpressionReport, type Filters } from './expression.ts'
import { matchInput, reproduce, sameDerived } from './chatReplay.ts'
import { critical95 } from './studyAnalysis.ts'
import { compareProteins, proteinFigure, type ProteinFigure } from './proteomics.ts'
import { checkSurvival, type SurvivalReport } from './survival.ts'
import type { MixedPlan } from './mixed.ts'
import type { Snapshot } from './resultSummary.ts'

type Molecular = { name: string; effect: number; adjusted: number }
function overlap(before: Molecular[], after: Molecular[], filters: Filters) {
  const later = new Map(after.map((g) => [g.name, g]))
  if (later.size !== before.length || before.some((g) => !later.has(g.name)))
    throw Error('The testable family changed. A like-for-like hit comparison is unavailable.')
  let original = 0,
    alternative = 0,
    same = 0,
    reversed = 0
  for (const g of before) {
    const a = direction(g, filters),
      b = direction(later.get(g.name)!, filters)
    if (a !== 'Other') original++
    if (b !== 'Other') alternative++
    if (a !== 'Other' && b !== 'Other') {
      if (a === b) same++
      else reversed++
    }
  }
  return { tested: before.length, original, alternative, same, reversed }
}

export function expressionAlternative(table: Dataset, report: ExpressionReport, filters: Filters) {
  const p = report.plan
  const method =
    p.method === 'moderated'
      ? 'welch'
      : p.method === 'welch' && report.genes.length >= 10
        ? 'moderated'
        : p.method
  const correction =
    method !== p.method ? p.correction : p.correction === 'BH' ? 'Bonferroni' : 'BH'
  const next = analyzeExpression(table, { ...p, method, correction })
  return overlap(report.genes, next.genes, filters)
}

export function proteinAlternative(table: Dataset, saved: ProteinFigure) {
  const spec = saved.recheck
  if (!spec || table.sha256 !== spec.input)
    throw Error('Choose the unchanged original protein matrix.')
  const original = compareProteins(table, spec.id, spec.groups)
  const again = proteinFigure(original, spec.selected)
  const { recheck: _, ...prior } = saved
  if (!sameDerived(again, prior))
    throw Error('The protein comparison does not reproduce. The original is unchanged.')
  let sample = 0
  const offsets = spec.groups.map((group) =>
    group === '-' ? null : (original.qc[sample++].quartiles?.[1] ?? null),
  )
  if (spec.groups.some((g, i) => g !== '-' && offsets[i] === null))
    throw Error('An empty sample has no median. Check the assay before centering.')
  const rows = table.rows.map((row) =>
    row.map((v, i) => {
      if (offsets[i] === null || isMissing(v, 'common')) return v
      return String(boundedMeasurement(v, 17)! - offsets[i]!)
    }),
  )
  const centered = compareProteins({ ...table, rows }, spec.id, spec.groups)
  return overlap(original.proteins, centered.proteins, { alpha: 0.05, minimum: 0 })
}

// One slope per person gives equal weight to people with different visit counts.
// Only use measured visits within the original contrast window. Require both endpoints.
export function personChanges(t: Dataset, p: MixedPlan, labels: string[], lo: number, hi: number) {
  const series = new Map<string, { group: number; points: [number, number][] }>()
  for (const row of t.rows) {
    const x = boundedMeasurement(row[p.time], 17),
      y = boundedMeasurement(row[p.outcome], 17)
    if (x === null || y === null || x < lo || x > hi) continue
    const id = row[p.subject]
    const person = series.get(id) ?? {
      group: p.group < 0 ? 0 : labels.indexOf(row[p.group]),
      points: [] as [number, number][],
    }
    person.points.push([(x - lo) / (hi - lo), y])
    series.set(id, person)
  }
  const fits = labels.map(() => [] as number[])
  const paired = labels.map(() => [] as number[])
  for (const { group, points } of series.values()) {
    const first = points.find(([x]) => x === 0),
      last = points.find(([x]) => x === 1)
    if (!first || !last) continue
    paired[group].push(last[1] - first[1])
    const x0 = average(points.map((v) => v[0])),
      y0 = average(points.map((v) => v[1]))
    fits[group].push(
      points.reduce((a, [x, y]) => a + (x - x0) * (y - y0), 0) /
        points.reduce((a, [x]) => a + (x - x0) ** 2, 0),
    )
  }
  function summarize(values: number[][]) {
    const groups = values.map((v) => ({ n: v.length, mean: average(v), variance: variance(v) }))
    const v = groups.map((g) => g.variance / g.n)
    const df =
      v.reduce((a, b) => a + b, 0) ** 2 / v.reduce((s, x, i) => s + (x * x) / (groups[i].n - 1), 0)
    return { groups, critical: critical95(df) }
  }
  if (fits.some((v) => v.length < 5 || !variance(v)) || paired.some((v) => !variance(v)))
    throw Error(
      'The endpoint comparison needs at least five participants per group measured at both endpoints and variable changes. Keep the original model provisional.',
    )
  return { slopes: summarize(fits), paired: summarize(paired) }
}

// Delete each participant once, holding the horizon fixed. Tied observations
// with the same status have identical estimates, so evaluate each cell once.
export function restrictedTimes(table: Dataset, report: SurvivalReport) {
  const groups = checkSurvival(table, report.plan)
  const horizon = Math.min(
    ...report.curves.map((c) => c.steps.filter((s) => s.risk >= 10).at(-1)?.time ?? 0),
  )
  if (horizon <= 0)
    throw Error(
      'No common time has ten at risk per group. A restricted-time comparison is unsupported.',
    )
  return groups.map(({ observations }) => {
    const cells = new Map<number, number[]>()
    for (const o of observations) {
      const v = cells.get(o.time) ?? [0, 0, 0]
      v[o.event ? 0 : o.competing ? 1 : 2]++
      cells.set(o.time, v)
    }
    const steps = [...cells].sort(([a], [b]) => a - b)
    const n = observations.length
    function area(end: number, omit?: number, status?: number) {
      let risk = n - Number(omit !== undefined),
        survival = 1,
        incidence = 0,
        total = 0,
        prev = 0
      for (const [t, v] of steps) {
        if (t >= end) break
        total += (t - prev) * (report.plan.competing ? incidence : survival)
        const d = v[0] - Number(t === omit && status === 0),
          c = v[1] - Number(t === omit && status === 1)
        incidence += (survival * d) / risk
        survival *= (risk - d - c) / risk
        risk -= v[0] + v[1] + v[2] - Number(t === omit)
        prev = t
      }
      return total + (end - prev) * (report.plan.competing ? incidence : survival)
    }
    return [horizon / 2, horizon].map((end) => {
      const deleted: number[] = []
      for (const [t, counts] of steps)
        counts.forEach((count, k) => {
          if (count) deleted.push(...Array(count).fill(area(end, t, k)))
        })
      return { estimate: area(end), variance: (variance(deleted) * (n - 1) ** 2) / n }
    })
  })
}

export async function refit(source: File, saved: Snapshot) {
  if (saved.chart.synthetic) throw Error('Select an analysis of your original data.')
  const fig = saved.figure
  if (fig?.kind === 'proteomics' && fig.recheck)
    return {
      input: fig.recheck.input,
      kind: 'proteomics' as const,
      counts: proteinAlternative(await readDataset(source), fig),
    }
  if (!saved.run)
    throw Error(
      'The original settings were not saved. Save the chart with settings before comparing analyses.',
    )
  const table = await matchInput(source, saved.run)
  const rebuilt = await reproduce(table, saved)
  const input = saved.run.input
  if (rebuilt.kind === 'survival' && fig?.kind === 'survival')
    return { input, kind: 'survival' as const, groups: restrictedTimes(table, rebuilt.report) }
  if (rebuilt.kind === 'mixed' && (fig?.kind === 'mixed' || fig?.kind === 'trajectory')) {
    const labels = (fig.kind === 'mixed' ? fig.arms : fig.groups).map((g) => g.name)
    const lo = fig.kind === 'mixed' ? fig.times[0] : Math.max(...fig.groups.map((g) => g.first))
    const hi = fig.kind === 'mixed' ? fig.times.at(-1)! : Math.min(...fig.groups.map((g) => g.last))
    return {
      input,
      kind: 'longitudinal' as const,
      ...personChanges(table, rebuilt.plan, labels, lo, hi),
    }
  }
  if (rebuilt.kind === 'expression' && fig?.kind === 'volcano')
    return {
      input,
      kind: 'volcano' as const,
      counts: expressionAlternative(table, rebuilt.report, rebuilt.filters),
    }
  throw Error('No comparable alternative is available for this analysis.')
}
