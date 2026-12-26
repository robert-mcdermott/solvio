import { trajectoryPoint, type Trajectory } from './trajectory.ts'
import {mixedPoint, type MixedFigure} from './mixed.ts'
import { exploreDetail, exploreLabels, type ExploreFigure } from './exploration.ts'
import { fitSize, intervalText, type RegressionFigure } from './regression.ts'
import type { PathwaySummary } from './expressionPathways.ts'
import { compactVolcano, type Overview } from './volcanoOverview.ts'
import { coveragePoints, type CoverageFigure } from './workflowCoverage.ts'
import { intervalFocus, type IntervalFigure } from './intervalFigure.ts'
import { variantDetail, type AssociationFigure } from './association.ts'
import { proteinDetail, type ProteinFigure } from './proteomics.ts'
import { cohortPoint, type CohortFigure } from './cohort.ts'
import { recorded, absent, type BoxReport, type BoxGroup, type GroupReport } from './comparison.ts'
import type { Result } from './replay.ts'
import { groupDetail, type AnnDataFigure } from './anndataChart.ts'
import type { Attachment, ChartSummary } from './api'
import type { ExpressionReport, Filters, Gene } from './expression'
import { included, type ForestReport, type ForestPlan } from './forest.ts'
import { bandAt } from './curveChecks.ts'
import { adjustedAt, type Adjusted } from './competingModels.ts'
import { atTime, type Curve, type SurvivalReport } from './survival.ts'
import type { Correlation } from './correlation'

type Volcano = Pick<ExpressionReport['plan'], 'contrast' | 'baseline' | 'correction'> &
  Filters & {
    kind: 'volcano'
    overview?: Overview
    pathways?: PathwaySummary
    initial: number
    genes: Pick<Gene, 'name' | 'effect' | 'p' | 'adjusted'>[]
  }
type Forest = Pick<ForestPlan, 'measure' | 'units' | 'level' | 'outcome' | 'comparison'> & {
  kind: 'forest'
  total: number
  studies: { study: string; size: number | null; values: [number, number, number] }[]
}
type HazardTerm = {
  name: string
  estimate: number
  se: number
  hr: number
  lower: number
  upper: number
  p: number
}
type HazardSummary = {
  model: 'cox' | 'gray' | 'target' | 'other'
  terms: HazardTerm[]
  ph?: ({ statistic: number; df: number; p: number } | null)[]
}
type Survival = {
  hazards?: HazardSummary[]
  kind: 'survival'
  competing?: string
  adjusted?: Adjusted
  unit: string
  origin: string
  endpoint: string
  curves: Curve[]
  initial: number
}
type Scatter = { kind: 'scatter'; x: string; y: string; pairs: [number, number][] }
export type FollowupFigure = {
  kind: 'followup'
  baseline: string
  followup: string
  missingRule: GroupReport['missingRule']
  groups: BoxGroup[]
}
export type GroupedFigure = {
  welch?: {means:number[]; sd:number[]; lower:number; upper:number}
  kind: 'grouped'
  measure: string
  groupBy: string
  missingRule: GroupReport['missingRule']
  groups: BoxReport['groups']
}
export const followupLabels = [recorded, absent]
export type ChatFigure =
  | MixedFigure
  | Trajectory
  | AssociationFigure
  | ProteinFigure
  | Volcano
  | Forest
  | Survival
  | Scatter
  | RegressionFigure
  | ExploreFigure
  | AnnDataFigure
  | CoverageFigure
  | IntervalFigure
  | GroupedFigure
  | FollowupFigure
  | CohortFigure
export type Focus = { index: number; label: string; detail: string }

