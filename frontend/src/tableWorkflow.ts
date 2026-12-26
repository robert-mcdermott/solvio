import { privateColumn } from './tableGuide.ts'
import type { TableManifest } from './tableManifest.ts'
import { checkNotes, type CheckScope, type Diagnostic } from './adaptiveAnalysis.ts'
import { calculate, checkPlan, modelPlan, paired, type Field, type Plan } from './dataPlans.ts'
import { profile } from './descriptive.ts'
import { sharedObservations } from './workflowSensitivity.ts'
import type { Dataset } from './dataset.ts'
import { tableSummary, isSample, type Snapshot } from './resultSummary.ts'
import { tableFigure } from './chatFigures.ts'

export type WorkflowPlan = { steps: Plan[]; focus: number }
export type WorkflowDraft = {
  question: string
  source: string
  plan: WorkflowPlan
  manifest?: TableManifest
  completed?: { results: WorkflowResults; checks: Diagnostic[] }
}
export const exampleQuestion =
  'Summarize Week 8 fatigue, compare Week 8 fatigue by Site, and plot Week 8 fatigue versus Baseline fatigue. Treat NA as missing.'

// Route only to review. Sending the selected schema is a separate action.
export function suggestsWorkflow(text: string) {
  const clauses = text.toLowerCase().split(/\band\b|\bthen\b|[;,]|\.\s/)
  return (
    clauses.filter((c) =>
      /\b(?:summari[sz]e|summary|compare|comparison|count|counts|scatter|plot|correlate|correlation)\b/.test(
        c,
      ),
    ).length >= 2
  )
}

export function directStep(clause: string, fields: Field[], allowGroupCodes = false) {
  const key = (s: string) => s.toLowerCase().trim().replace(/[_\s]+/g, ' ')
  const resolve = (name: string) => {
    const matches = fields.filter((f) => key(f.label) === key(name))
    if (matches.length === 1 && !privateColumn(matches[0].label)) return matches[0]
  }
  const single = /^(summari[sz]e|count) (.+)$/i.exec(clause)
  const group = allowGroupCodes
    ? /^(?:compare|plot|box ?plot of) (.+?) by (.+)$/i.exec(clause)
    : /^compare (.+?) by (.+)$/i.exec(clause)
  const plot = /^plot (.+?) (?:versus|vs|against) (.+)$/i.exec(clause)
  const pair = /^correlate (.+?) (?:with|and) (.+)$/i.exec(clause)
  const match = single || group || plot || pair
  if (!match) return
  const x = resolve(single || plot ? match[2] : match[1])
  const y = single ? null : resolve(plot ? match[1] : match[2])
  if (!x || y === undefined) return
  if (group && y?.kind !== 'label' && !(allowGroupCodes && y?.kind === 'number')) return
  const operation = single
    ? /^count$/i.test(single[1]) ? 'counts' : 'summary'
    : group ? 'groups' : 'scatter'
  return { operation, x: x.id, y: y?.id ?? null, missing: 'common' }
}

