import { modelNotes } from './competingModels.ts'
import { phInterpretation } from './survivalInference.ts'
import { followupStats } from './comparison.ts'
import type { Attachment, ChartSummary } from './api'
import type { Result } from './replay'
import type { ExpressionReport, Filters, Gene } from './expression'
import { runRecord } from './expression.ts'
import { included, type ForestReport } from './forest.ts'
import { atTime, competingCount, type SurvivalReport } from './survival.ts'

import { parseTable, sampleTable, walkingTable, type Dataset } from './dataset.ts'

const samples = [sampleTable, walkingTable].map((text) => parseTable(text, ','))
export function isSample(table: Dataset) {
  return samples.some(
    (sample) =>
      table.rows.length === sample.rows.length &&
      JSON.stringify(table.columns) === JSON.stringify(sample.columns) &&
      JSON.stringify(table.rows) === JSON.stringify(sample.rows),
  )
}

export type Snapshot = Attachment & { chart: ChartSummary }
type Row = ChartSummary['rows'][number]
const fmt = (value: number | null) =>
  value === null ? 'unavailable' : String(+value.toPrecision(6))
const clean = (s: string) => s.replace(/[\p{Cc}\p{Cf}]/gu, ' ').trim()
export function snapshot(
  title: string,
  axis: string,
  rows: Row[],
  notes: string[],
  synthetic: boolean,
  textLimit = 4000,
): Snapshot {
  if (!rows.length) throw Error('No numeric estimates to bring to chat.')
  if (
    rows.some(
      (r) =>
        !Number.isFinite(r.value) ||
        Math.abs(r.value) > 1e100 ||
        !clean(r.label) ||
        clean(r.label).length > 140,
    ) ||
    axis.length > 180
  )
    throw Error('Review the values and shorten long labels before saving.')
  const chart = {
    title,
    axis: clean(axis),
    synthetic,
    rows: rows.slice(0, 8).map(({ label, value }) => ({ label: clean(label), value })),
  }
  const text = [
    (synthetic ? 'Synthetic example · ' : '') + title,
    ...notes.map(clean),
    chart.axis,
    ...chart.rows.map((r) => r.label + ' = ' + fmt(r.value)),
    ...(rows.length > 8 ? ['Only the first 8 of ' + rows.length + ' estimates shown.'] : []),
  ].join('\n')
  if (text.length > textLimit)
    throw Error(
      'This summary exceeds '+textLimit.toLocaleString('en-US')+' characters. Shorten labels or choose a smaller comparison.',
    )
  return { name: 'analysis.txt', text, chart }
}
export function tableSummary(result: Result, synthetic: boolean) {
  const r = result.report
  const label = r.column.name + (r.column.unit ? ' (' + r.column.unit + ')' : '')
  const notes = [
    label,
    r.observed + ' observed · ' + r.missing + ' missing · missing rule ' + r.missingRule,
  ]
  if ('pearson' in r) {
    if (r.pearson === null || r.spearman === null)
      throw Error(r.reason || 'Correlation unavailable.')
    return snapshot(
      'Correlation',
      'Correlation coefficient',
      [
        { label: 'Pearson r', value: r.pearson },
        { label: 'Spearman ρ', value: r.spearman },
      ],
      [
        label + ' vs ' + r.yColumn.name + ' ' + r.yColumn.unit,
        notes[1],
        r.missingXOnly +
          ' missing X only · ' +
          r.missingYOnly +
          ' missing Y only · ' +
          r.missingBoth +
          ' missing both',
      ],
      synthetic,
    )
  }
  if ('groups' in r) {
    if (r.version === 'solvio-followup-1') {
      const { withValue, withoutValue, difference, percent } = followupStats(r)
      return snapshot(
        'Baseline by follow-up status',
        'Mean ' + label,
        r.groups.flatMap((g) =>
          g.statistics
            ? [{ label: g.value + ' (n=' + g.observed + ')', value: g.statistics.mean }]
            : [],
        ),
        [
          label,
          'Follow-up measurement · ' + r.groupBy.name + ' · missing rule ' + r.missingRule,
          withoutValue.count +
            ' of ' +
            r.input.rows +
            ' rows missing follow-up (' +
            fmt(percent) +
            '%).',
          ...[withValue, withoutValue].map(
            (g) =>
              g.value +
              ' · baseline available ' +
              g.observed +
              '/' +
              g.count +
              ' · median ' +
              fmt(g.statistics?.median ?? null),
          ),
          'Mean baseline difference (missing minus recorded) · ' + fmt(difference),
          'A missing measurement does not establish dropout or explain why follow-up is missing.',
        ],
        synthetic,
      )
    }
    return snapshot(
      'Group comparison',
      'Mean ' + label,
      r.groups.flatMap((g) =>
        g.statistics
          ? [
              {
                label: (g.value ?? 'Missing group') + ' (n=' + g.observed + ')',
                value: g.statistics.mean,
              },
            ]
          : [],
      ),
      [...notes, 'Grouped by ' + r.groupBy.name + '. Groups without observations omitted.'],
      synthetic,
    )
  }
  const stats = r.statistics
  if (stats)
    return snapshot(
      'Numeric summary',
      label,
      ['min', 'q1', 'median', 'mean', 'q3', 'max'].map((k) => ({
        label: k,
        value: stats[k as keyof typeof stats]!,
      })),
      [...notes, 'Sample SD ' + fmt(stats.sampleSD)],
      synthetic,
    )
  return snapshot(
    'Category counts',
    'Rows',
    r.distribution.map((d) => ({
      label: d.kind === 'category' ? d.value : 'Missing',
      value: d.count,
    })),
    notes,
    synthetic,
  )
}
export function expressionSummary(report: ExpressionReport, filters: Filters, selected: Gene) {
  const { genes, plan, synthetic } = report
  const { counts, excluded } = runRecord(report, filters)
  const focus = [selected, ...genes.filter((g) => g !== selected).slice(0, 4)]
  return snapshot(
    'Differential expression',
    'log₂ fold change · ' + plan.contrast + ' vs ' + plan.baseline,
    focus.map((g) => ({ label: g.name, value: g.effect })),
    [
      plan.method === 'import'
        ? 'Imported estimates'
        : (plan.method === 'moderated' ? 'Moderated t' : 'Welch t') +
          ' · normalized log₂ · n=' +
          plan.comparison.length +
          ' vs ' +
          plan.reference.length,
      genes.length +
        ' tests · ' +
        excluded +
        ' excluded · ' +
        plan.correction +
        ' adjusted p ≤ ' +
        filters.alpha +
        ' and |log₂ FC| ≥ ' +
        filters.minimum,
      counts.Higher +
        ' higher · ' +
        counts.Lower +
        ' lower · ' +
        counts.Other +
        ' other. Display filter only.',
      'Originally selected gene first, then leading genes by adjusted p. Raw / adjusted p:',
      ...focus.map((g) => g.name + ' ' + fmt(g.p) + ' / ' + fmt(g.adjusted)),
    ],
    synthetic,
  )
}
export function survivalSummary(report: SurvivalReport, time?: number) {
  const { curves, plan, synthetic, inference } = report
  if (plan.competing) {
    if (time === undefined) throw Error('Choose a time for cumulative incidence.')
    const notes = [
      plan.endpoint + ' from ' + plan.origin + ' · competing event ' + plan.competing.name,
      report.models
        ? 'Aalen–Johansen first-event probabilities with approximate pointwise 95% intervals. Model estimates are reported separately.'
        : 'Aalen–Johansen first-event probabilities, approximate pointwise 95% intervals. Competing events reduce the event-free risk set. No extrapolation or between-group test.',
    ]
    const rows = curves.flatMap((c) => {
      const p = atTime(c, time)
      notes.push(
        c.name +
          ' · n=' +
          c.n +
          ', total target events ' +
          c.events +
          ', competing events ' +
          competingCount(c),
      )
      if (!p.incidence) {
        notes.push('Beyond observed follow-up.')
        return []
      }
      notes.push(
        'At risk ' +
          p.risk +
          ' · target incidence ' +
          fmt(p.incidence.target) +
          (p.lower === null
            ? ' (interval unavailable)'
            : ' (95% CI ' + fmt(p.lower) + ' to ' + fmt(p.upper) + ')') +
          ' · competing incidence ' +
          fmt(p.incidence.other) +
          ' · event-free ' +
          fmt(p.survival),
      )
      return [{ label: c.name, value: 100 * p.incidence.target }]
    })
    if (report.models) notes.push(...modelNotes(report.models, plan, curves, time))
    return snapshot(
      'Cumulative incidence',
      plan.endpoint + ' (%) at ' + time + ' ' + plan.unit,
      rows,
      notes,
      synthetic,
    )
  }
  const notes = [
    plan.endpoint + ' from ' + plan.origin + ' · ' + plan.unit + ' · right censoring',
    ...curves.map(
      (c) =>
        c.name + ' · n=' + c.n + ', events=' + c.events + ', median ' + (c.median ?? 'not reached'),
    ),
  ]
  const model = inference?.cox?.result
  if (model?.km) {
    notes.push(
      phInterpretation(model),
      'Global PH p · elapsed ' +
        fmt(model.ph?.p ?? null) +
        ' · KM ' +
        fmt(model.km.global?.p ?? null),
      ...model.coefficients.map(
        (t, i) =>
          t.name +
          ' · HR ' +
          fmt(t.hr) +
          ' (95% CI ' +
          fmt(t.lower) +
          ' to ' +
          fmt(t.upper) +
          ') · Wald p ' +
          fmt(t.p) +
          ' · PH p elapsed ' +
          fmt(t.ph?.p ?? null) +
          ' · KM ' +
          fmt(model.km!.individual[i]?.p ?? null),
      ),
    )
    notes.push(
      'Cox regression with Efron ties · reference ' + (plan.comparison?.reference || 'none'),
    )
  }
  if (time !== undefined) {
    if (plan.comparison?.kmCheck && inference?.cox?.error)
      notes.push('Cox model unavailable. ' + inference.cox.error)
    if (plan.comparison?.kmCheck && inference?.logRank)
      notes.push(
        'Log-rank · ' +
          (inference.logRank.result
            ? 'p ' + fmt(inference.logRank.result.p)
            : inference.logRank.error),
      )
    const rows = curves.flatMap((c) => {
      const point = atTime(c, time)
      notes.push(
        c.name +
          ' at risk ' +
          point.risk +
          ' · survival ' +
          fmt(point.survival) +
          ' (95% CI ' +
          fmt(point.lower) +
          ' to ' +
          fmt(point.upper) +
          ')',
      )
      return point.survival === null ? [] : [{ label: c.name, value: 100 * point.survival }]
    })
    return snapshot(
      'Kaplan–Meier survival',
      'Survival (%) at ' + time + ' ' + plan.unit,
      rows,
      notes,
      synthetic,
    )
  }
  const rank = inference?.logRank,
    fit = inference?.cox?.result
  if (rank)
    notes.push(
      rank.result
        ? 'Global log-rank χ² ' +
            fmt(rank.result.statistic) +
            ' · df ' +
            rank.result.df +
            ' · p ' +
            fmt(rank.result.p)
        : rank.error,
    )
  if (fit)
    return snapshot(
      'Cox regression',
      'Hazard ratio',
      fit.coefficients.map((c) => ({ label: c.name, value: c.hr })),
      fit.km
        ? notes
        : [
            ...notes,
            'Efron ties · reference ' +
              (plan.comparison?.reference || 'none') +
              ' · global PH check p ' +
              fmt(fit.ph?.p ?? null),
            ...fit.coefficients.map(
              (c) =>
                c.name + ' · 95% CI ' + fmt(c.lower) + ' to ' + fmt(c.upper) + ' · p ' + fmt(c.p),
            ),
          ],
      synthetic,
    )
  if (inference?.cox?.error) notes.push(inference.cox.error)
  return snapshot(
    'Survival comparison',
    'Observed events',
    curves.map((c) => ({ label: c.name, value: c.events })),
    notes,
    synthetic,
  )
}
export function forestSummary(report: ForestReport) {
  const rows = included(report)
  const p = report.plan
  return snapshot(
    'Reported study estimates',
    p.measure + ' ' + p.units,
    rows.map((r) => ({ label: r.study, value: r.values[0] })),
    [
      p.outcome + ' · ' + p.comparison,
      rows.length +
        ' of ' +
        report.studies.length +
        ' included · no pooling · ' +
        p.level +
        '% intervals',
      ...rows.slice(0, 8).map((r) => r.study + ' ' + fmt(r.values[1]) + ' to ' + fmt(r.values[2])),
    ],
    report.synthetic,
  )
}
