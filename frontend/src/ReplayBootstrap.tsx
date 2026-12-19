import { useEffect, useRef, useState } from 'react'
import { CircleCheck, FileJson, TriangleAlert } from 'lucide-react'
import template from '../../deploy/analysis/bootstrap.py?raw'
import { Modal } from './Dialogs'
import { runBrowser, type Runtime } from './browserBootstrap'
import {
  compareBootstrap,
  readBootstrapRecord,
  sameRuntime,
  type ReplayReview,
  type SavedResult,
} from './bootstrapReplay'
import type { Run, Verified } from './bootstrap'
import type { Dataset } from './dataset'
import { tools } from './pythonDraft'
import { engineName } from './runner'
import './bootstrap-replay.css'

declare const __BROWSER_PYTHON__: Runtime
const runtime = __BROWSER_PYTHON__

function savedEngine(saved: SavedResult) {
  return saved.engine === 'pyodide'
    ? 'Pyodide ' + saved.version
    : engineName({ engine: saved.engine })
}

function environment(saved: SavedResult) {
  return savedEngine(saved) + ' · Python ' + saved.python
}

function interval(values: Run['output']['interval95']) {
  return values === null ? 'Collapsed' : values.join(' to ')
}

export function reviewContainerRecord(table: Dataset, json: string) {
  // Use the same checks as an imported record, including the input and script hashes.
  return readBootstrapRecord(new File([json], 'run.json'), table, template, runtime)
}

