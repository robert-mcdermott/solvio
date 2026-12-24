import type { Runtime } from './browserBootstrap.ts'
import { matchInput, reproduce } from './chatReplay.ts'
import type { Dataset } from './dataset.ts'
import { contributes, sensitivity } from './workflowSensitivity.ts'
import type { Snapshot } from './resultSummary.ts'
import type { WorkflowResults } from './tableWorkflow.ts'
import { hash } from './visits.ts'
import { comparisonInputs, workflowRecipe } from './workflowScript.ts'

export function comparisonPython(
  run: NonNullable<Snapshot['run']>,
  source: string,
  driver: string,
) {
  const plans = comparisonInputs(run)?.map(workflowRecipe)
  const end = source.indexOf('if __name__ == "__main__":')
  if (!plans?.[0] || !plans[1] || end < 0 || !source.includes('PLAN = None')) return
  return (
    source
      .slice(0, end)
      .replace('workflow.py original.csv', 'comparison.py first.csv second.csv')
      .replace('PLAN = None', 'PLANS = ' + JSON.stringify(plans)) +
    driver +
    '\n\nif __name__ == "__main__":\n    main(analyze, PLANS)\n'
  )
}

export function pythonExport(snapshot: Snapshot, source: string) {
  const plan = workflowRecipe(snapshot.run)
  if (plan) return source.replace('PLAN = None', 'PLAN = ' + JSON.stringify(plan))
}

// Check exact membership, not just sample sizes. A missing grouping label is
// retained in its own group, whereas a missing coordinate excludes a pair.
export async function workflowEstimates(table: Dataset, results: WorkflowResults) {
  const shared = new Uint8Array(table.rows.length).fill(1)
  const steps = []
  for (const { report: r } of results) {
    const pair = 'pearson' in r
    const fields = [r.column.name]
    if (pair) fields.push(r.yColumn.name)
    else if ('groups' in r) fields.push(r.groupBy.name)
    const used = Uint8Array.from(table.rows, (row, i) => {
      const valid = contributes(row, r)
      if (!valid) shared[i] = 0
      return Number(valid)
    })
    const base = { fields, observed: r.observed, mask: await hash(used.buffer) }
    if (pair) {
      const { pearson, spearman, missingXOnly, missingYOnly, missingBoth } = r
      steps.push({
        ...base,
        operation: 'scatter',
        pearson,
        spearman,
        missingXOnly,
        missingYOnly,
        missingBoth,
      })
    } else if ('groups' in r) {
      steps.push({
        ...base,
        operation: 'groups',
        groups: r.groups.map((g) => [g.value, g.count, g.observed, g.statistics]),
      })
    } else if (r.method === 'numeric') {
      steps.push({ ...base, operation: 'summary', statistics: r.statistics })
    } else {
      steps.push({
        ...base,
        operation: 'counts',
        counts: r.distribution.flatMap((g) => (g.kind === 'category' ? [[g.value, g.count]] : [])),
      })
    }
  }
  return {
    rows: table.rows.length,
    shared: shared.reduce((n, b) => n + b, 0),
    steps,
    sensitivity: sensitivity(table, results),
  }
}

const estimates = new Set([
  'mean',
  'sampleSD',
  'min',
  'q1',
  'median',
  'q3',
  'max',
  'pearson',
  'spearman',
])
export function matchesWorkflow(expected: unknown, received: unknown, field = ''): boolean {
  if (typeof expected === 'number' && estimates.has(field))
    return (
      typeof received === 'number' &&
      Number.isFinite(received) &&
      Number.isFinite(expected) &&
      Math.abs(expected - received) <=
        1e-9 * Math.max(Math.abs(expected), Math.abs(received)) +
          (field === 'pearson' || field === 'spearman' ? 1e-12 : 0)
    )
  if (!expected || typeof expected !== 'object') return expected === received
  if (
    !received ||
    typeof received !== 'object' ||
    Array.isArray(expected) !== Array.isArray(received) ||
    Object.keys(expected).length !== Object.keys(received).length
  )
    return false
  return Object.entries(expected).every(
    ([key, value]) =>
      Object.hasOwn(received, key) &&
      matchesWorkflow(value, (received as Record<string, unknown>)[key], key),
  )
}

export async function verifyWorkflow(
  snapshot: Snapshot,
  file: File,
  source: string,
  runtime: Runtime,
  signal: AbortSignal,
  start = (url: string) => new Worker(url, { type: 'module', credentials: 'omit' }),
) {
  const run = snapshot.run
  const plan = workflowRecipe(run)
  if (!run || !plan || !/^[0-9a-f]{64}$/.test(runtime.digest))
    throw Error('This workflow is unavailable for Python verification.')
  const table = await matchInput(file, run)
  const calculation = await reproduce(table, snapshot)
  if (calculation.kind !== 'workflow') throw Error('Expected a workflow.')
  const expected = await workflowEstimates(table, calculation.results)
  const bytes = await file.arrayBuffer()
  signal.throwIfAborted()
  const worker = start('/assets/python-' + runtime.digest + '/workflow-worker.mjs')
  const unavailable =
    'Browser Python could not verify this file. Check the runtime or rerun the downloaded script.'
  let timer: ReturnType<typeof setTimeout> | undefined
  let cancel: (() => void) | undefined
  try {
    return await new Promise<typeof expected>((resolve, reject) => {
      cancel = () => reject(signal.reason)
      signal.addEventListener('abort', cancel, { once: true })
      timer = setTimeout(
        () => reject(Error('Python verification stopped after 30 seconds.')),
        30000,
      )
      worker.onerror = (event) => {
        event.preventDefault()
        reject(Error(unavailable))
      }
      worker.onmessageerror = () => reject(Error(unavailable))
      let ready = false
      worker.onmessage = ({ data }) => {
        if (signal.aborted) return
        try {
          if (!ready) {
            if (
              data?.version !== runtime.version ||
              data?.python !== runtime.python ||
              data?.source !== source
            )
              throw Error()
            ready = true
            worker.postMessage({ bytes, plan: JSON.stringify(plan) }, [bytes])
            return
          }
          if (typeof data?.output !== 'string' || data.output.length > 200000) throw Error()
          const actual = JSON.parse(data.output)
          if (!matchesWorkflow(expected, actual))
            return reject(
              Error(
                'Python disagrees with the saved calculation. Check the file, missing values and estimates before using these findings.',
              ),
            )
          resolve(actual)
        } catch {
          reject(Error(unavailable))
        }
      }
    })
  } finally {
    clearTimeout(timer)
    if (cancel) signal.removeEventListener('abort', cancel)
    worker.terminate()
  }
}
