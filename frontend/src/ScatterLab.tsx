import { engineName } from './runner'
import { useEffect, useRef, useState } from 'react'
import { Braces, Check, Download, Play, Trash2 } from 'lucide-react'
import { api, download } from './api'
import { hash } from './visits'
import { RunRecovery, RetryReview, type Recovery } from './RunRecovery'
import {
  checkChanges,
  type Repair,
  validRun,
  type PlotProfile,
  type PlotSource,
  type Summary,
  type Run,
} from './xyz'
import ScatterPlot from './ScatterPlot'
import './scatter.css'

type Review = {
  approval: string
  sha256: string
  seed: number
  count: number
  profile: PlotProfile
}
const active = (job?: Summary) => job?.state === 'queued' || job?.state === 'running'
const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

async function verifyChanges(code: string, repair: Repair) {
  if (
    !checkChanges(code, repair) ||
    repair.original !== (await hash(code)) ||
    repair.sha256 !== (await hash(repair.code))
  ) {
    throw Error('The suggested edits did not match the draft.')
  }
}

type RecordDetail = Summary &
  Recovery & { profile?: PlotProfile; selection?: Run['selection']; sha256?: string }

export default function ScatterLab({
  id,
  initial,
  suggestion,
  onSource,
}: {
  onSource?: (source?: PlotSource) => void
  id: string
  initial: string
  suggestion?: Repair
}) {
  const path = 'analysis/scatter/' + id
  const [code, setCode] = useState(initial)
  const [preview, setPreview] = useState<Review>()
  const [jobs, setJobs] = useState<Summary[]>([])
  const [job, setJob] = useState<RecordDetail>()
  const [repair, setRepair] = useState<Repair>()
  const [result, setResult] = useState<Run>()
  const [request, select] = useState({ key: '' })
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const running = active(job)
  const failedRun = job?.failure && !editing ? job : undefined
  const panel = useRef<HTMLElement>(null)
  useEffect(() => {
    const box = panel.current
    if (!box || busy || running) return
    const container = box.closest('.transcript')?.getBoundingClientRect()
    const bounds = box.getBoundingClientRect()
    if (!container || bounds.bottom < container.top || bounds.top >= container.bottom) return
    if (!box.closest('.exchange:last-child') && !request.key && !preview && !editing) return
    const target = result && !editing ? box.querySelector('.xyz-chart') : box
    target?.scrollIntoView({ block: 'nearest' })
  }, [busy, running, result, preview, editing, request, error])

  useEffect(() => {
    let current = true
    let timer: number | undefined
    setBusy(true)
    setError('')
    setPreview(undefined)
    setResult(undefined)
    setJob(undefined)
    setRepair(undefined)
    setEditing(false)
    async function poll(key: string) {
      const item = await api<Run>(path + '/' + key)
      if (item.key !== key) throw Error('Unexpected run identifier.')
      if (item.state === 'completed' && !validRun(item, await hash(item.selection.code)))
        throw Error('The coordinates could not be verified.')
      const detail: RecordDetail = item
      if (
        detail.failure &&
        (!detail.selection ||
          !detail.profile ||
          detail.sha256 !== (await hash(detail.selection.code)))
      )
        throw Error('The saved program could not be verified.')
      if (!current) return
      if (detail.failure && detail.selection) setCode(detail.selection.code)
      setJob(item)
      setJobs((list) => list.map((row) => (row.key === key ? { ...row, state: item.state } : row)))
      if (item.state === 'completed') {
        setResult(item)
        setEditing(false)
        setCode(item.selection.code)
      }
      setBusy(false)
      if (active(item)) timer = window.setTimeout(() => poll(key).catch(failed), 1000)
    }
    function failed(e: unknown) {
      if (current) {
        setBusy(false)
        setError(message(e))
      }
    }
    api<{ jobs: Summary[] }>(path)
      .then(async ({ jobs }) => {
        if (!current) return
        setJobs(jobs)
        const key = request.key || jobs[0]?.key
        if (key) return poll(key)
        setCode(initial)
        if (suggestion) {
          await verifyChanges(initial, suggestion)
          if (!current) return
          setRepair(suggestion)
        }
        setBusy(false)
      })
      .catch(failed)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [path, request, initial, suggestion])

  // Use only the currently displayed verified run or unchanged draft. Unsaved
  // edits, pending jobs, failed checks and coordinates stay out of model context.
  useEffect(() => {
    if (!onSource || busy || error || editing || repair) return
    if (result)
      onSource({
        turn: id,
        code: result.selection.code,
        count: result.pairs,
        seed: result.selection.seed,
      })
    else if (!job && code === initial) onSource({ turn: id, code: initial })
    return () => onSource()
  }, [onSource, busy, error, editing, repair, result, id, job, code, initial])

  function edit(next: string) {
    setRepair(undefined)
    setPreview(undefined)
    setError('')
    setCode(next)
  }
  async function action(which: 'review' | 'run' | 'cancel' | 'remove') {
    if (busy || (which === 'run' && !preview)) return
    setError('')
    setBusy(true)
    try {
      if (which === 'review') {
        const data = await api<Review | { repair: Repair }>(path + '/review', 'POST', {
          code,
          retry_of: failedRun?.key,
        })
        if ('repair' in data) {
          await verifyChanges(code, data.repair)
          setRepair(data.repair)
          setBusy(false)
          return
        }
        if (data.profile.mode !== 'scatter' || data.sha256 !== (await hash(code)))
          throw Error('The program changed. Review it again.')
        setPreview(data)
        setBusy(false)
      } else if (which === 'run' && preview) {
        const created = await api<Summary>(path, 'POST', { approval: preview.approval })
        select({ key: created.key })
      } else if (job && (which === 'remove' || which === 'cancel')) {
        await api(path + '/' + job.key, which === 'cancel' ? 'POST' : 'DELETE')
        select({ key: which === 'remove' ? '' : job.key })
      }
    } catch (e) {
      setError(message(e))
      setBusy(false)
      setPreview(undefined)
    }
  }
  const filename = 'solvio-xyz-' + job?.key.slice(0, 8)
  return (
    <section ref={panel} className="xyz" aria-label="Synthetic 3D plot">
      <header className="xyz-bar">
        <strong>
          <Braces size={19} />
          {result && !editing ? '3D scatter' : '3D scatter · Python'}
        </strong>
        {jobs.length > 0 && (
          <select
            aria-label="Plot history"
            value={job?.key || ''}
            disabled={busy || running || editing}
            onChange={(e) => select({ key: e.target.value })}
          >
            {jobs.map((j, i) => (
              <option key={j.key} value={j.key}>
                Run {jobs.length - i} · {j.pairs} points · {j.state}
              </option>
            ))}
          </select>
        )}
        {job && !running && (
          <button
            aria-label="Delete selected run"
            disabled={busy || editing}
            onClick={() => {
              if (
                window.confirm(
                  'Delete this run and its coordinates? The original chat draft will remain.',
                )
              )
                action('remove')
            }}
          >
            <Trash2 size={16} />
          </button>
        )}
      </header>
      {running ? (
        <div className="xyz-bar" role="status">
          {job?.state === 'running' ? 'Running Python…' : 'Waiting for the Python runner…'}{' '}
          <button disabled={busy} onClick={() => action('cancel')}>
            Cancel run
          </button>
        </div>
      ) : result && !editing ? (
        <>
          <ScatterPlot points={result.output.points} seed={result.output.seed} />
          <div className="xyz-bar xyz-exports">
            <button className="xyz-primary" onClick={() => setEditing(true)}>
              Edit &amp; rerun
            </button>
            <button
              onClick={() =>
                download(
                  filename + '.csv',
                  'x,y,z\n' + result.output.points.map((p) => p.join(',')).join('\n') + '\n',
                  'text/csv',
                )
              }
            >
              <Download size={15} />
              CSV
            </button>
            <button
              onClick={() => download(filename + '.py', result.selection.code, 'text/x-python')}
            >
              Python
            </button>
            <button
              onClick={() =>
                download(filename + '.json', JSON.stringify(result, null, 2), 'application/json')
              }
            >
              Run JSON
            </button>
          </div>
          <p>
            {job?.retryOf && 'Retry · '}Axes scaled independently · Local run expires{' '}
            {new Date(result.expires * 1000).toLocaleString()}
          </p>
        </>
      ) : (
        <>
          {!job && (
            <p>
              Check the distributions and seed before running. Only this program goes to the local
              runner.
            </p>
          )}
          {failedRun ? (
            <RunRecovery run={failedRun} />
          ) : (
            job &&
            !result &&
            !editing && <p role="status">Run {job.state}. Review the draft to try again.</p>
          )}
          <textarea
            aria-label="Python program"
            rows={7}
            readOnly={!!failedRun}
            value={code}
            disabled={busy}
            spellCheck={false}
            wrap="off"
            maxLength={1000}
            onChange={(e) => edit(e.target.value)}
          />
          <details>
            <summary>What can I change?</summary>
            <p>
              Choose 2–2,000 points and an integer seed from 0 to 4294967295. Use uniform bounds or
              a normal mean and positive standard deviation. You can add a multiple of an earlier
              axis, for example <code>y = 0.5 * x + rng.normal(0, 0.1, n)</code>. Keep the seven
              lines and use decimal numbers.
            </p>
          </details>
          {repair && (
            <section className="recovery" aria-label="Suggested code changes">
              <strong>Review suggested changes</strong>
              <p>
                The draft uses unsupported NumPy syntax. These local edits keep the point count,
                seed and distributions. No code has run.
              </p>
              {repair.changes.map((change) => (
                <div key={change.line}>
                  <p>
                    Line {change.line} · {change.reason}
                  </p>
                  <pre className="removed">− {change.before}</pre>
                  <pre className="added">+ {change.after}</pre>
                </div>
              ))}
            </section>
          )}
          {preview && (
            <div className="xyz-review" role="status">
              {failedRun?.profile && (
                <RetryReview prior={failedRun.profile} current={preview.profile} />
              )}
              <strong>
                <Check size={17} />
                Checked · {preview.count} points · Seed {preview.seed}
              </strong>
              <p>
                Python {preview.profile.python} · NumPy {preview.profile.libraries.numpy} · Code
                SHA-256 {preview.sha256.slice(0, 12)}… · Image {preview.profile.image.slice(0, 12)}…
              </p>
              <p>
                Local {engineName(preview.profile)} · No network or input files · 1 CPU · 512 MiB ·
                20 seconds. Runs stay on this machine for 24 hours. Coordinates are never sent to
                the model.
              </p>
            </div>
          )}
          <div className="xyz-bar">
            {repair ? (
              <>
                <button className="xyz-primary" disabled={busy} onClick={() => edit(repair.code)}>
                  Apply changes
                </button>
                <button disabled={busy} onClick={() => setRepair(undefined)}>
                  Keep editing
                </button>
              </>
            ) : preview ? (
              <button className="xyz-primary" disabled={busy} onClick={() => action('run')}>
                <Play size={15} />
                {failedRun ? 'Approve retry' : 'Approve & run'}
              </button>
            ) : !failedRun || failedRun.canRetry ? (
              <button
                className="xyz-primary"
                disabled={busy || !code.trim()}
                onClick={() => action('review')}
              >
                {failedRun ? 'Review retry' : 'Review code'}
              </button>
            ) : null}
            {failedRun && (
              <button
                disabled={busy}
                onClick={() => {
                  edit(code)
                  setEditing(true)
                }}
              >
                Start separate draft
              </button>
            )}
            {!failedRun && code !== initial && (
              <button disabled={busy} onClick={() => edit(initial)}>
                Restore draft
              </button>
            )}
            {editing && job?.failure && (
              <button disabled={busy} onClick={() => select({ key: job.key })}>
                Back to failed run
              </button>
            )}
            {result && (
              <button
                disabled={busy}
                onClick={() => {
                  edit(result.selection.code)
                  setEditing(false)
                }}
              >
                Back to plot
              </button>
            )}
          </div>
        </>
      )}
      {error && (
        <p role="alert">
          {error} <button onClick={() => select({ key: '' })}>Refresh runs</button>
        </p>
      )}
    </section>
  )
}
