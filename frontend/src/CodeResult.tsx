import { Check, ChevronDown, Copy, Download, NotebookPen, Pencil, RotateCcw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, labId, type Turn } from './api'
import {
  elapsed,
  excluded,
  fileSize,
  interval,
  outputLink,
  pValue,
  shown,
  type CodeAttempt,
  type GeneratedPlan,
} from './generatedCode'
import { turnCallLabel } from './usage'

function Attempts({ turn, count }: { turn: string; count: number }) {
  const [attempts, load] = useState<CodeAttempt[]>()
  const [error, fail] = useState('')
  const [copied, setCopied] = useState('')
  async function open(shows: boolean) {
    if (!shows || attempts) return
    fail('')
    try {
      load((await api<{ attempts: CodeAttempt[] }>('code/analyses/' + turn)).attempts)
    } catch (e) {
      fail((e as Error).message)
    }
  }
  const name = { python: 'Python', r: 'R' }
  return (
    <details className="trace code-attempts" onToggle={(e) => void open(e.currentTarget.open)}>
      <summary>
        <ChevronDown size={15} /> Code and output{count > 1 && ' · ' + count + ' runs'}
      </summary>
      {error ? (
        <p role="alert">{error}</p>
      ) : !attempts ? (
        <p role="status">Loading code…</p>
      ) : (
        [...attempts].reverse().map((a, i) => (
          <details key={a.id} open={!i}>
            <summary>
              {attempts.length > 1 && 'Run ' + (attempts.length - i) + ' · '}
              {name[a.language]}
              {a.seconds !== null && ' · ' + shown(Math.round(a.seconds * 10) / 10) + ' s'}
              {i ? ' · replaced' : ''}
            </summary>
            {a.note && <small>{a.note}</small>}{' '}
            {a.problems.length > 0 && (
              <ul>
                {a.problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
            <button
              className="link"
              onClick={async () => {
                await navigator.clipboard.writeText(a.program)
                setCopied(a.id)
              }}
            >
              {copied === a.id ? 'Copied' : 'Copy code'}
            </button>
            <pre tabIndex={0} aria-label="Program">
              <code>{a.program}</code>
            </pre>
            {a.stdout.trim() && (
              <>
                <small>Printed output</small>
                <pre tabIndex={0}>{a.stdout}</pre>
              </>
            )}
            {a.stderr.trim() && (
              <>
                <small>Errors and warnings</small>
                <pre tabIndex={0}>{a.stderr}</pre>
              </>
            )}
          </details>
        ))
      )}
    </details>
  )
}

function Progress({ plan, stage, since }: { plan: GeneratedPlan; stage: string; since: string }) {
  const [now, tick] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <ol className="code-progress">
      {plan.steps?.map((step, i) => (
        <li key={i}>
          Run {i + 1} · {step.text}
          {step.seconds !== null && ' · ' + shown(Math.round(step.seconds * 10) / 10) + ' s'}
        </li>
      ))}
      <li>
        <span role="status" className="loading">
          {stage}
        </span>
        {since && <span aria-hidden="true"> · {elapsed(now - Date.parse(since))}</span>}
      </li>
    </ol>
  )
}

export function CodeResult({
  turn,
  plan,
  progress,
  change,
  saveNote,
}: {
  turn: Turn
  plan: GeneratedPlan
  progress: string
  // Absent while another request runs, or where code can't run.
  change?: (again: boolean) => void
  saveNote?: () => void
}) {
  const [copied, setCopied] = useState(false)
  const running = turn.status === 'running'
  const result = turn.status === 'complete' ? plan.result : undefined
  const failed = plan.checks?.filter((c) => c.problems.length) ?? []
  const skipped = result?.requirements.filter((r) => !r.done) ?? []
  const figures = plan.outputs?.filter((f) => f.kind === 'figure') ?? []
  const others = plan.outputs?.filter((f) => f.kind !== 'figure') ?? []
  return (
    <>
      <div className="question">{turn.question}</div>
      <small>
        {plan.files.map((f) => f.original + ' · ' + shown(f.rows) + ' rows').join(', ')}
      </small>
      {running && (
        <Progress plan={plan} stage={progress || 'Waiting to start'} since={turn.created} />
      )}
      {!running && turn.status !== 'complete' && (
        <p className="notice">{turn.notice || 'Stopped. Nothing was calculated.'}</p>
      )}
      {plan.declined && (
        <p>
          <strong>These files can’t answer the question.</strong> {plan.declined}
        </p>
      )}
      {result && (
        <section className="generated" aria-label="Result from generated code">
          <p className="code-label" data-passed={!!plan.passed}>
            <strong>{plan.label}</strong> A model wrote this program for your question. No person
            has reviewed it.
          </p>
          {failed.length > 0 && (
            <div className="notice" role="alert">
              <strong>Check before using this result</strong>
              <ul>
                {failed.flatMap((c) => c.problems.map((p) => <li key={c.name + p}>{p}</li>))}
              </ul>
            </div>
          )}
          {skipped.length > 0 && (
            <div className="notice">
              <strong>Not covered</strong>
              <ul>
                {skipped.map((r) => (
                  <li key={r.asked}>
                    {r.asked}
                    {r.how && ' · ' + r.how}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {plan.prose ? (
            <p className="code-answer">{plan.prose}</p>
          ) : (
            <p>The model’s summary quoted numbers that aren’t in the result, so it isn’t shown.</p>
          )}
          {!!plan.removed && !!plan.prose && (
            <small>
              Solvio removed {plan.removed === 1 ? 'a sentence' : plan.removed + ' sentences'} with
              numbers that aren’t in the result.
            </small>
          )}
          {figures.map((f) => (
            <figure key={f.name} className="code-figure">
              <a
                href={outputLink(turn.id, f.name, labId)}
                target="_blank"
                rel="noopener noreferrer"
                title="Open full size"
              >
                <img
                  src={outputLink(turn.id, f.name, labId)}
                  width={f.width}
                  height={f.height}
                  alt={f.caption || f.name}
                  loading="lazy"
                />
              </a>
              <figcaption>{f.caption || f.name}</figcaption>
            </figure>
          ))}
          {result.estimates.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Estimate</th>
                    <th>Value</th>
                    <th>Interval</th>
                    <th>p</th>
                  </tr>
                </thead>
                <tbody>
                  {result.estimates.map((e, i) => (
                    <tr key={i}>
                      <td>{e.name}</td>
                      <td>
                        {shown(e.value)}
                        {e.unit && ' ' + e.unit}
                      </td>
                      <td>
                        {interval(e)}
                        {interval(e) && e.level && <small> ({shown(e.level)}%)</small>}
                      </td>
                      <td>{pValue(e.p)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {result.method && (
            <p>
              <strong>Method</strong> · {result.method}
            </p>
          )}
          {!!result.groups?.length && (
            <p>
              <strong>Group sizes</strong> ·{' '}
              {result.groups.map((g) => g.label + ' ' + shown(g.n)).join(', ')}.
            </p>
          )}
          {result.rows.map((r) => (
            <p key={r.file}>
              <strong>Rows</strong> · {r.file}: used {shown(r.used)} of {shown(r.read)}.
              {r.excluded.length > 0 &&
                ' Excluded ' + excluded(r.excluded) + '.'}
            </p>
          ))}
          {others.length > 0 && (
            <p className="code-files">
              {others.map((f) => (
                <a key={f.name} href={outputLink(turn.id, f.name, labId, true)} download={f.name}>
                  <Download size={14} /> {f.name} <small>{fileSize(f.size)}</small>
                </a>
              ))}
            </p>
          )}
          <details className="trace">
            <summary>
              <ChevronDown size={15} /> How this was checked
            </summary>
            <ul>
              {plan.checks?.map((c) => (
                <li key={c.name}>
                  {c.problems.length ? 'Failed' : 'Passed'} · {c.name}
                </li>
              ))}
            </ul>
            <p>
              These checks compare the program’s own report with your file and question. They can’t
              prove that the method is right or that the code does what it reports.
            </p>
            {result.requirements.length > 0 && (
              <ul>
                {result.requirements
                  .filter((r) => r.done)
                  .map((r) => (
                    <li key={r.asked}>
                      {r.asked} · {r.how}
                    </li>
                  ))}
              </ul>
            )}
            {result.assumptions.length > 0 && <p>Assumes {result.assumptions.join('; ')}.</p>}
          </details>
        </section>
      )}
      {!running && plan.attempts.length > 0 && (
        <Attempts turn={turn.id} count={plan.attempts.length} />
      )}
      {!!turn.usage?.length && !running && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Model usage · {turn.usage.length}{' '}
            {turn.usage.length === 1 ? 'call' : 'calls'}
          </summary>
          {turn.usage.map((call, i) => (
            <p key={i}>{turnCallLabel(call, false)}</p>
          ))}
        </details>
      )}
      {!running && (
        <div className="tools">
          {change && (
            <button className="subtle" onClick={() => change(!result)}>
              {result ? <Pencil size={15} /> : <RotateCcw size={15} />}
              {result ? 'Change this analysis' : 'Try again'}
            </button>
          )}
          {result && (
            <a className="subtle" href={outputLink(turn.id, 'bundle.zip', labId)} download>
              <Download size={15} /> Download code and results
            </a>
          )}
          {turn.answer && (
            <button
              className="icon"
              title={copied ? 'Copied' : 'Copy answer'}
              onClick={async () => {
                await navigator.clipboard.writeText(turn.answer)
                setCopied(true)
                setTimeout(() => setCopied(false), 1800)
              }}
            >
              {copied ? <Check /> : <Copy />}
            </button>
          )}
          {saveNote && result && (
            <button className="icon" title="Add answer to project notes" onClick={saveNote}>
              <NotebookPen />
            </button>
          )}
        </div>
      )}
    </>
  )
}
