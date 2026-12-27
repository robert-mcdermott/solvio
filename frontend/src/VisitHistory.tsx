import { useEffect, useRef, useState } from 'react'
import { History } from 'lucide-react'
import { api } from './api'
import { readDataset } from './dataset'
import { originalTable, tableTypes } from './tableFiles'
import { hash, repeatSample, restoreVisit, type Run, type Restored, type Completed } from './visits'

const path = 'analysis/visits/jobs'
const active = (run: Run) => run.state === 'running' || run.state === 'queued'

export function VisitHistory({
  open,
}: {
  open: (file: File, sample: boolean, restored: Restored) => void
}) {
  const [runs, setRuns] = useState<Run[]>([])
  const [sample, setSample] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [refresh, update] = useState(0)
  const [confirm, setConfirm] = useState('')
  const live = useRef(false)
  useEffect(() => {
    live.current = true
    hash(repeatSample)
      .then((value) => setSample(value))
      .catch(() => setError('Use localhost to check file fingerprints.'))
    return () => {
      live.current = false
    }
  }, [])
  useEffect(() => {
    let current = true
    let timer = 0
    async function load() {
      try {
        const { jobs } = await api<{ jobs: Run[] }>(path)
        if (current) {
          setRuns(jobs)
          if (jobs.some(active)) timer = window.setTimeout(load, 1250)
        }
      } catch (e) {
        if (current) setError((e as Error).message)
      }
    }
    load()
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [refresh])
  async function action(run: Run, file?: File) {
    setError('')
    setBusy(run.key)
    try {
      const url = path + '/' + run.key
      if (file) {
        file = await originalTable(file, run.table)
        const table = await readDataset(file)
        if (run.table !== table.sha256)
          throw Error('Choose the original file. Its fingerprint must match this run.')
        const restored = await restoreVisit(table, await api<Completed>(url))
        if (live.current) open(file, run.table === sample, restored)
      } else {
        await api(url, active(run) ? 'POST' : 'DELETE')
        setConfirm('')
        update((n) => n + 1)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
    }
  }
  return (
    <section className="visit-history">
      <div className="row">
        <h3>
          <History size={16} /> Recent runs
        </h3>
        <button
          className="link"
          disabled={!!busy}
          onClick={() => {
            setError('')
            update((n) => n + 1)
          }}
        >
          Refresh
        </button>
      </div>
      <small>
        Repeated visits · Saved locally for 24 hours. Reopen with the original table to check the
        result without running Python again.
      </small>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {!runs.length && !error && <p>No recent runs.</p>}
      <div className="visit-list">
        {runs.map((run) => (
          <article key={run.key}>
            <div>
              <strong>
                {run.state} · {run.pairs} visits
              </strong>
              <small>
                {new Date(run.created * 1000).toLocaleString()} ·{' '}
                {sample === run.table ? 'Sample' : 'SHA-256 ' + run.table.slice(0, 8)}
              </small>
            </div>
            {run.state === 'completed' &&
              (sample === run.table ? (
                <button
                  className="subtle"
                  disabled={!!busy}
                  onClick={() => action(run, new File([repeatSample], 'repeated-visits.csv'))}
                >
                  Open sample
                </button>
              ) : (
                <label className="subtle">
                  Choose original file
                  <input
                    type="file"
                    accept={tableTypes}
                    disabled={!!busy}
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) action(run, f)
                      e.target.value = ''
                    }}
                  />
                </label>
              ))}
            <button
              className="link"
              disabled={!!busy}
              onClick={() =>
                active(run) || confirm === run.key ? action(run) : setConfirm(run.key)
              }
            >
              {active(run) ? 'Cancel run' : confirm === run.key ? 'Confirm removal' : 'Remove'}
            </button>
            {confirm === run.key && (
              <button className="link" onClick={() => setConfirm('')}>
                Keep
              </button>
            )}
          </article>
        ))}
      </div>
    </section>
  )
}
