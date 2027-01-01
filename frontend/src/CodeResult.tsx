import {
  BookmarkPlus,
  Check,
  ChevronDown,
  Copy,
  Download,
  ListTree,
  NotebookPen,
  Pencil,
  Repeat,
  RotateCcw,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, labId, type Turn } from './api'
import {
  checkCounts,
  elapsed,
  excluded,
  fileSize,
  filesLabel,
  interval,
  outputLink,
  pValue,
  shown,
  type CodeAttempt,
  type GeneratedPlan,
} from './generatedCode'
import { PaperValues } from './PaperValues'
import { studyLabel } from './geoStudies'
import { geneValues, groupingLines, peopleText } from './studyGroups'
import { SaveToFiles } from './SaveToFiles'
import { turnCallLabel } from './usage'

const purposes = {
  '': '',
  second: 'Second program · ',
  repeat: 'Solvio’s repeat and shuffle runs · ',
  example: 'Example data · ',
  trial: 'Saved program on the example · ',
}

export function Attempts({ turn, count }: { turn: string; count: number }) {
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
  const own = attempts?.filter((a) => !a.purpose) ?? []
  // The program behind the answer comes first, then the ones it replaced, then the checks.
  const ordered = [...[...own].reverse(), ...(attempts?.filter((a) => a.purpose) ?? [])]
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
        ordered.map((a, i) => (
          <details key={a.id} open={!i}>
            <summary>
              {a.purpose ? purposes[a.purpose] : own.length > 1 && 'Run ' + (own.length - i) + ' · '}
              {name[a.language]}
              {a.model && ' by ' + a.model}
              {a.seconds !== null && ' · ' + shown(Math.round(a.seconds * 10) / 10) + ' s'}
              {i && !a.purpose ? ' · replaced' : ''}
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

export function CodeProgress({ plan, stage, since }: { plan: GeneratedPlan; stage: string; since: string }) {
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
  saveMethod,
  investigate,
  reproduce,
  repeats = [],
  jump,
  openMethod,
  saveNote,
}: {
  turn: Turn
  plan: GeneratedPlan
  progress: string
  // Absent while another request runs, or where code can't run.
  change?: (again: boolean) => void
  saveMethod?: () => void
  // Start several steps from this result.
  investigate?: () => void
  // Run the saved program again on the same files.
  reproduce?: () => void
  // Later entries of this chat that did so, oldest first.
  repeats?: Turn[]
  jump?: (id: string) => void
  openMethod?: (id: string) => void
  saveNote?: () => void
}) {
  const [copied, setCopied] = useState(false)
  const running = turn.status === 'running'
  // The answer appears before its independent checks finish.
  const checking = running && !!plan.checking
  const result = turn.status === 'complete' || checking ? plan.result : undefined
  const failed = plan.checks?.filter((c) => c.problems.length) ?? []
  const warned = plan.checks?.filter((c) => c.warning) ?? []
  const skipped = result?.requirements.filter((r) => !r.done) ?? []
  const figures = plan.outputs?.filter((f) => f.kind === 'figure') ?? []
  const others = plan.outputs?.filter((f) => f.kind !== 'figure') ?? []
  const repeated = repeats.filter((t) => t.status === 'complete').at(-1)
  return (
    <>
      <div className="question">{turn.question}</div>
      <small>
        {filesLabel(plan.files)}
      </small>
      {running && !checking && (
        <CodeProgress plan={plan} stage={progress || 'Waiting to start'} since={turn.created} />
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
          <p className="code-label" data-passed={plan.passed ?? undefined}>
            <strong>{plan.label}</strong>{' '}
            {plan.method ? (
              <>
                Saved method{' '}
                {openMethod ? (
                  <button className="link" onClick={() => openMethod(plan.method!.id)}>
                    {plan.method.name}
                  </button>
                ) : (
                  plan.method.name
                )}
                , version {plan.method.version}.
                {plan.method.writer && ` ${plan.method.writer} wrote its program.`} No model was used
                for this answer.
              </>
            ) : (
              <>
                {turn.model} wrote this program for your question. No person has reviewed it.
                {!!plan.tested?.length &&
                  ` It uses Solvio’s tested methods for ${plan.tested.join(', ')}.`}
              </>
            )}
          </p>
          {repeated && (
            <small>
              {repeated.plan.generated!.label} on{' '}
              {new Date(repeated.created).toLocaleDateString(undefined, { dateStyle: 'medium' })}.{' '}
              {jump && (
                <button className="link" onClick={() => jump(repeated.id)}>
                  Show the comparison
                </button>
              )}
            </small>
          )}
          {!!plan.method?.matched?.length && (
            <small>Read from your file as {plan.method.matched.join('; ')}.</small>
          )}
          {!!plan.method?.unknown?.length && (
            <p className="notice">
              The method wasn’t tested with: {plan.method.unknown.join('; ')}. Check how
              the program treats them.
            </p>
          )}
          {checking && (
            <div>
              <CodeProgress
                plan={{ ...plan, steps: [] }}
                stage={progress || 'Checking the answer'}
                since=""
              />
              <small>The checks can still find a problem. Stopping them keeps the answer.</small>
            </div>
          )}
          {failed.length + warned.length > 0 && (
            <div className="notice" role="alert">
              <strong>Check before using this result</strong>
              <ul>
                {failed.flatMap((c) => c.problems.map((p) => <li key={c.name + p}>{p}</li>))}
                {warned.map((c) => (
                  <li key={c.name}>{c.warning}</li>
                ))}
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
          <PaperValues values={plan.paper_values} />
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
              <figcaption>
                {f.caption || f.name} <SaveToFiles turn={turn.id} files={[{ file: f.name }]} />
              </figcaption>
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
                      <td>
                        {e.name}
                        {e.how && <small className="estimate-how">{e.how}</small>}
                      </td>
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
          {!!result.missing?.length && (
            <p>
              <strong>No value could be calculated for</strong> {result.missing.join('; ')}.
            </p>
          )}
          {result.method && (
            <p>
              <strong>Method</strong> · {result.method}
            </p>
          )}
          {plan.grouping && (
            <details className="trace" open>
              <summary>
                <ChevronDown size={15} /> {plan.grouping.groups.length > 1 ? 'Groups' : 'Samples'} you confirmed · {studyLabel(plan.grouping.study, plan.grouping.title)}
              </summary>
              <ul>
                {groupingLines(plan.grouping).map((l) => (
                  <li key={l.name}>
                    <strong>{l.name}</strong> · {l.text}
                  </li>
                ))}
              </ul>
              <p>
                {peopleText(plan.grouping.person, plan.grouping.groups)}
                {plan.grouping.scale && ' ' + geneValues(plan.grouping.scale)}
              </p>
            </details>
          )}
          {!!result.groups?.length &&
            (result.groups.some((g) => g.label.includes(',')) ? (
              <>
                <p>
                  <strong>Group sizes</strong>
                </p>
                <ul>
                  {result.groups.map((g, i) => (
                    <li key={i}>
                      {g.label} ({shown(g.n)})
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p>
                <strong>Group sizes</strong> ·{' '}
                {result.groups.map((g) => g.label + ' ' + shown(g.n)).join(', ')}.
              </p>
            ))}
          {result.rows.map((r) => (
            <p key={r.file}>
              <strong>Rows</strong> · {r.file}: used {shown(r.used)} of {shown(r.read)}.
              {r.excluded.length > 0 &&
                ' Excluded ' + excluded(r.excluded) + '.'}
            </p>
          ))}
          {plan.files
            .filter((f) => f.notes?.length)
            .map((f) => (
              <p key={f.input}>
                <strong>{f.converted ? 'How the file was read' : 'Read from Excel'}</strong> · {f.name}: {f.notes!.join(' ')}
              </p>
            ))}
          {plan.files
            .filter((f) => f.made)
            .map((f) => (
              <p key={f.input}>
                <strong>Made by an earlier step</strong> · {f.name}: From step {f.made!.step}
                {f.made!.before && ' of an earlier task'}, “{f.made!.title}” ({f.made!.checks.toLowerCase()}). The checks of this answer start from
                that table.
              </p>
            ))}
          {others.length > 0 && (
            <p className="code-files">
              {others.map((f) => (
                <span key={f.name}>
                  <a href={outputLink(turn.id, f.name, labId, true)} download={f.name}>
                    <Download size={14} /> {f.name} <small>{fileSize(f.size)}</small>
                  </a>{' '}
                  <SaveToFiles turn={turn.id} files={[{ file: f.name }]} />
                </span>
              ))}
            </p>
          )}
          <details className="trace">
            <summary>
              <ChevronDown size={15} /> How this was checked
              {!checking && !!plan.checks && ' · ' + checkCounts(plan.checks)}
            </summary>
            <ul>
              {plan.checks?.map((c) => (
                <li key={c.name}>
                  {c.problems.length
                    ? 'Failed'
                    : c.warning
                      ? 'Warning'
                      : c.skipped
                        ? 'Not tested'
                        : 'Passed'}{' '}
                  · {c.name}
                  {c.note && <small className="code-note">{c.note}</small>}
                </li>
              ))}
            </ul>
            {!!plan.second?.rows.length && (
              <div className="table-wrap">
                <table>
                  <caption>
                    {plan.second.model} wrote a second program without seeing the first.
                  </caption>
                  <thead>
                    <tr>
                      <th>Estimate</th>
                      <th>This result</th>
                      <th>Second program</th>
                    </tr>
                  </thead>
                  <tbody>
                    {plan.second.rows.map((r) => (
                      <tr key={r.name}>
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
            <p>
              These checks look for wrong numbers. They can’t show that the method suits your study
              {plan.second ? ', and two programs can share a mistake.' : '.'}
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
          {result && investigate && (
            <button className="subtle" onClick={investigate}>
              <ListTree size={15} /> Investigate further
            </button>
          )}
          {result && saveMethod && plan.passed && !plan.method && !!result.estimates.length && (
            <button className="subtle" onClick={saveMethod}>
              <BookmarkPlus size={15} /> Save as a method
            </button>
          )}
          {result && reproduce && (
            <button
              className="subtle"
              title="Run the saved program again on the same files. No model is used."
              onClick={reproduce}
            >
              <Repeat size={15} /> Reproduce
            </button>
          )}
          {result && (
            <a
              className="subtle"
              title="Program, notebook, results and package versions, without your files"
              href={outputLink(turn.id, 'bundle.zip', labId)}
              download
            >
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
