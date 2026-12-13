import { describe, matchesReview, projection, verifyRun, type Run, type Spec } from './bootstrap.ts'
import { draftInput, type PythonPlan } from './pythonDraft.ts'
import { schema } from './dataPlans.ts'
import type { Dataset } from './dataset'
import { hash } from './visits.ts'

export type Runtime = { digest: string; version: string; python: string; bytes: number }
export type BrowserReview = { spec: Spec; runtime: Runtime; bootstrap: string }
export async function reviewBrowser(
  table: Dataset,
  plan: PythonPlan,
  unit: string,
  seed: number,
  template: string,
  runtime: Runtime,
): Promise<BrowserReview> {
  const spec = await describe(table, plan, unit, seed, template)
  return { spec, runtime: { ...runtime }, bootstrap: await hash(template) }
}

type Task = {
  table: Dataset
  plan: PythonPlan
  unit: string
  seed: number
  template: string
  runtime: Runtime
  review: BrowserReview
  signal: AbortSignal
  progress: (state: string) => void
}

export async function runBrowser(
  task: Task,
  create = (url: string) => new Worker(url, { type: 'module', credentials: 'omit' }),
) {
  const { table, plan, unit, seed, template, runtime, review, signal, progress } = task
  const { spec, bootstrap } = await reviewBrowser(table, plan, unit, seed, template, runtime)
  const data = projection(draftInput(table, schema(table), plan).data)
  if (
    !matchesReview(spec, review.spec) ||
    review.bootstrap !== bootstrap ||
    review.runtime.digest !== runtime.digest ||
    review.runtime.version !== runtime.version ||
    review.runtime.python !== runtime.python ||
    !/^[0-9a-f]{64}$/.test(runtime.digest) ||
    (await hash(data)) !== spec.sha256
  )
    throw Error('The calculation changed. Review the browser run again.')
  const created = Math.floor(Date.now() / 1000)
  const key = crypto.randomUUID().replaceAll('-', '')
  signal.throwIfAborted()
  progress('Loading browser Python…')
  const worker = create('/assets/python-' + runtime.digest + '/worker.mjs')
  const unavailable =
    'Browser Python could not start. Check the runtime files and WebAssembly support.'
  let timer: ReturnType<typeof setTimeout> | undefined
  let cancel: (() => void) | undefined
  try {
    const result = await new Promise<{ python: string; output: Run['output'] }>(
      (resolve, reject) => {
        let python = ''
        cancel = () => reject(signal.reason)
        signal.addEventListener('abort', cancel, { once: true })
        timer = setTimeout(() => reject(Error('Browser run stopped after 30 seconds.')), 30000)
        worker.onerror = (event) => {
          event.preventDefault()
          reject(Error(unavailable))
        }
        worker.onmessageerror = () => reject(Error('Could not read the browser result.'))
        worker.onmessage = ({ data: message }) => {
          if (signal.aborted) return
          if (!python) {
            if (
              message?.version !== runtime.version ||
              message.bootstrap !== bootstrap ||
              message.python !== runtime.python ||
              !/^3\.\d+\.\d+$/.test(message.python)
            )
              return reject(Error(unavailable))
            python = message.python
            progress('Resampling in this tab…')
            worker.postMessage({ data, operation: spec.selection.operation, seed })
            return
          }
          try {
            if (typeof message?.output !== 'string' || message.output.length > 1024) throw Error()
            const output = JSON.parse(message.output)
            if (Object.keys(output).sort().join(',') !== 'estimate,excluded,included,interval95')
              throw Error()
            resolve({ python, output })
          } catch {
            reject(Error('The worker did not return a valid bootstrap result.'))
          }
        }
      },
    )
    signal.throwIfAborted()
    const run: Run = {
      ...spec,
      key,
      created,
      state: 'completed',
      expires: null,
      table: spec.selection.table,
      pairs: spec.selection.included,
      profile: {
        engine: 'pyodide',
        version: runtime.version,
        profile: runtime.digest,
        mode: 'bootstrap',
        bootstrap,
        python: result.python,
      },
      output: result.output,
    }
    return await verifyRun(table, run, template)
  } finally {
    clearTimeout(timer)
    if (cancel) signal.removeEventListener('abort', cancel)
    worker.terminate()
  }
}
