import type { Dataset } from './dataset'
import { survivalReport, type SurvivalPlan, type SurvivalReport } from './survival.ts'

export function runSurvival(
  table: Dataset,
  plan: SurvivalPlan,
  signal?: AbortSignal,
): Promise<SurvivalReport> {
  if (!plan.risks?.uncertainty || typeof Worker === 'undefined')
    return Promise.resolve(survivalReport(table, plan))
  const worker = new Worker(new URL('./survival.worker.ts', import.meta.url), { type: 'module' })
  let stop: () => void
  return new Promise<SurvivalReport>((resolve, reject) => {
    stop = () => reject(Error('Calculation cancelled.'))
    if (signal?.aborted) return stop()
    signal?.addEventListener('abort', stop)
    worker.onmessage = ({ data }) => (data.error ? reject(Error(data.error)) : resolve(data.report))
    worker.onerror = worker.onmessageerror = () =>
      reject(Error('The browser could not complete the bootstrap.'))
    worker.postMessage({ table, plan })
  }).finally(() => {
    worker.terminate()
    signal?.removeEventListener('abort', stop)
  })
}
