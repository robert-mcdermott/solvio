import { ChevronDown, Download } from 'lucide-react'
import { useState } from 'react'
import { labId, type Turn } from './api'
import { Attempts, CodeProgress } from './CodeResult'
import { fileSize, outputLink, type CodeWorker, type GeneratedPlan } from './generatedCode'
import { originalTables, tableTypes } from './tableFiles'
import { WorkerStatus } from './WorkerStatus'

/** The chat entry for a result that ran again. */
export function Reproduced({
  turn,
  plan,
  progress,
  jump,
}: {
  turn: Turn
  plan: GeneratedPlan
  progress: string
  jump?: (id: string) => void
}) {
  const running = turn.status === 'running'
  const rows = plan.compared ?? []
  return (
    <>
      <div className="question">{turn.question}</div>
      <small>{plan.question}</small>
      {running && (
        <CodeProgress
          plan={{ ...plan, steps: [] }}
          stage={progress || 'Waiting to start'}
          since={turn.created}
        />
      )}
      {!running && turn.status !== 'complete' && (
        <p className="notice">{turn.notice || 'Stopped. Nothing was compared.'}</p>
      )}
      {turn.status === 'complete' && plan.checks && (
        <section className="generated" aria-label="Reproduced result">
          <p className="code-label" data-passed={plan.passed ?? undefined}>
            <strong>{plan.label}</strong> Solvio ran the saved program again on the same files. No
            model was used.{' '}
            {jump && plan.of && (
              <button className="link" onClick={() => jump(plan.of!)}>
                Show the original
              </button>
            )}
          </p>
          <ul>
            {plan.checks.map((c) => (
              <li key={c.name}>
                <strong>{c.name}</strong> ·{' '}
                {c.problems.length ? 'Differs' : c.skipped ? 'Not compared' : c.small ? 'Small differences' : 'Same'}
                {c.problems.length > 0 ? (
                  <ul>
                    {c.problems.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                ) : (
                  c.note && <small className="code-note">{c.note}</small>
                )}
              </li>
            ))}
          </ul>
          {rows.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Estimate</th>
                    <th>Before</th>
                    <th>Now</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      <td>{r.name}</td>
                      <td>{r.first}</td>
                      <td>
                        {r.second || 'Not reported'}
                        {r.differs && <small> · {r.differs}</small>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p>This shows that the calculation can be repeated, not that its method is right.</p>
          {!!plan.outputs?.length && (
            <details className="trace">
              <summary>
                <ChevronDown size={15} /> Files from this run · {plan.outputs.length}
              </summary>
              <p className="code-files">
                {plan.outputs.map((f) => (
                  <a key={f.name} href={outputLink(turn.id, f.name, labId, true)} download={f.name}>
                    <Download size={14} /> {f.name} <small>{fileSize(f.size)}</small>
                  </a>
                ))}
              </p>
            </details>
          )}
        </section>
      )}
      {!running && plan.attempts.length > 0 && <Attempts turn={turn.id} count={1} />}
    </>
  )
}

export type ReproduceRequest = {
  turn: string
  question: string
  // The files that the server removed after a day.
  missing: { name: string; size: number; sha256: string }[]
}

async function fingerprint(file: File) {
  const hash = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('')
}

/** Asks for files that are no longer on the server. */
export function ReproduceOffer({
  offer,
  worker,
  refresh,
  busy,
  status,
  run,
  cancel,
}: {
  offer: ReproduceRequest
  worker: { online: boolean; workers: CodeWorker[] }
  refresh: () => Promise<unknown>
  busy: boolean
  status: string
  run: (files: File[]) => void
  cancel: () => void
}) {
  const [files, setFiles] = useState<Record<string, File>>({})
  const [error, fail] = useState('')
  const wanted = [...new Map(offer.missing.map((f) => [f.sha256, f])).values()]
  const left = wanted.filter((f) => !files[f.sha256])
  async function attach(chosen: File[]) {
    fail('')
    try {
      const tables = await originalTables(
        chosen,
        wanted.map((f) => f.sha256),
      )
      const found = { ...files }
      for (const table of tables) {
        // Browsers only offer this over HTTPS or on this computer. The server checks in any case.
        const hash = globalThis.crypto?.subtle ? await fingerprint(table) : undefined
        const match = wanted.find((f) => (hash ? f.sha256 === hash : f.name === table.name))
        if (match) found[match.sha256] = table
      }
      setFiles(found)
      const still = wanted.filter((f) => !found[f.sha256])
      if (still.length)
        fail(
          `${still.map((f) => f.name).join(', ')} ${still.length > 1 ? 'are' : 'is'} still missing. A file whose contents changed since the analysis can’t be used.`,
        )
    } catch (e) {
      fail((e as Error).message)
    }
  }
  return (
    <form
      className="task-plan"
      aria-label="Reproduce this result"
      onSubmit={(e) => {
        e.preventDefault()
        if (!left.length) run(wanted.map((f) => files[f.sha256]))
      }}
    >
      <strong>Attach the {wanted.length > 1 ? 'files' : 'file'} again</strong>
      <p>{offer.question}</p>
      <p>
        Solvio removes uploads after a day. To reproduce this result, attach{' '}
        {wanted.map((f) => `${f.name} (${fileSize(f.size)})`).join(', ')}. The contents must be the
        same as before, but the name can differ.
      </p>
      <label className="method-file">
        <span>{wanted.length > 1 ? 'Files' : 'File'}</span>
        <input
          type="file"
          multiple
          accept={tableTypes}
          disabled={busy}
          onChange={(e) => {
            const chosen = [...(e.target.files ?? [])]
            if (chosen.length) void attach(chosen)
          }}
        />
      </label>
      {!left.length && <p role="status">{wanted.length > 1 ? 'These are the same files.' : 'This is the same file.'}</p>}
      {error && <p role="alert">{error}</p>}
      <p>
        <strong>Where your data goes.</strong> The {wanted.length > 1 ? 'files go' : 'file goes'} to the
        server and a worker, which runs the saved program in a container with no network. No model
        receives anything.
      </p>
      <WorkerStatus workers={worker.workers} refresh={refresh} />
      {!worker.online && (
        <p role="alert">
          No worker is connected right now. The run will wait for up to 30 minutes.
        </p>
      )}
      {busy ? (
        <p role="status">{status || 'Sending…'}</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!!left.length}>
            Reproduce
          </button>
          <button className="link" type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
    </form>
  )
}