export function ReplayBootstrap({
  initial,
  table,
  completed,
  close,
}: {
  initial?: ReplayReview
  table: Dataset
  completed: (entry: Verified) => void
  close: () => void
}) {
  const [record, setRecord] = useState<ReplayReview | undefined>(initial)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [checking, setChecking] = useState(false)
  const [progress, setProgress] = useState('')
  const active = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => () => active.current?.abort(), [])

  async function inspect(file: File) {
    setRecord(undefined)
    setName(file.name)
    setError('')
    setChecking(true)
    try {
      setRecord(await readBootstrapRecord(file, table, template, runtime))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setChecking(false)
    }
  }

  async function approve() {
    if (!record || checking || active.current) return
    const handle = new AbortController()
    active.current = handle
    setProgress('Checking the reviewed inputs…')
    setError('')
    const { saved, plan, review } = record
    const { unit, seed } = review.spec.selection
    try {
      const result = await runBrowser({
        table,
        plan,
        unit,
        seed,
        review,
        runtime,
        template,
        signal: handle.signal,
        progress: setProgress,
      })
      if (!handle.signal.aborted) completed({ ...result, saved })
    } catch (e) {
      setError(
        handle.signal.aborted ? 'Replay canceled. No result was saved.' : (e as Error).message,
      )
    } finally {
      active.current = null
      setProgress('')
    }
  }
  const selection = record?.review.spec.selection
  function leave() {
    active.current?.abort()
    close()
  }
  return (
    <ReplayReviewFrame inline={!!initial} leave={leave}>
      <div className="bootstrap-replay">
        {!initial && (
          <>
            <p>
              Choose the <strong>Run JSON</strong> saved with <strong>{table.name}</strong>. Solvio
              checks the record in this tab before you decide whether to run it.
            </p>
            <input
              ref={input}
              aria-label="Bootstrap Run JSON"
              type="file"
              hidden
              accept=".json,application/json"
              disabled={checking || !!progress}
              onChange={(event) => {
                const file = event.target.files?.[0]
                event.target.value = ''
                if (file) inspect(file)
              }}
            />
            <div className="replay-file">
              <FileJson size={21} aria-hidden />
              <span>{name || 'Bootstrap record · Up to 256 KiB'}</span>
              <button
                className="subtle"
                disabled={checking || !!progress}
                onClick={() => input.current?.click()}
              >
                {name ? 'Change file' : 'Choose Run JSON'}
              </button>
            </div>
            {checking && <p role="status">Checking fingerprints…</p>}
          </>
        )}
        {record && selection && (
          <>
            <div className="replay-check">
              <strong>
                <CircleCheck size={17} aria-hidden /> Table, numeric input and script match
              </strong>
              <p>
                {tools[selection.operation]} ·{' '}
                {selection.y === null
                  ? table.columns[selection.x]
                  : table.columns[selection.y] + ' − ' + table.columns[selection.x]}{' '}
                ({selection.unit})
              </p>
              <p>
                {selection.included} complete · {selection.excluded} excluded ·{' '}
                {selection.missing === 'blank' ? 'Blanks only' : 'Blanks, NA, N/A, NULL'} · 2,000
                resamples · Seed {selection.seed}
              </p>
            </div>
            <p>
              <strong>Saved estimate</strong> {record.saved.estimate} {selection.unit}
              <br />
              95% interval · {interval(record.saved.interval95)}
            </p>
            <div className="replay-engines">
              <div>
                <small>Saved environment</small>
                {environment(record.saved)}
              </div>
              <div>
                <small>This browser</small>Pyodide {runtime.version} · Python {runtime.python}
              </div>
            </div>
            {!sameRuntime(record.saved, runtime) && (
              <p className="replay-warning">
                The execution environment differs. Results may vary even with the same seed.
              </p>
            )}
            {record.saved.histogram && (
              <p>Replay checks the estimate and interval only. The saved histogram is skipped.</p>
            )}
            <details>
              <summary>Inspect bundled Python and SHA-256 fingerprints</summary>
              <pre>{record.source}</pre>
              <code>Table · {selection.table}</code>
              <code>Numeric input · {record.review.spec.sha256}</code>
              <code>Script · {selection.script}</code>
              <code>Saved record · {record.saved.recordSha256}</code>
              <code>Saved profile · {record.saved.profile}</code>
              <code>Browser runtime · {runtime.digest}</code>
            </details>
            <p>
              Only Solvio’s built-in Python runs. Your data and the record stay in this tab.
              Fingerprints check consistency. They cannot prove who created the file.
            </p>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        {record && (
          <div className="replay-actions">
            {progress ? (
              <>
                <strong role="status">{progress}</strong>
                <button className="subtle" onClick={() => active.current?.abort()}>
                  Cancel replay
                </button>
              </>
            ) : (
              <>
                <small>In this tab · 30-second limit</small>
                <button className="primary" onClick={approve}>
                  Approve & replay in browser
                </button>
              </>
            )}
          </div>
        )}
      </div>
    </ReplayReviewFrame>
  )
}

function ReplayReviewFrame({
  inline,
  leave,
  children,
}: {
  inline: boolean
  leave: () => void
  children: React.ReactNode
}) {
  if (inline)
    return (
      <section className="task-plan">
        <header>
          <h2>Check the server result in this browser</h2>
          <button className="link" onClick={leave}>
            Back to result
          </button>
        </header>
        {children}
      </section>
    )
  return (
    <Modal title="Replay a bootstrap run" close={leave}>
      {children}
    </Modal>
  )
}

export function ReplayComparison({ saved, run }: { saved: SavedResult; run: Run }) {
  const { estimate, interval: bounds, match } = compareBootstrap(saved, run.output)
  return (
    <section
      aria-label="Replay comparison"
      className={'replay-comparison' + (match ? '' : ' different')}
    >
      <strong>
        {match ? <CircleCheck size={17} aria-hidden /> : <TriangleAlert size={17} aria-hidden />}
        {match ? 'Estimate and interval match exactly' : 'Replay results differ'}
      </strong>
      <details key={run.key} open={!match}>
        <summary>Compare unrounded values</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">Saved</th>
              <th scope="col">Replay</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Estimate{!estimate && ' · Changed'}</th>
              <td data-column="Saved">{saved.estimate}</td>
              <td data-column="Replay">{run.output.estimate}</td>
            </tr>
            <tr>
              <th scope="row">95% interval{!bounds && ' · Changed'}</th>
              <td data-column="Saved">{interval(saved.interval95)}</td>
              <td data-column="Replay">{interval(run.output.interval95)}</td>
            </tr>
          </tbody>
        </table>
      </details>
      <p>
        Saved run {saved.key.slice(0, 8)} · {environment(saved)}
        {!sameRuntime(saved, runtime) && ' · Environment changed'}
      </p>
      {!match && (
        <p>
          The plot shows the new calculation. Review the original record and environment before
          using these results.
        </p>
      )}
    </section>
  )
}
