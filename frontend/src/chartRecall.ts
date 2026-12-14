import type { Turn } from './api'
import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, reproduce } from './chatReplay.ts'
import { readDataset, type Dataset } from './dataset.ts'
import { expressionExample, initialExpression } from './expression.ts'
import type { Snapshot } from './resultSummary.ts'

export function plotKind(source: Snapshot) {
  if (source.figure) return source.figure.kind
  switch (source.chart.title) {
    case 'AnnData · Paired change':
    case 'AnnData · Donors':
    case 'AnnData · Observations':
    case 'AnnData · Donor medians':
      return 'anndata'
    case 'Differential expression':
      return 'volcano'
    case 'Reported study estimates':
      return 'forest'
    case 'Kaplan–Meier survival':
      return 'survival'
    case 'Correlation':
      return 'scatter'
    default:
      return source.chart.title.startsWith('Workflow · Correlation (step ') ? 'scatter' : undefined
  }
}

export const plotNames = {
  anndata: 'AnnData chart',
  volcano: 'volcano plot',
  forest: 'forest plot',
  survival: 'survival curves',
  scatter: 'scatter plot',
}

// Match a request to display a result, never a request to change the analysis or write code.
export function plotRequest(text: string) {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:can|could|would|will) you )?(?:please )?/, '')
    .replace(
      /(?: again| please| for me| in (?:this )?chat| here| from (?:these|the) results| for (?:this|these results|this result))*$/,
      '',
    )
  const match = q.match(
    /^(?:show|display|draw|plot|create|generate|make|render|recreate|redraw|reopen|bring back|see)(?: me)? (?:a |an |the |this |that |my |our |same |original |previous |full |interactive )*(.+)$/,
  )
  if (!match) return
  const noun = match[1]
  if (/^(?:differential (?:gene )?expression )?volcano(?:[ -]?plot| chart)?$/.test(noun))
    return 'volcano'
  if (
    /^(?:kaplan[ –-]meier |km )?(?:survival )?(?:curve[s]?|survival plot)$/.test(noun) ||
    /^kaplan[ –-]meier plot$/.test(noun)
  )
    return 'survival'
  if (
    /^(?:anndata|donor|donor coverage|donor counts?|donor medians?|paired change|observation counts?) (?:chart|plot|figure)$/.test(
      noun,
    )
  )
    return 'anndata'
  if (/^forest[ -]?plot$/.test(noun)) return 'forest'
  if (/^scatter[ -]?plot$/.test(noun)) return 'scatter'
  if (/^(?:plot|chart|graph|figure|it)$/.test(noun)) return 'latest'
}

export function recallSource(
  turns: Turn[],
  project: string | undefined,
  question: string,
  selected?: string,
) {
  const kind = plotRequest(question)
  if (!kind) return
  const last = turns.at(-1)
  if (!selected && last?.status !== 'complete') return
  const explicit = selected ?? last?.plan.analysisRef
  const target = explicit
    ? turns.find((t) => t.id === explicit)
    : [...turns].reverse().find((t) => t.plan.savedAnalysis)
  if (
    !target?.plan.savedAnalysis ||
    !target.attachment?.chart ||
    target.status !== 'complete' ||
    (target.project_origin ?? undefined) !== project
  )
    return
  if (!explicit && last !== target && kind === 'latest' && !plotRequest(last?.question ?? ''))
    return
  const source = { ...target.attachment, chart: target.attachment.chart }
  const actual = plotKind(source)
  if (!actual || (kind !== 'latest' && kind !== actual)) return
  if (actual === 'anndata' && kind === 'anndata') {
    const metric =
      source.figure?.kind === 'anndata'
        ? source.figure.metric
        : source.chart.title.slice('AnnData · '.length)
    const expected = /paired change/i.test(question)
      ? 'Paired change'
      : /donor median/i.test(question)
        ? 'Donor medians'
        : /observation count/i.test(question)
          ? 'Observations'
          : /donor (?:count|coverage)/i.test(question)
            ? 'Donors'
            : undefined
    if (expected && metric !== expected) return
  }
  return { turn: target, source, kind: actual }
}

// An older synthetic result may have only five displayed genes. Recompute from the
// bundled inputs and require agreement with the whole saved summary, including the selection.
export async function recoverExample(source: Snapshot) {
  if (source.run || source.figure || !source.chart.synthetic || plotKind(source) !== 'volcano')
    return
  const table = await readDataset(new File([expressionExample], 'synthetic.csv'), true)
  const plan = initialExpression(table)
  const filters = { alpha: 0.05, minimum: 1 }
  const settings = { kind: 'expression' as const, plan, filters, selected: 0 }
  const first = recalculate(table, settings, false)
  if (first.kind !== 'expression') return
  const selected = first.report.genes.findIndex((g) => g.name === source.chart.rows[0]?.label)
  if (selected < 0) return
  settings.selected = selected
  const next = recalculate(table, settings, true)
  const chart = next.snapshot.chart
  if (
    next.snapshot.text !== source.text ||
    chart.axis !== source.chart.axis ||
    chart.rows.length !== source.chart.rows.length ||
    !chart.rows.every(
      ({ label, value }, i) =>
        label === source.chart.rows[i].label &&
        value.toPrecision(10) === source.chart.rows[i].value.toPrecision(10),
    )
  )
    return
  const run = await makeRecord({ settings, input: table.sha256, report: next.report })
  return { ...next.snapshot, figure: next.figure, run }
}

export async function restorePlot(source: Snapshot, table: Dataset) {
  if (!source.run) throw Error('This summary has no replay settings.')
  await reproduce(table, source)
  const { figure } = recalculate(table, source.run.settings, true)
  if (!figure || !fitsChat(figure))
    throw Error(
      'The full chart exceeds the chat limits. Open the analysis from Reproduce analysis to explore it.',
    )
  return { ...source, figure }
}
