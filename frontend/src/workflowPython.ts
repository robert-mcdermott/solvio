import type { Runtime } from './browserBootstrap.ts'
import { matchInput, reproduce } from './chatReplay.ts'
import type { Dataset } from './dataset.ts'
import { workflowDifferences } from './workflowComparison.ts'
import { contributes, sensitivity } from './workflowSensitivity.ts'
import type { Snapshot } from './resultSummary.ts'
import type { WorkflowResults } from './tableWorkflow.ts'
import { hash } from './visits.ts'
import { comparisonInputs, workflowRecipe } from './workflowScript.ts'

function recipes(run: NonNullable<Snapshot['run']>) {
  const plans = comparisonInputs(run)?.map(workflowRecipe)
  if (!plans?.[0] || !plans[1] || run.settings.kind !== 'workflowComparison') return
  const { aliases, plan } = run.settings
  // Only numeric positions covered by a reviewed rename may differ. Keep
  // researcher-provided header text out of the downloadable script.
  const reviewed: number[][] = []
  for (const [i, first] of plans[0].steps.entries()) {
    const second = plans[1].steps[i]
    if (!second) return
    for (const j of [1, 2] as const) {
      const x = first[j],
        y = second[j]
      if (
        x &&
        y &&
        aliases?.some((a) => a.column === 'c' + (a.file === 'A' ? x : y)) &&
        !reviewed.some(([a, b]) => a === x && b === y)
      )
        reviewed.push([x, y])
    }
  }
  return [
    {
      ...plans[0],
      ...(plan.standardize === 'pooled' ? { standardize: 'pooled' } : {}),
      ...(reviewed.length ? { reviewed } : {}),
    },
    plans[1],
  ]
}

export function comparisonPython(
  run: NonNullable<Snapshot['run']>,
  source: string,
  driver: string,
) {
  const plans = recipes(run)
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
    const base = {
      fields,
      observed: r.observed,
      mask: await hash(used.buffer),
    }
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
  'b_minus_a',
  'leftMean',
  'rightMean',
])
export function matchesWorkflow(
  expected: unknown,
  received: unknown,
  field = '',
  scale = 1,
): boolean {
  if (typeof expected === 'number' && estimates.has(field))
    return (
      typeof received === 'number' &&
      Number.isFinite(received) &&
      Number.isFinite(expected) &&
      Math.abs(expected - received) <=
        1e-9 * Math.max(Math.abs(expected), Math.abs(received)) +
          (field === 'pearson' || field === 'spearman' || field === 'b_minus_a' ? 1e-12 * scale : 0)
    )
  if (!expected || typeof expected !== 'object') return expected === received
  if (
    !received ||
    typeof received !== 'object' ||
    Array.isArray(expected) !== Array.isArray(received) ||
    Object.keys(expected).length !== Object.keys(received).length
  )
    return false
  // Differences between nearly equal means can lose precision on subtraction.
  // A fixed tolerance in the measurement units could mask a reversal at small scales.
  const differenceScale =
    'leftMean' in expected &&
    typeof expected.leftMean === 'number' &&
    'rightMean' in expected &&
    typeof expected.rightMean === 'number'
      ? Math.max(Math.abs(expected.leftMean), Math.abs(expected.rightMean))
      : 1
  return Object.entries(expected).every(
    ([key, value]) =>
      Object.hasOwn(received, key) &&
      matchesWorkflow(value, (received as Record<string, unknown>)[key], key, differenceScale),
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
  return verifyInWorker(expected, [file], plan, source, runtime, signal, start)
}

export async function verifyComparison(
  snapshot: Snapshot,
  files: [File, File],
  source: string,
  driver: string,
  runtime: Runtime,
  signal: AbortSignal,
  start = (url: string) => new Worker(url, { type: 'module', credentials: 'omit' }),
) {
  const run = snapshot.run
  const inputs = run && comparisonInputs(run)
  const plans = run && recipes(run)
  if (!inputs || !plans?.[0] || !plans[1] || !driver || !/^[0-9a-f]{64}$/.test(runtime.digest))
    throw Error('This comparison is unavailable for Python verification.')
  const [a, b] = await Promise.all(inputs.map((part, i) => matchInput(files[i], part)))
  signal.throwIfAborted()
  const calculation = await reproduce(a, snapshot, b)
  if (calculation.kind !== 'workflowComparison') throw Error('Expected a two-file comparison.')
  const expected = {
    a: await workflowEstimates(a, calculation.first),
    b: await workflowEstimates(b, calculation.second),
    changes: workflowDifferences(calculation.first, calculation.second),
    ...(calculation.report.composition ? { composition: calculation.report.composition } : {}),
  }
  return verifyInWorker(expected, files, plans, source, runtime, signal, start, driver)
}

async function verifyInWorker<T>(
  expected: T,
  files: File[],
  plan: unknown,
  source: string,
  runtime: Runtime,
  signal: AbortSignal,
  start: (url: string) => Worker,
  driver?: string,
) {
  signal.throwIfAborted()
  const buffers = await Promise.all(files.map((file) => file.arrayBuffer()))
  signal.throwIfAborted()
  const worker = start(
    '/assets/python-' + runtime.digest + '/workflow-worker.mjs' + (driver ? '?compare=1' : ''),
  )
  const unavailable =
    'Browser Python could not verify ' +
    (driver ? 'both files' : 'this file') +
    '. Check the runtime or rerun the downloaded script.'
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
              data?.source !== source ||
              data?.driver !== driver
            )
              throw Error()
            ready = true
            worker.postMessage(
              {
                bytes: buffers[0],
                second: buffers[1],
                plan: JSON.stringify(plan),
              },
              buffers,
            )
            return
          }
          if (typeof data?.output !== 'string' || data.output.length > (driver ? 500000 : 200000))
            throw Error()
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
