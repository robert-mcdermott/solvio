import type { TableManifest } from './tableManifest.ts'
import { checkNotes, type Diagnostic } from './adaptiveAnalysis.ts'
import { calculate, checkPlan, modelPlan, paired, type Field, type Plan } from './dataPlans.ts'
import { profile } from './descriptive.ts'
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

export function workflowIssues(table: Dataset, plan: WorkflowPlan) {
  const { steps, focus } = plan
  structure(steps)
  if (!Number.isInteger(focus) || focus < 0 || focus >= steps.length)
    throw Error('Choose a valid result to display.')
  const columns = profile(table, steps[0].missing)
  return steps.map((step, i) => {
    if (!paired(step.operation) && step.y !== null) return 'This method uses one column.'
    return (
      checkPlan(table, step, columns) ||
      (duplicate(steps, i) ? 'Choose a different calculation for this step.' : '')
    )
  })
}

export function runWorkflow(table: Dataset, plan: WorkflowPlan) {
  const issues = workflowIssues(table, plan)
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
export function workflowSummary(
  table: Dataset,
  results: WorkflowResults,
  focus: number,
  checks: Diagnostic[] = [],
): Snapshot {
  const sample = isSample(table)
  const selected = tableSummary(results[focus], sample)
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
    'Steps use the original table independently. Denominators can differ.',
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
  return tableFigure(results[focus])
}
