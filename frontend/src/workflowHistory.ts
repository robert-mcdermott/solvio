import type { Artifact } from './artifacts.ts'
import { makeRecord } from './chatReplay.ts'
import { id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isSample } from './resultSummary.ts'
import { workflowIssues, type WorkflowPlan, type WorkflowResults } from './tableWorkflow.ts'

export type WorkflowItem = Omit<Artifact, 'operation'> & {
  operation: 'workflow' | 'survival' | 'expression'
}
export type SavedWorkflow<T = WorkflowRecord> = { project: string; item: WorkflowItem; snapshot: T }
export type ReusedWorkflow = { base: SavedWorkflow; plan: WorkflowPlan }
export type Mapping = Record<string, string>
type Category = { label: string | null; n: number; mean: number | null }
type Estimate = { n: number } & (
  | { operation: 'summary'; mean: number; median: number }
  | { operation: 'scatter'; pearson: number | null; spearman: number | null }
  | { operation: 'groups' | 'counts'; categories: Category[] }
  | { operation: 'followup'; categories: (Category & { total: number })[] }
)
export type WorkflowRecord = {
  schemaVersion: 'solvio.table-workflow.v1'
  plan: WorkflowPlan
  labels: Mapping
  input: string
  output: string
  synthetic: boolean
  rows: number
  estimates: Estimate[]
}

function estimate({ report: r }: WorkflowResults[number]): Estimate {
  const n = r.observed
  if ('pearson' in r) return { operation: 'scatter', n, pearson: r.pearson, spearman: r.spearman }
  if ('groups' in r && r.version === 'solvio-followup-1')
    return {
      operation: 'followup',
      n,
      categories: r.groups.map((g) => ({
        label: g.value,
        n: g.observed,
        total: g.count,
        mean: g.statistics?.mean ?? null,
      })),
    }
  if ('groups' in r)
    return {
      operation: 'groups',
      n,
      categories: r.groups.map((g) => ({
        label: g.value,
        n: g.observed,
        mean: g.statistics?.mean ?? null,
      })),
    }
  if (r.statistics)
    return { operation: 'summary', n, mean: r.statistics.mean, median: r.statistics.median }
  return {
    operation: 'counts',
    n,
    categories: r.distribution.flatMap((d) =>
      d.kind === 'category' ? [{ label: d.value, n: d.count, mean: null }] : [],
    ),
  }
}

// Project saves deliberately omit the source table, unselected labels, point pairs and prompts.
export async function workflowRecord(
  table: Dataset,
  plan: WorkflowPlan,
  results: WorkflowResults,
): Promise<WorkflowRecord> {
  if (!table.sha256) throw Error('Use HTTPS or localhost to save a workflow.')
  const labels: Mapping = {}
  for (const step of plan.steps)
    for (const col of [step.x, step.y]) if (col) labels[col] = table.columns[index(col)]
  const estimates = results.map(estimate)
  if (
    estimates.some(
      (e) => 'categories' in e && e.categories.some((c) => (c.label?.length ?? 0) > 120),
    )
  )
    throw Error('Shorten category labels to 120 characters before saving a workflow.')
  const settings = { kind: 'workflow' as const, plan: { ...plan, focus: 0 } }
  const { output } = await makeRecord({
    input: table.sha256,
    settings,
    report: results.map((r) => r.report),
  })
  return {
    schemaVersion: 'solvio.table-workflow.v1',
    plan,
    labels,
    input: table.sha256,
    output,
    rows: table.rows.length,
    synthetic: isSample(table),
    estimates,
  }
}

export function matchHeaders(saved: { labels: Mapping }, table: Dataset): Mapping {
  return Object.fromEntries(
    Object.entries(saved.labels).map(([key, label]) => {
      const i = table.columns.indexOf(label)
      return [key, i < 0 ? '' : id(i)]
    }),
  )
}

