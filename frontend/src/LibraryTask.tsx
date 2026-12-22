import { methodName, storageSnapshot, type StoragePlan, type StorageReport } from './storageSummary'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type Attachment } from './api'
import type { Snapshot } from './resultSummary'
import { verifyInspection, type Inspection } from './anndata'
import { ResultBridge } from './ChatResult'
import { GeneratedAnalysis } from './GeneratedStudy'
import type { GeneratedGoal } from './generatedAnalysis'
import type { Dataset } from './dataset'
import { schema } from './dataPlans'
import { libraryFile, type Entry } from './libraryInput'

type Pin = NonNullable<Attachment['inspection']>
export type FileTask = {
  entry: Entry
  other?: Entry
  question: string
  goal: string
  program?: { table: Dataset; analysis: GeneratedGoal }
  anndata?: boolean
  storage?: StoragePlan
}

export function LibraryTask({
  task,
  back,
  save,
  enabled,
}: {
  task: FileTask
  back: () => void
  save: (s: Snapshot) => Promise<void>
  enabled: boolean
}) {
  const { entry, program, question } = task
  const v = entry.versions[0]
  const pin: Pin = { id: v.id, name: entry.name, number: v.number, sha256: v.sha256 }
  const other = task.other
  const second = other?.versions[0]
  const partner =
    other && second
      ? {
          source: { id: second.id, name: other.name, number: second.number, sha256: second.sha256 },
          size: second.size,
        }
      : undefined
  const fields = useMemo(() => (program ? schema(program.table) : []), [program])
  const alive = useRef(true)
  const [error, fail] = useState('')
  const [pending, wait] = useState(false)
  const [status, update] = useState('Verifying the stored file…')
  useEffect(() => {
    alive.current = true
    const controller = new AbortController()
    let worker: Worker | undefined
    async function inspect() {
      if (program || task.anndata || task.storage) return
      const file = await libraryFile(v, entry.name, controller.signal)
      if (controller.signal.aborted) return
      update('Scanning the file in this browser…')
      worker = new Worker(new URL('./fileScan.worker.ts', import.meta.url), { type: 'module' })
      worker.onerror = () => {
        if (!controller.signal.aborted) fail('The file reader stopped. No calculation was saved.')
      }
      worker.onmessage = ({ data }) => {
        worker?.terminate()
        if (controller.signal.aborted) return
        if (data.error) {
          fail(data.error)
          return
        }
        wait(true)
        update('Saving summary in chat…')
        void save(data.result).catch((e) => {
          fail(e.message)
          wait(false)
        })
      }
      worker.postMessage({ file, version: v, goal: task.goal })
    }
    void inspect().catch((e) => {
      if (!controller.signal.aborted) fail(e.message)
    })
    return () => {
      controller.abort()
      alive.current = false
      worker?.terminate()
    }
    // The task holds a single immutable question and version until it is closed.
  }, [task])
  async function run() {
    wait(true)
    fail('')
    try {
      if (task.storage) {
        const report = await api<StorageReport>('files/versions/' + pin.id + '/summary', 'POST', {
          source: pin,
          field: task.storage.field,
          other: partner?.source,
          sheet: task.storage.sheet,
          method: task.storage.method,
          key: task.storage.key,
          predictors: task.storage.predictors,
        })
        if (alive.current) await save(storageSnapshot(report, pin, v.size, task.storage, partner))
        return
      }
      const result = await api<Inspection>('files/versions/' + pin.id + '/anndata', 'POST', pin)
      if (!alive.current) return
      const { inventory, environment, image } = verifyInspection(result, pin.sha256)
      const fields = Object.values(inventory.fields)
      const rows = [
        { label: 'Observations', value: inventory.observations },
        { label: 'Variables', value: inventory.variables },
        { label: 'Layers', value: Object.keys(inventory.layers).length },
        { label: 'Annotation columns', value: fields.length },
        { label: 'Numeric annotations', value: fields.filter((f) => f.numeric).length },
        { label: 'Columns with missing values', value: fields.filter((f) => f.missing > 0).length },
        { label: 'Missing annotation cells', value: fields.reduce((n, f) => n + f.missing, 0) },
      ]
      await save({
        name: 'anndata-summary.txt',
        inspection: pin,
        chart: { title: 'AnnData inventory', axis: 'File inventory', synthetic: false, rows },
        text:
          'Verified in local Podman · X storage: ' +
          (inventory.X?.storage ?? 'absent') +
          ' · h5py ' +
          environment.h5py +
          ' · Image ' +
          image +
          ' · Script ' +
          environment.script +
          '\n' +
          rows.map((r) => r.label + ': ' + r.value).join('. '),
      })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  if (program)
    return (
      <ResultBridge.Provider value={(result) => save({ ...result, librarySource: pin })}>
        <GeneratedAnalysis
          table={program.table}
          fields={fields}
          enabled={enabled}
          source={pin}
          goal={program.analysis}
          text={question}
          back={back}
        />
      </ResultBridge.Provider>
    )
  return (
    <section className="task-plan" aria-label="Library analysis">
      <p className="question">{question}</p>
      <strong>
        {entry.name} · v{pin.number}
      </strong>
      {task.storage ? (
        <>
          {partner && (
            <p>
              <strong>
                {partner.source.name} · v{partner.source.number}
              </strong>{' '}
              · Match one-to-one on <strong>{task.storage.key}</strong>. Unmatched rows are counted
              and excluded. Duplicate or missing keys stop the run.
            </p>
          )}
          {task.storage.sheet && <p>Worksheet · {task.storage.sheet}</p>}
          <p>
            {task.storage.method ? (
              <>
                {methodName[task.storage.method]} · {task.storage.field}{' '}
                {task.storage.method === 'groups'
                  ? 'by'
                  : task.storage.method === 'regression'
                    ? 'on'
                    : 'with'}{' '}
                {task.storage.predictors?.join(', ')}. Use complete rows and report 95% intervals.
                Check independence before relying on the estimates.
              </>
            ) : task.storage.field ? (
              <>
                Summarize all values in <strong>{task.storage.field}</strong> and plot a histogram.
              </>
            ) : (
              <>List up to 64 worksheets, datasets or columns and their dimensions.</>
            )}
          </p>
          <p>
            Solvio will verify and stream {((v.size + (partner?.size ?? 0)) / 1024 ** 2).toFixed(2)}{' '}
            MiB from storage to local Podman. Only the result and file details return to chat. No
            browser download or model call.
          </p>
          <button type="button" className="primary" disabled={pending} onClick={run}>
            {pending ? 'Reading and checking the stored file…' : 'Run from storage'}
          </button>
        </>
      ) : task.anndata ? (
        <>
          <p>
            Inspect matrix dimensions, storage, layers and annotation completeness in local Podman.
            The offline container receives this file ({(v.size / 1024 ** 2).toFixed(2)} MiB). Only a
            verified summary is saved to chat.
          </p>
          <button type="button" className="primary" disabled={pending} onClick={run}>
            {pending ? 'Inspecting and verifying…' : 'Run AnnData inspection'}
          </button>
        </>
      ) : (
        !error && <p role="status">{status}</p>
      )}
      {error && <p role="alert">{error}</p>}
      <button type="button" className="link" disabled={pending} onClick={back}>
        {error || task.anndata || task.storage ? 'Return to question' : 'Cancel scan'}
      </button>
    </section>
  )
}