// Project only fields needed for display. No source columns, sample IDs or filenames.
export function volcanoData(
  report: ExpressionReport,
  filters: Filters,
  selected: Gene,
  pathways?: PathwaySummary,
): Volcano {
  const { contrast, baseline, correction } = report.plan
  function view(genes: Gene[]): Volcano {
    return {
      kind: 'volcano',
      ...(pathways ? { pathways } : {}),
      contrast,
      baseline,
      correction,
      alpha: filters.alpha,
      minimum: filters.minimum,
      initial: genes.indexOf(selected),
      genes: genes.map(({ name, effect, p, adjusted }) => ({ name, effect, p, adjusted })),
    }
  }
  if (report.genes.length <= 2000) {
    const full = view(report.genes)
    if (fitsChat(full)) return full
  }
  const { retained, overview } = compactVolcano(report.genes, filters, selected)
  return { ...view(retained), overview }
}
export function forestData(report: ForestReport): Forest {
  const { comparison, outcome, level, units, measure } = report.plan
  return {
    kind: 'forest',
    comparison,
    outcome,
    level,
    units,
    measure,
    total: report.studies.length,
    studies: included(report).map(({ study, values, size }) => ({ study, values, size })),
  }
}
export function survivalData(report: SurvivalReport, initial: number): Survival {
  const { unit, origin, endpoint } = report.plan
  const adjusted = report.models?.gray?.result?.adjusted
  const hazards: HazardSummary[] = []
  for (const model of ['cox', 'gray', 'target', 'other'] as const) {
    const fit = model === 'cox' ? report.inference?.cox?.result : report.models?.[model]?.result
    if (!fit) continue
    const terms = fit.coefficients.map(({ name, estimate, se, hr, lower, upper, p }) =>
      ({ name, estimate, se, hr, lower, upper, p }))
    const ph = 'ph' in fit ? [fit.ph, ...fit.coefficients.map(c => c.ph),
      ...(fit.km ? [fit.km.global, ...fit.km.individual] : [])] : undefined
    hazards.push({ model, terms, ...(ph ? { ph } : {}) })
  }
  return {
    kind: 'survival',
    ...(adjusted ? { adjusted } : {}),
    ...(hazards.length ? { hazards } : {}),
    unit,
    origin,
    endpoint,
    ...(report.plan.competing ? { competing: report.plan.competing.name } : {}),
    curves: report.curves,
    initial,
  }
}
export function scatterData(report: Correlation): Scatter {
  const axis = (a: Correlation['report']['column']) => a.name + (a.unit ? ' (' + a.unit + ')' : '')
  return {
    kind: 'scatter',
    x: axis(report.report.column),
    y: axis(report.report.yColumn),
    pairs: report.points.map((p) => [p.x, p.y]),
  }
}
export function tableFigure(result: Result, effect?:{lower:number;upper:number}|null): Scatter | FollowupFigure | GroupedFigure | undefined {
  if ('points' in result) return scatterData(result)
  const r = result.report
  if (!('groups' in r) || !('groupBy' in r)) return
  const measure = r.column.name + (r.column.unit ? ' (' + r.column.unit + ')' : '')
  const groups = r.groups.map(({ count, observed, statistics: s }) => ({
    count,
    observed,
    statistics: s && { min: s.min, q1: s.q1, median: s.median, q3: s.q3, max: s.max },
  }))
  if (r.version === 'solvio-grouped-1')
    return {
      kind: 'grouped',
      ...(effect ? {welch:{
        means:r.groups.filter(g=>g.value!==null).map(g=>g.statistics!.mean),
        sd:r.groups.filter(g=>g.value!==null).map(g=>g.statistics!.sampleSD!),
        lower:effect.lower,upper:effect.upper
      }}:{}),
      measure,
      groupBy: r.groupBy.name,
      missingRule: r.missingRule,
      groups: groups.map((g, i) => ({ ...g, value: r.groups[i].value })),
    }
  if (r.version === 'solvio-followup-1')
    return {
      kind: 'followup',
      baseline: measure,
      followup: r.groupBy.name,
      missingRule: r.missingRule,
      groups,
    }
}