export function validateMapping(
  saved: { labels: Mapping; input: string },
  table: Dataset,
  bindings: Mapping,
) {
  const keys = Object.keys(saved.labels)
  const targets = keys.map((k) => bindings[k])
  if (targets.some((key) => !key || !table.columns[index(key)] || id(index(key)) !== key))
    throw Error('Choose a column for every saved field.')
  if (new Set(targets).size !== keys.length)
    throw Error('Map each saved field to a distinct column.')
  if (
    saved.input === table.sha256 &&
    keys.some((k) => bindings[k] !== k || table.columns[index(k)] !== saved.labels[k])
  )
    throw Error('Use the original column mapping for an identical file.')
}

export function remapWorkflow(
  saved: Pick<WorkflowRecord, 'labels' | 'input' | 'plan'>,
  table: Dataset,
  bindings: Mapping,
): WorkflowPlan {
  validateMapping(saved, table, bindings)
  const plan = {
    focus: saved.plan.focus,
    steps: saved.plan.steps.map((p) => ({ ...p, x: bindings[p.x], y: p.y ? bindings[p.y] : null })),
  }
  const errors = workflowIssues(table, plan)
  const issue = errors.findIndex(Boolean)
  if (issue >= 0) throw Error('Step ' + (issue + 1) + ' · ' + errors[issue])
  return plan
}

export async function verifyRepeat(previous: WorkflowRecord, current: WorkflowRecord) {
  if (previous.input !== current.input) return false
  const digest = (snapshot: WorkflowRecord) =>
    makeRecord({
      input: snapshot.input,
      settings: { kind: 'workflow', plan: { ...snapshot.plan, focus: 0 } },
      report: {
        labels: snapshot.labels,
        estimates: snapshot.estimates,
        rows: snapshot.rows,
        synthetic: snapshot.synthetic,
      },
    })
  if (
    previous.output !== current.output ||
    (await digest(previous)).output !== (await digest(current)).output
  )
    throw Error(
      'The same file produced different results. Check the saved workflow and software version before using it.',
    )
  return true
}

type Cell = { metric: string; value: number | null }
export function measures(result: Estimate, rows: number): Cell[] {
  const common = [
    { metric: result.operation === 'scatter' ? 'Complete pairs' : 'Observed', value: result.n },
    { metric: 'Missing', value: rows - result.n },
  ]
  if (result.operation === 'scatter')
    return [
      ...common,
      { metric: 'Pearson r', value: result.pearson },
      { metric: 'Spearman ρ', value: result.spearman },
    ]
  if (result.operation === 'summary')
    return [
      ...common,
      { metric: 'Mean', value: result.mean },
      { metric: 'Median', value: result.median },
    ]
  if (result.operation === 'followup') {
    const [recorded, missing] = result.categories
    return [
      { metric: 'Follow-up missing (%)', value: (100 * missing.total) / rows },
      ...result.categories.flatMap((g) => [
        { metric: g.label + ' · rows', value: g.total },
        { metric: g.label + ' · baseline n', value: g.n },
        { metric: g.label + ' · baseline mean', value: g.mean },
      ]),
      {
        metric: 'Mean difference (missing minus recorded)',
        value:
          missing.mean === null || recorded.mean === null ? null : missing.mean - recorded.mean,
      },
    ]
  }
  return [
    ...common,
    ...result.categories.flatMap((c) => {
      const name = c.label === null ? 'Missing group' : JSON.stringify(c.label)
      const count = { metric: name + ' · n', value: c.n }
      return result.operation === 'groups'
        ? [count, { metric: name + ' · mean', value: c.mean }]
        : [count]
    }),
  ]
}

export function compareMeasures(current: WorkflowRecord, i: number, prior?: WorkflowRecord) {
  const series = (s: WorkflowRecord) =>
    new Map(measures(s.estimates[i], s.rows).map((c) => [c.metric, c.value]))
  const after = series(current),
    before = prior ? series(prior) : new Map<string, number | null>()
  return [...new Set([...after.keys(), ...before.keys()])].map((metric) => ({
    metric,
    current: after.get(metric),
    previous: before.get(metric),
  }))
}
