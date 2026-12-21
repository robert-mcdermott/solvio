import type { Turn } from './api'
import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, reproduce } from './chatReplay.ts'
import { readDataset, type Dataset } from './dataset.ts'
import { expressionExample, initialExpression } from './expression.ts'
import type { Snapshot } from './resultSummary.ts'

export function plotKind(source: Snapshot) {
  if (source.figure) return source.figure.kind
  if (source.run?.settings.kind === 'exploratory') return 'exploration'
  if (source.run?.settings.kind === 'regression') return 'regression'
  if (source.run?.settings.kind === 'table' && source.run.settings.method)
    return source.run.settings.method === 'correlation' ? 'scatter' : 'grouped'
  if (source.chart.title === 'Cohort review' && source.run?.settings.kind === 'cohort')
    return 'cohort'
  if (/^(?:Workflow · )?Baseline by follow-up status(?: \(step [1-4]\))?$/.test(source.chart.title))
    return 'followup'
  if (/^(?:Workflow · )?Group comparison(?: \(step [1-4]\))?$/.test(source.chart.title))
    return 'grouped'
  switch (source.chart.title) {
    case 'AnnData · Paired change':
    case 'AnnData · Donors':
    case 'AnnData · Observations':
    case 'AnnData · Donor medians':
      return 'anndata'
    case 'Variant associations':
      return 'association'
    case 'Protein abundance':
      return 'proteomics'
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
  trajectory: 'trajectory comparison',
  mixed: 'trajectory plot',
  exploration: 'exploratory analysis',
  regression: 'regression plot',
  cohort: 'cohort review',
  anndata: 'AnnData chart',
  association: 'Manhattan and Q–Q plots',
  proteomics: 'protein abundance plot',
  volcano: 'volcano plot',
  forest: 'forest plot',
  survival: 'survival curves',
  scatter: 'scatter plot',
  followup: 'follow-up box plot',
  grouped: 'grouped box plot',
  coverage: 'workflow coverage plot',
  bootstrap: 'bootstrap interval plot',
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
  if (/^(?:mixed[ -]effects?|longitudinal|trajectory|repeated measures?) (?:plot|chart|figure)$/.test(noun)) return 'mixed'
  if (/^(?:exploratory analysis|diagnostic plot|residual plot|data profile|curve diagnostics|group comparison plot)$/.test(noun)) return 'exploration'
  if (/^(?:workflow )?(?:coverage|missingness) (?:plot|chart)$/.test(noun)) return 'coverage'
  if (/^bootstrap (?:interval(?: plot)?|plot|chart)$/.test(noun)) return 'bootstrap'
  if (
    /^(?:manhattan(?: and q[-– ]?q)?|q[-– ]?q|gwas|association) (?:plots?|chart|figure)$/.test(noun)
  )
    return 'association'
  if (/^(?:protein abundance|proteomics|ma) (?:plot|chart|figure)$/.test(noun)) return 'proteomics'
  if (/^(?:table 1|cohort review|visit coverage|baseline characteristics)$/.test(noun))
    return 'cohort'
  if (/^(?:differential (?:gene )?expression )?volcano(?:[ -]?plot| chart)?$/.test(noun))
    return 'volcano'
  if (
    /^(?:kaplan[ –-]meier |km )?(?:survival )?(?:curve[s]?|survival plot)$/.test(noun) ||
    /^(?:cumulative incidence|competing[ -]risks?) (?:plots?|curves?|charts?)$/.test(noun) ||
    /^kaplan[ –-]meier plot$/.test(noun)
  )
    return 'survival'
  if (
    /^(?:anndata|donor|donor coverage|donor counts?|donor medians?|paired change|observation counts?) (?:chart|plot|figure)$/.test(
      noun,
    )
  )
    return 'anndata'
  if (/^(?:regression|coefficient|sensitivity|regression sensitivity|logistic regression|(?:adjusted )?odds[ -]ratios?) (?:plot|chart|figure)$/.test(noun)) return 'regression'
  if (/^forest[ -]?plot$/.test(noun)) return 'forest'
  if (/^group(?:ed)? box[ -]?plot$/.test(noun)) return 'grouped'
  if (/^box[ -]?plot$/.test(noun)) return 'box'
  if (/^(?:(?:follow[ -]?up|baseline|attrition) )?box[ -]?plot$/.test(noun)) return 'followup'
  if (/^scatter[ -]?plot$/.test(noun)) return 'scatter'
  if (/^(?:plot|chart|graph|figure|it)$/.test(noun)) return 'latest'
}

export function savedResults(turns: Turn[], project: string | undefined) {
  return turns.flatMap((turn) => {
    if (
      !turn.id ||
      !turn.plan.savedAnalysis ||
      turn.status !== 'complete' ||
      !turn.attachment?.chart ||
      (turn.project_origin ?? undefined) !== project
    )
      return []
    const source = { ...turn.attachment, chart: turn.attachment.chart }
    return [{ turn, source, kind: plotKind(source) }]
  })
}
export type SavedResult = ReturnType<typeof savedResults>[number]

function matchesMetric(source: Snapshot, question: string) {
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
  return !expected || metric === expected
}

type Recall =
  | (SavedResult & { kind: keyof typeof plotNames; index?: number })
  | { choices: string[]; query: string }

export function recallSource(
  turns: Turn[],
  project: string | undefined,
  question: string,
  selected?: string,
): Recall | undefined {
  const target = question
    .trim()
    .match(
      /^(?:(?:can|could|would) you )?(?:please )?(?:show|find|locate|highlight|select)(?: me)? ([a-z0-9][a-z0-9_.-]{0,79}) (?:on|in) (?:the |my |this |that )?(volcano|ma|protein abundance|manhattan|q[-– ]?q) plot(?: again)?[.!?]?$/i,
    )
  // Restrict local answers to saved numerical comparisons. Biological
  // interpretation, new thresholds and requests for papers still go to chat.
  const lookup = question
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/[.!?]$/, '')
    .match(
      /^(?:(?:was|is) protein ([a-z0-9][a-z0-9_.-]{0,119}) (?:statistically )?(?:significant|higher|lower|differentially abundant)|(?:what (?:is|was) (?:the )?|show (?:me )?(?:the )?)(?:result|results|log2 difference|log₂ difference|effect size|(?:adjusted |bh adjusted |welch )?p[ -]?value) for protein ([a-z0-9][a-z0-9_.-]{0,119}))(?: in (?:the |my )?(?:saved )?(?:analysis|results|ma plot))?$/i,
    )
  const expression = question
    .trim()
    .replace(/\s+/g, ' ')
    .match(
      /^(?:what (?:is|was)|show(?: me)?)(?: the)? (?:log[2₂] ?(?:fold[ -]?change|fc)|(?:raw |adjusted |bh adjusted )?p[ -]?value|results?) for (?:gene|probe|feature) ([a-z0-9][a-z0-9_.-]{0,79}?)(?: (?:on|in) (?:the |my )?(?:saved )?(?:volcano plot|expression results))?[.!?]?$/i,
    )
  const marker = target?.[1] ?? lookup?.[1] ?? lookup?.[2] ?? expression?.[1]
  const kind = target
    ? target[2].toLowerCase() === 'volcano'
      ? 'volcano'
      : /^(manhattan|q)/i.test(target[2])
        ? 'association'
        : 'proteomics'
    : lookup
      ? 'proteomics'
      : expression
        ? 'volcano'
        : plotRequest(question)
  if (!kind) return
  const last = turns.at(-1)
  if (!selected && last?.status !== 'complete') return
  const entries = savedResults(turns, project)
  if (selected && !entries.some(({ turn }) => turn.id === selected)) return
  const matches = entries.flatMap(({ turn, source, kind: actual }) => {
    const box = kind === 'box' && (actual === 'grouped' || actual === 'followup')
    if (!actual || (!box && !(kind==='mixed' && actual==='trajectory') && kind !== 'latest' && kind !== actual)) return []
    if (kind === 'exploration' && source.figure?.kind === 'exploration') {
      const { method } = source.figure
      if (/\b(residual|curve)\b/i.test(question) && method !== 'curve') return []
      if (/\bgroup comparison\b/i.test(question) && method !== 'groups') return []
      if (/\bdata profile\b/i.test(question) && method !== 'profile' && !source.figure.investigation) return []
    }
    if (actual === 'regression') {
      const logistic = source.figure?.kind === 'regression'
        ? !!source.figure.odds
        : source.run?.settings.kind === 'regression' && source.run.settings.plan.event !== undefined
      if (logistic ? /\b(coefficient|sensitivity)\b/i.test(question) : /\b(odds|logistic)\b/i.test(question)) return []
    }
    if(actual==='survival' && kind==='survival'){
      const aj=source.figure?.kind==='survival'?!!source.figure.competing:source.run?.settings.kind==='survival' && !!source.run.settings.plan.competing
      if(aj!==/incidence|competing/i.test(question))return []
    }
    if (actual === 'anndata' && !matchesMetric(source, question)) return []
    return [{ turn, source, kind: actual }]
  })
  if (!matches.length) return
  const active = selected ?? last?.plan.analysisRef ?? last?.id
  const current = matches.find((m) => m.turn.id === active)
  // A named request can refer to a different chart than the one in the composer.
  // Require an explicit choice before switching results.
  if (selected && !current) {
    if (kind === 'latest') return
    return { choices: matches.map((m) => m.turn.id), query: marker ?? '' }
  }
  if (kind === 'latest' && !current) {
    if (
      last?.plan.analysisRef ||
      !plotRequest(last?.question ?? '') ||
      matches.at(-1)?.turn.id !== entries.at(-1)?.turn.id
    )
      return
    return matches.at(-1)
  }
  if (marker) {
    const hits = matches.flatMap((m) => {
      const fig = m.source.figure
      if (fig?.kind !== 'volcano' && fig?.kind !== 'proteomics' && fig?.kind !== 'association')
        return []
      const items =
        fig.kind === 'volcano'
          ? fig.genes
          : fig.kind === 'association'
            ? fig.variants
            : fig.proteins
      const found = items.flatMap((g, i) =>
        g.name.toLowerCase() === marker.toLowerCase() ? [i] : [],
      )
      const index = found.length === 1 ? found[0] : items.findIndex((g) => g.name === marker)
      return index < 0 ? [] : [{ ...m, index }]
    })
    const focused = hits.find((m) => m.turn.id === active)
    if (focused) return focused
    if ((lookup || expression) && current) return { choices: [current.turn.id], query: marker }
    if (!current && hits.length === 1 && ((!lookup && !expression) || matches.length === 1))
      return hits[0]
    return { choices: matches.map((m) => m.turn.id), query: marker }
  }
  if (!current && matches.length > 1) return { choices: matches.map((m) => m.turn.id), query: '' }
  return current ?? matches[0]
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