export function boxReport(data: FollowupFigure | GroupedFigure): BoxReport {
  const paired = data.kind === 'followup'
  return {
    version: paired ? 'solvio-followup-1' : 'solvio-grouped-1',
    missingRule: data.missingRule,
    column: { name: paired ? data.baseline : data.measure, unit: '' },
    groupBy: { name: paired ? data.followup : data.groupBy },
    groups: paired ? data.groups.map((g, i) => ({ ...g, value: followupLabels[i] })) : data.groups,
  }
}

export function boxLabel(data: FollowupFigure | GroupedFigure, i: number) {
  if (data.kind === 'followup') return followupLabels[i]
  const label = data.groups[i].value
  return label === null ? 'Missing label' : '“' + label + '”'
}

export function disclosure(fig: ChatFigure) {
  switch (fig.kind) {
    case 'trajectory': return 'Group labels, time ranges, counts, aggregate model equations, fit statistics and any site summaries. Individual trajectories remain in this tab.'
    case 'mixed': return 'Group labels, visit means and counts, model estimates and grouped cross-products. Small cells can reveal individual measurements. Use public data.'
    case 'exploration': return 'Column and category labels, aggregate measurements and diagnostics. Small groups and ranges may identify individuals.'
    case 'regression':
      if (fig.comparison)
        return 'Stores labels, model estimates, correlations and diagnostics. Small samples and differences between fits may reveal individual values. Use public data.'
      return 'Stores model estimates, variable names and coding, missing counts and diagnostics. Row values and residuals stay in this tab.'
    case 'association':
      return (
        fig.variants.length +
        ' of ' +
        fig.tested +
        ' variants, including IDs, positions, p-values and any mapped allele labels, estimates and sample sizes. Only save public results.'
      )
    case 'proteomics':
      return (
        fig.proteins.length +
        ' of ' +
        fig.tested +
        ' tested protein labels, counts, means, differences and p-values, plus per-sample counts and quartiles in input order. Small groups may identify individuals.'
      )
    case 'cohort':
      return 'Group and variable labels, baseline statistics and visit pattern counts. Small groups, rare patterns and categories may identify individuals.'
    case 'coverage':
      return 'Workflow labels, versions, observed counts and totals. Check for sensitive labels and small groups.'
    case 'bootstrap':
      return 'Measurement label, unit, estimate, interval, counts, missing rule, seed and engine. Small samples can reveal individual values.'
    case 'grouped':
      return 'Measurement and group labels, counts, quartiles and ranges. Small groups and extremes may identify individuals.'
    case 'followup':
      return 'Column labels, missing rule, counts, quartiles and ranges for both groups. Small groups and extremes may identify individuals.'
    case 'anndata':
      return (
        'All ' +
        fig.rows.length +
        ' group labels and counts' +
        (fig.rows.some((r) => r.quartiles) ? ', medians and quartiles' : '') +
        '. Small groups may identify individuals.'
      )
    case 'volcano':
      const extra = fig.pathways
        ? 'Includes pathway names, counts, p-values and library fingerprint. '
        : ''
      if (fig.overview)
        return (
          extra +
          fig.genes.length +
          ' selectable gene labels with exact estimates (leading 128 plus your selection if different). Other tests are grouped into bins. Download the full CSV before saving.'
        )
      return (
        extra +
        'All ' +
        fig.genes.length +
        ' gene labels, fold changes, raw and adjusted p-values and display cutoffs.'
      )
    case 'survival':
      if (fig.hazards) return 'Saves cohort labels, follow-up times, risk sets, event counts, estimates, model terms and diagnostics. Small risk sets may identify individuals.'
      if (fig.competing)
        return 'Stores cohort labels, both event names, times, counts, risk sets and incidence estimates. Small risk sets may identify individuals.'
      return 'Cohort labels, follow-up times, risk sets, event and censor counts, survival estimates and intervals. Small risk sets may identify individuals.'
    case 'forest':
      return (
        fig.studies.length +
        ' included study labels, sample sizes, effects and confidence intervals.'
      )
    case 'scatter':
      return (
        'All ' +
        fig.pairs.length +
        ' X and Y pairs from the figure and axis labels. Pairs may identify individuals even without IDs.'
      )
  }
}
export function fitsChat(fig: ChatFigure) {
  if (
    (fig.kind === 'coverage' && coveragePoints(fig).some((p) => p.measure.length > 400)) ||
    (fig.kind === 'bootstrap' && (!fig.measure.trim() || fig.measure.length > 360)) ||
    (fig.kind === 'grouped' &&
      [fig.measure, fig.groupBy, ...fig.groups.map((g) => g.value)].some(
        (s) => s !== null && (!s.trim() || s.length > 180),
      )) ||
    (fig.kind === 'volcano' && fig.genes.length > 2000) ||
    (fig.kind === 'scatter' && fig.pairs.length > 3000) ||
    (fig.kind === 'survival' && fig.curves.reduce((n, c) => n + c.steps.length, 0) > 1200)
  )
    return false
  return new TextEncoder().encode(JSON.stringify(fig)).length <= 200 * 1024
}
export function followupTimes(fig: Survival) {
  return [
    ...new Set([0, fig.initial, ...fig.curves.flatMap((c) => c.steps.map((s) => s.time))]),
  ].sort((a, b) => a - b)
}
export function initialIndex(fig: ChatFigure) {
  return fig.kind === 'volcano' || fig.kind === 'proteomics' || fig.kind === 'association'
    ? fig.initial
    : fig.kind === 'survival'
      ? followupTimes(fig).indexOf(fig.initial)
      : 0
}
const display = (n: number) => String(+n.toPrecision(6))
const percent = (p: number) => display(p * 100) + '%'