// All clauses must match. Never drop an unrecognized restriction or step.
export function directWorkflow(
  question: string,
  fields: Field[],
  allowGroupCodes = false,
): WorkflowDraft | undefined {
  if (question.length > 2000 || /[<>=]/.test(question)) return
  const clauses = question
    .trim()
    .replace(/[.?!]$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
    .replace(/^(?:using|from|in) (?:my|our|the|this) (?:attached |uploaded )?(?:csv|tsv|table|dataset|data|spreadsheet),? /i, '')
    .replace(/ (?:in|from|using) (?:my|our|this|the) (?:csv|tsv|table|dataset|spreadsheet|data)$/i, '')
    .split(/\s*[,;]\s*|\s+(?:and then|then|and)\s+(?=summari[sz]e |count |compare |plot |correlate )/i)
  if (clauses.length < 2 || clauses.length > 4) return
  const steps = []
  let explicitPlot = -1
  for (const part of clauses) {
    const clause = part.replace(/^(?:and then|then|and)\s+/i, '')
    const step = directStep(clause, fields, allowGroupCodes)
    if (!step) return
    if (/^(?:plot |box ?plot of )/i.test(clause) && explicitPlot === -1) explicitPlot = steps.length
    steps.push(step)
  }
  try {
    const plan = modelWorkflow({ steps }, fields)
    if (explicitPlot >= 0) plan.focus = explicitPlot
    return { question, source: 'Matched columns in this browser', plan }
  } catch {
    return
  }
}

export function blankStep(missing: Plan['missing']): Plan {
  return { operation: 'summary', x: '', y: null, missing, unit: '', yUnit: '' }
}
export function startWorkflow(sample: boolean): WorkflowDraft {
  const base = blankStep(sample ? 'common' : 'blank')
  const outcome = { ...base, x: 'c3' }
  return sample
    ? {
        question: exampleQuestion,
        source: 'Built-in example',
        plan: {
          focus: 2,
          steps: [
            outcome,
            { ...outcome, operation: 'groups', y: 'c4' },
            { ...outcome, operation: 'scatter', x: 'c2', y: 'c3' },
          ],
        },
      }
    : { question: '', source: 'Manual plan', plan: { focus: 0, steps: [base, { ...base }] } }
}

function structure(steps: Plan[]) {
  if (steps.length < 2 || steps.length > 4) throw Error('Choose two to four steps.')
  if (steps.some((s) => s.missing !== steps[0].missing))
    throw Error('Use the same missing-value rule throughout.')
}
function duplicate(steps: Plan[], i: number) {
  const p = steps[i]
  return steps.findIndex((s) => s.operation === p.operation && s.x === p.x && s.y === p.y) !== i
}

export function modelWorkflow(raw: unknown, fields: Field[]): WorkflowPlan {
  if (
    !raw ||
    typeof raw !== 'object' ||
    Object.keys(raw).length !== 1 ||
    !('steps' in raw) ||
    !Array.isArray(raw.steps) ||
    raw.steps.length > 4
  )
    throw Error('Invalid workflow proposal.')
  const selected = fields.filter((f) => f.kind !== 'empty')
  const steps = raw.steps.map((item) => modelPlan(item, selected))
  structure(steps)
  if (steps.some((_, i) => duplicate(steps, i))) throw Error('The model repeated a step.')
  return {
    steps,
    focus: Math.max(
      0,
      steps.findIndex((s) => s.operation === 'scatter' || s.operation === 'followup'),
    ),
  }
}

export function workflowIssues(table: Dataset, plan: WorkflowPlan, scope?: CheckScope) {
  const { steps, focus } = plan
  structure(steps)
  if (!Number.isInteger(focus) || focus < 0 || focus >= steps.length)
    throw Error('Choose a valid result to display.')
  const columns = profile(table, steps[0].missing)
  return steps.map((step, i) => {
    if (!paired(step.operation) && step.y !== null) return 'This method uses one column.'
    return (
      (scope
        ? scope.validate(step, steps.slice(0, i), columns)
        : checkPlan(table, step, columns)) ||
      (duplicate(steps, i) ? 'Choose a different calculation for this step.' : '')
    )
  })
}

export function runWorkflow(table: Dataset, plan: WorkflowPlan, scope?: CheckScope) {
  const issues = workflowIssues(table, plan, scope)
  const bad = issues.findIndex(Boolean)
  if (bad >= 0) throw Error('Step ' + (bad + 1) + ' · ' + issues[bad])
  return plan.steps.map((step, i) => {
    try {
      return calculate(table, step)
    } catch (e) {
      throw Error('Step ' + (i + 1) + ' · ' + (e as Error).message)
    }
  })
}
export type WorkflowResults = ReturnType<typeof runWorkflow>
// Match the observed denominator of each report. Missing group labels have their
// own category. For availability comparisons only the baseline must be observed.
export function workflowCoverage(table: Dataset, results: WorkflowResults) {
  const counts = results.map(({ report }) => report.observed)
  const shared = sharedObservations(table, results).length
  const same = counts.every((n) => n === shared)
  const note = same
    ? 'All steps use the same observed rows.'
    : counts.every((n) => n === counts[0])
      ? 'Equal counts cover different rows.'
      : 'Steps use different rows. Compare estimates with care.'
  return [
    'Observed rows',
    ...counts.map((n, i) => 'Step ' + (i + 1) + ' (' + n + '/' + table.rows.length + ')'),
    shared + ' shared across all steps. ' + note,
  ].join(' · ')
}

// Only new descriptive library workflows can explicitly select a numeric group.
// Keep the original strings in plots, tables, exports and comparisons.
export function groupCodeNote(results: WorkflowResults) {
  return results.some(
    ({ report }) =>
      'groups' in report &&
      report.groups.every((g) => g.value === null || /^(?:0|[1-9]\d*)$/.test(g.value)),
  )
    ? [
        'Numeric group codes are labels. Check their definitions and any missing-value codes against the data dictionary.',
      ]
    : []
}

export function workflowSummary(
  table: Dataset,
  results: WorkflowResults,
  focus: number,
  checks: Diagnostic[] = [],
  rowCoverage = false,
  library = false,
): Snapshot {
  const sample = isSample(table)
  const selected = tableSummary(results[focus], sample)
  const plot = results[focus]
  const summaries = results.map((r, i) => {
    if (i === focus) return selected.text
    const report = r.report
    if ('pearson' in report && report.reason)
      return [
        report.column.name + ' vs ' + report.yColumn.name,
        report.observed + ' complete pairs · ' + report.missing + ' excluded',
        report.reason,
      ].join('\n')
    return tableSummary(r, sample).text
  })
  const text = [
    'Descriptive workflow · ' + table.rows.length + ' rows · Chart from step ' + (focus + 1),
    rowCoverage
      ? workflowCoverage(table, results)
      : 'Steps use the original table independently. Denominators can differ.',
    ...('points' in plot && plot.points.length > 3000
      ? ['The chart shows mean X and Y per occupied interval across 40 equal-width X bins. Correlations use every complete pair.']
      : []),
    ...(library ? groupCodeNote(results) : []),
    ...summaries.map((s, i) => 'Step ' + (i + 1) + ' · ' + s),
    ...checkNotes(results, checks),
  ].join('\n\n')
  if (text.length > 4000)
    throw Error('Combined summary exceeds 4,000 characters. Shorten labels or remove a step.')
  return {
    ...selected,
    text,
    chart: {
      ...selected.chart,
      title: 'Workflow · ' + selected.chart.title + ' (step ' + (focus + 1) + ')',
    },
  }
}

export function workflowFigure(results: WorkflowResults, focus: number) {
  const figure = tableFigure(results[focus])
  if (figure?.kind !== 'scatter' || figure.pairs.length <= 3000) return figure
  // Keep ties together and never recompute estimates on the display points.
  const bins = Array.from({ length: 40 }, () => ({ x: 0, y: 0, n: 0 }))
  const xs = figure.pairs.map((p) => p[0])
  const min = Math.min(...xs),
    span = Math.max(...xs) - min
  for (const [x, y] of figure.pairs) {
    const bin = bins[span ? Math.min(39, Math.floor(40 * ((x - min) / span))) : 0]
    bin.x += x
    bin.y += y
    bin.n++
  }
  const pairs = bins.filter((b) => b.n).map((b): [number, number] => [b.x / b.n, b.y / b.n])
  if (pairs.length < 2) return
  return { ...figure, x: 'Bin mean · ' + figure.x, y: 'Bin mean · ' + figure.y, pairs }
}
