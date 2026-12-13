import { useEffect, useRef, useState } from 'react'
import { Braces, Check, Download, Play, Trash2 } from 'lucide-react'
import { api, download } from './api'
import { hash } from './visits'
import { validRun, type PlotProfile, type Summary, type Run } from './xyz'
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

export default function ScatterLab({ id, initial }: { id: string; initial: string }) {
  const path = 'analysis/scatter/' + id
  const [code, setCode] = useState(initial)
  const [preview, setPreview] = useState<Review>()
  const [jobs, setJobs] = useState<Summary[]>([])
  const [job, setJob] = useState<Summary>()
  const [result, setResult] = useState<Run>()
  const [request, select] = useState({ key: '' })
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const running = active(job)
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
    setEditing(false)
    async function poll(key: string) {
      const item = await api<Run>(path + '/' + key)
      if (item.key !== key) throw Error('Unexpected run identifier.')
      if (item.state === 'completed' && !validRun(item, await hash(item.selection.code)))
        throw Error('The coordinates could not be verified.')
      if (!current) return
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
      .then(({ jobs }) => {
        if (!current) return
        setJobs(jobs)
        const key = request.key || jobs[0]?.key
        if (key) return poll(key)
        setBusy(false)
      })
      .catch(failed)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [path, request])

  function edit(next: string) {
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
        const data = await api<Review>(path + '/review', 'POST', { code })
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
            Axes scaled independently · Local run expires{' '}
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
          {job && !result && <p role="status">Run {job.state}. Review the draft to try again.</p>}
          <textarea
            aria-label="Python program"
            rows={7}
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
          {preview && (
            <div className="xyz-review" role="status">
              <strong>
                <Check size={17} />
                Checked · {preview.count} points · Seed {preview.seed}
              </strong>
              <p>
                Python {preview.profile.python} · NumPy {preview.profile.libraries.numpy} · Code
                SHA-256 {preview.sha256.slice(0, 12)}… · Image {preview.profile.image.slice(0, 12)}…
              </p>
              <p>
                Local Podman · No network or input files · 1 CPU · 512 MiB · 20 seconds. Runs stay
                on this machine for 24 hours. Coordinates are never sent to the model.
              </p>
            </div>
          )}
          <div className="xyz-bar">
            {preview ? (
              <button className="xyz-primary" disabled={busy} onClick={() => action('run')}>
                <Play size={15} />
                Approve &amp; run
              </button>
            ) : (
              <button
                className="xyz-primary"
                disabled={busy || !code.trim()}
                onClick={() => action('review')}
              >
                Review code
              </button>
            )}
            {code !== initial && (
              <button disabled={busy} onClick={() => edit(initial)}>
                Restore draft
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