export function selectedValue(
  chart: ChartSummary,
  fig: ChatFigure | undefined,
  index: number,
): Focus {
  if (!fig) {
    const { label, value } = chart.rows[index]
    const limits = chart.bounds?.[index]
    return { index, label, detail: chart.axis + ' = ' + display(value) +
      (limits ? ' (95% CI ' + display(limits[0]) + ' to ' + display(limits[1]) + ')' : '') }
  }
  switch (fig.kind) {
    case 'trajectory': return trajectoryPoint(fig,index)
    case 'mixed': {
      const g=fig.arms[Math.floor(index/fig.times.length)], i=index%fig.times.length
      const v=g.visits[i],p=mixedPoint(fig,g,i)
      return {index,label:g.name+' · '+fig.time+' '+fig.times[i],detail:v.n+'/'+g.n+' observed · mean '+display(v.mean)+' · fitted '+display(p.fit)+' (95% CI '+display(p.lower)+' to '+display(p.upper)+') · '+v.terminal+' past last observation'}
    }
    case 'exploration':
      return { index, label: exploreLabels(fig)[index], detail: exploreDetail(fig, index) }
    case 'regression': {
      const term = fig.intervals[index]
      return {
        index,
        label: term.label,
        detail: fig.pool ? fig.outcome+' · pooled '+(fig.odds?'odds ratio ':'coefficient ')+intervalText(term)+' · n='+fig.n : fig.comparison
          ? fig.exposure + ' for ' + fig.outcome + ' · n=' + fitSize(fig, term.label) +
            ' · ' + (fig.odds ? 'odds ratio ' : 'coefficient ') + intervalText(term)
          : fig.odds
            ? fig.outcome + ' · odds ratio ' + intervalText(term)
            : fig.exposure + ' for ' + fig.outcome + ' · ' + intervalText(term),
      }
    }
    case 'coverage': {
      const { label, detail } = coveragePoints(fig)[index]
      return { index, label, detail }
    }
    case 'bootstrap':
      return intervalFocus(fig, index)
    case 'cohort':
      return cohortPoint(fig, index)
    case 'association':
      return {
        index,
        label: fig.variants[index].name,
        detail: variantDetail(fig, fig.variants[index]),
      }
    case 'proteomics':
      return { index, label: fig.proteins[index].name, detail: proteinDetail(fig.proteins[index]) }
    case 'grouped':
    case 'followup': {
      const baseline = fig.kind === 'followup'
      const { count, observed, statistics: s } = fig.groups[index]
      return {
        index,
        label: boxLabel(fig, index),
        detail:
          (baseline ? fig.baseline : fig.measure) +
          ' · ' +
          observed +
          ' of ' +
          count +
          (baseline ? ' baseline values available' : ' values available') +
          (s
            ? ' · median ' +
              display(s.median) +
              ' · Q1–Q3 ' +
              display(s.q1) +
              ' to ' +
              display(s.q3) +
              ' · range ' +
              display(s.min) +
              ' to ' +
              display(s.max)
            : baseline
              ? ' · no baseline estimate'
              : ' · no estimate'),
      }
    }
    case 'anndata': {
      const row = fig.rows[index]
      return { index, label: row.label, detail: groupDetail(fig, row) }
    }
    case 'volcano': {
      const g = fig.genes[index]
      return {
        index,
        label: g.name,
        detail:
          fig.contrast +
          ' vs ' +
          fig.baseline +
          ' · log₂ fold change ' +
          display(g.effect) +
          ', raw p ' +
          display(g.p) +
          ', ' +
          fig.correction +
          ' adjusted p ' +
          display(g.adjusted),
      }
    }
    case 'forest': {
      const {
        study,
        size,
        values: [v, lo, hi],
      } = fig.studies[index]
      return {
        index,
        label: study,
        detail:
          fig.measure +
          ' ' +
          display(v) +
          (fig.units ? ' ' + fig.units : '') +
          ', ' +
          fig.level +
          '% CI ' +
          display(lo) +
          ' to ' +
          display(hi) +
          (size ? ', n=' + size : ''),
      }
    }
    case 'survival': {
      const time = followupTimes(fig)[index]
      const detail = fig.curves
        .map((c, i) => {
          const point = atTime(c, time)
          if (point.incidence) {
            const a = fig.adjusted
            const limits = a && bandAt(a, time, adjustedAt(a, i, time))
            const reduced = a?.checks?.reduced
            return (
              c.name +
              ' at risk ' +
              point.risk +
              ', cumulative incidence ' +
              percent(point.incidence.target) +
              ', competing incidence (' +
              fig.competing +
              ') ' +
              percent(point.incidence.other) +
              (fig.adjusted
                ? ', standardized target incidence ' + percent(adjustedAt(fig.adjusted, i, time))
                : '') +
              (limits
                ? ', simultaneous 95% band ' + percent(limits[0]) + ' to ' + percent(limits[1])
                : '') +
              (reduced && a
                ? ', cohort-only ' +
                  percent(adjustedAt({ times: a.times, values: reduced }, i, time))
                : '')
            )
          }
          if (point.survival === null) return c.name + ' beyond follow-up'
          return (
            c.name +
            ' at risk ' +
            point.risk +
            ', events ' +
            point.events +
            ', censored ' +
            point.censored +
            ', survival ' +
            percent(point.survival) +
            ' (95% CI ' +
            (point.lower === null
              ? 'unavailable'
              : percent(point.lower) + ' to ' + percent(point.upper!)) +
            ')'
          )
        })
        .join(' · ')
      return { index, label: time + ' ' + fig.unit, detail }
    }
    case 'scatter': {
      const [x, y] = fig.pairs[index]
      return {
        index,
        label: 'Point ' + (index + 1),
        detail: fig.x + ' = ' + x + ', ' + fig.y + ' = ' + y,
      }
    }
  }
}
export function modelSummary({ name, text, chart }: Attachment, selection?: Focus): Attachment {
  return { name, text, chart, selection }
}
