import {trajectoryPoint} from './trajectory.ts'
import { exploreTitles, exploreLabels } from './exploration.ts'
import { coveragePoints } from './workflowCoverage.ts'
import { intervalLabels } from './intervalFigure.ts'
import { rowName } from './cohort.ts'
import { plotNames, type SavedResult } from './chartRecall.ts'
import { followupLabels, followupTimes, selectedValue } from './chatFigures.ts'
import type { Snapshot } from './resultSummary.ts'

export function resultDescription({ source, kind }: SavedResult) {
  const f = source.figure
  if (!f) return kind ? 'Summary only · ' + plotNames[kind] : 'Summary'
  switch (f.kind) {
    case 'cohort':
      return 'Cohort review · ' + f.total + ' participants · ' + f.visits.length + ' visits'
    case 'association':
      return (
        'Manhattan and Q–Q plots · ' +
        f.build +
        ' · ' +
        f.variants.length +
        ' shown of ' +
        f.tested +
        ' tests'
      )
    case 'proteomics':
      return (
        'Protein abundance · ' +
        f.proteins.length +
        ' shown of ' +
        f.tested +
        ' tested · ' +
        f.qc.length +
        ' samples'
      )
    case 'volcano':
      return (
        'Volcano plot · ' +
        f.genes.length +
        (f.overview ? ' selectable of ' + f.overview.tested + ' tests · ' : ' genes · ') +
        f.correction +
        ' ≤ ' +
        f.alpha +
        ' · |log₂ FC| ≥ ' +
        f.minimum
      )
    case 'forest':
      return 'Forest plot · ' + f.studies.length + ' studies · ' + f.measure
    case 'survival':
      return (f.competing?'Cumulative incidence · '+f.competing+' · ':'Survival curves · ') + f.curves.length + ' cohorts · ' + f.endpoint
    case 'anndata':
      return [f.metric, f.visits, f.rows.length + ' groups'].filter(Boolean).join(' · ')
    case 'coverage':
      return 'Observed rows · ' + f.series[0].steps.length + ' workflow steps'
    case 'bootstrap':
      return 'Bootstrap interval · ' + f.statistic + ' · ' + f.measure
    case 'grouped':
      return 'Grouped box plot · ' + f.measure + ' by ' + f.groupBy
    case 'followup':
      return 'Follow-up box plot · ' + f.baseline + ' by availability of ' + f.followup
    case 'trajectory': return 'Longitudinal model comparison · '+f.outcome+' by '+f.time
    case 'mixed': return 'Mixed effects · '+f.outcome+' by '+f.time
    case 'exploration':
      return exploreTitles[f.method] + ' · ' + f.n + ' rows'
    case 'regression':
      return (f.odds ? 'Logistic regression · odds ratios · ' : 'Adjusted regression · ') + f.outcome + ' on ' + f.exposure
    case 'scatter':
      return 'Scatter plot · ' + f.pairs.length + ' pairs · ' + f.x + ' vs ' + f.y
  }
}

// Use the chart's own order, including censor times and groups with withheld estimates.
// Never search the original file, model messages or unrelated project artifacts.
function pointLabels({ figure: f, chart }: Snapshot) {
  if (!f) return chart.rows.map((r) => r.label)
  switch (f.kind) {
    case 'cohort':
      return [...f.visits, ...f.balance.map(rowName)]
    case 'proteomics':
      return f.proteins.map((p) => p.name)
    case 'association':
      return f.variants.map((v) => v.name)
    case 'volcano':
      return f.genes.map((g) => g.name)
    case 'forest':
      return f.studies.map((s) => s.study)
    case 'anndata':
      return f.rows.map((r) => r.label)
    case 'survival':
      return followupTimes(f).map((t) => t + ' ' + f.unit)
    case 'bootstrap':
      return intervalLabels(f)
    case 'coverage':
      return coveragePoints(f).map((p) => p.label)
    case 'grouped':
      return f.groups.map((g) => g.value ?? 'Missing label')
    case 'followup':
      return followupLabels
    case 'trajectory': return Array.from({length:f.groups.length*11},(_,i)=>trajectoryPoint(f,i).label)
    case 'mixed': return f.arms.flatMap(g=>f.times.map(t=>g.name+' · '+f.time+' '+t))
    case 'exploration': return exploreLabels(f)
    case 'regression':
      return f.intervals.map((i) => i.label)
    case 'scatter':
      return f.pairs.map((_, i) => 'Point ' + (i + 1))
  }
}

export function searchResults(
  entries: SavedResult[],
  query: string,
  choices?: string[],
  exactLabel = false,
) {
  const q = query.trim().toLowerCase()
  const numbers = new Map(entries.map(({ turn }, i) => [turn.id, i + 1]))
  return entries
    .flatMap((entry) => {
      const { turn, source } = entry
      if (choices && !choices.includes(turn.id)) return []
      const description = resultDescription(entry)
      const number = numbers.get(turn.id)!
      const parent = turn.plan.replayOf && numbers.get(turn.plan.replayOf)
      const heading = [
        'Result ' + number,
        source.chart.title,
        source.chart.axis,
        description,
        source.text,
        source.figure?.kind === 'survival' ? source.figure.curves.map((c) => c.name).join(' ') : '',
        source.chart.synthetic ? 'synthetic' : '',
        parent ? 'revision of ' + parent : '',
      ]
        .join(' ')
        .toLowerCase()
      const hits = q
        ? pointLabels(source).flatMap((label, index) => {
            const key = label.toLowerCase()
            return key.includes(q) ? [{ index, label, exact: key === q }] : []
          })
        : []
      if (!hits.length && !heading.includes(q)) return []
      const exact = hits.filter((h) => h.exact)
      if (exactLabel) {
        const hit = exact.length === 1 ? exact[0] : exact.find((h) => h.label === query)
        if (!hit || !source.figure) return []
        return [
          {
            entry,
            description,
            number,
            parent,
            point: selectedValue(source.chart, source.figure, hit.index),
            count: 1,
          },
        ]
      }
      const match = exact.length === 1 ? exact[0] : hits.length === 1 ? hits[0] : undefined
      const point = match ? selectedValue(source.chart, source.figure, match.index) : undefined
      return [{ entry, description, number, parent, point, count: hits.length }]
    })
    .reverse()
}
