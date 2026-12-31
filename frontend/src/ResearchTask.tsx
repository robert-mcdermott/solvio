import {
  Check,
  ChevronDown,
  Circle,
  CircleSlash,
  Copy,
  Download,
  FileText,
  LoaderCircle,
  Minus,
  Pause,
  Plus,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { labId, type Turn } from './api'
import { CodeProgress } from './CodeResult'
import { PaperValues, PlaceLink } from './PaperValues'
import { StudiesToCheck } from './PublicDatasets'
import { SaveToFiles } from './SaveToFiles'
import { SuggestedFiles } from './SuggestedFiles'
import { excluded, filesLabel, outputLink, shown, type GeneratedPlan } from './generatedCode'
import {
  asksFor,
  kindOf,
  numbered,
  progressOf,
  shares,
  type DataNotes,
  type ResearchReport,
  type ResearchTask,
  type TaskAction,
  type TaskPart,
} from './taskSteps'
import { RepeatPlan, RepeatResult } from './RepeatFinding'

const marks = {
  pending: <Circle size={16} />,
  running: <LoaderCircle size={16} className="spin" />,
  done: <Check size={16} />,
  failed: <X size={16} />,
  skipped: <CircleSlash size={16} />,
}
const states = {
  pending: 'Planned',
  running: 'Running',
  done: 'Finished',
  failed: 'No result',
  skipped: 'Skipped',
}

type Act = (action: TaskAction) => Promise<boolean>

function Guidance({
  label,
  placeholder,
  button,
  required,
  busy,
  send,
  children,
}: {
  label: string
  placeholder: string
  button: string
  required?: boolean
  busy: boolean
  send: (text: string) => Promise<boolean>
  children?: React.ReactNode
}) {
  const [text, setText] = useState('')
  return (
    <form
      className="research-guide"
      onSubmit={(e) => {
        e.preventDefault()
        if (required && !text.trim()) return
        void send(text.trim()).then((sent) => sent && setText(''))
      }}
    >
      <textarea
        rows={1}
        maxLength={1000}
        aria-label={label}
        placeholder={placeholder}
        value={text}
        disabled={busy}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            e.currentTarget.form?.requestSubmit()
          }
        }}
      />
      <div className="task-actions">
        <button className="subtle" type="submit" disabled={busy || (required && !text.trim())}>
          {button}
        </button>
        {children}
      </div>
    </form>
  )
}

// Problems in the files that can mislead even a sound analysis.
function DataNotice({ look = [], absent = [] }: DataNotes) {
  if (!look.length && !absent.length) return null
  return (
    <div className="data-notes" role="note" aria-label="Check in the data">
      <strong>Check in the data</strong>
      <ul>
        {absent.map((a) => (
          <li key={a.name}>
            <strong>{a.name}</strong> isn’t in these files. {a.why}
          </li>
        ))}
        {look.map((f) => (
          <li key={f.text}>
            {f.text} <small>{f.file}</small>
          </li>
        ))}
      </ul>
    </div>
  )
}

// The plan before anything runs. Changes here still count as planned.
function PlanEditor({ task, busy, act }: { task: ResearchTask; busy: boolean; act: Act }) {
  const [steps, edit] = useState(
    task.steps.map((s) => ({
      id: s.id, title: s.title, question: s.question, kind: s.kind, saves: s.saves,
      database: s.database, names: s.names, alone: s.alone, needs: s.needs,
    })),
  )
  const change = (i: number, question: string) =>
    // Names that were chosen for another question no longer apply, and the new one may need a result.
    edit((list) =>
      list.map((s, at) => (at === i ? { ...s, question, names: undefined, alone: undefined, needs: undefined } : s)),
    )
  const ready = steps.length > 0 && steps.every((s) => s.question.trim().length >= 12)
  return (
    <form
      className="research-plan"
      onSubmit={(e) => {
        e.preventDefault()
        if (ready)
          void act({
            action: 'start',
            steps: steps.map((s) => ({ id: s.id, title: s.title, question: s.question })),
          })
      }}
    >
      <ol>
        {steps.map((s, i) => (
          <li key={s.id || 'new' + i}>
            <span className="row">
              <strong>{s.title || 'New step'}</strong>
              <small>{kindOf(s)}</small>
              <button
                type="button"
                className="icon"
                title={'Remove ' + (s.title || 'this step')}
                disabled={busy || steps.length === 1}
                onClick={() => edit((list) => list.filter((_, at) => at !== i))}
              >
                <Minus size={16} />
              </button>
            </span>
            <textarea
              rows={2}
              maxLength={2000}
              aria-label={'Question for step ' + (i + 1)}
              placeholder="What should this step find out? Name the file, the outcome and the groups."
              value={s.question}
              disabled={busy}
              onChange={(e) => change(i, e.target.value)}
            />
            {s.saves && <small>Saves {s.saves} for later steps</small>}
            {asksFor(s) && <small>{asksFor(s)}</small>}
            {s.alone && steps.length > 1 && <small>Doesn’t need the result of another step</small>}
          </li>
        ))}
      </ol>
      <div className="task-actions">
        <button className="primary" type="submit" disabled={busy || !ready}>
          Start
        </button>
        {steps.length < 6 && (
          <button
            type="button"
            className="subtle"
            disabled={busy}
            onClick={() =>
              edit((list) => [...list, { id: '', title: '', question: '', kind: 'analysis', saves: undefined, database: undefined, names: undefined, alone: undefined, needs: undefined }])
            }
          >
            <Plus size={15} /> Add a step
          </button>
        )}
      </div>
    </form>
  )
}

export function ResearchTaskCard({
  turn,
  task,
  progress,
  stage,
  stages,
  act,
  answerBelow,
  jump,
  openChat,
}: {
  turn: Turn
  task: ResearchTask
  progress: string
  // What the turn that is followed does, such as choosing the next step.
  stage: string
  // What each running step does, by the id of its question.
  stages: Record<string, string>
  // Absent for readers and where the task can't continue.
  act?: Act
  // The message box already takes the answer to Solvio's question.
  answerBelow?: boolean
  jump: (id: string) => void
  // Open the chat that holds an earlier answer.
  openChat?: (chat: string, run: string) => void
}) {
  const builtOn = task.study?.read ?? []
  const [busy, setBusy] = useState(false)
  const planning = task.state === 'planning'
  const send: Act = async (action) => {
    if (!act || busy) return false
    setBusy(true)
    try {
      return await act(action)
    } finally {
      setBusy(false)
    }
  }
  const answered = task.steps.some((s) => s.state === 'done')
  return (
    <>
      <div className="question">{turn.question}</div>
      <small>
        {filesLabel(turn.plan.generated!.files)}
      </small>
      {planning && turn.status === 'running' ? (
        <CodeProgress
          plan={turn.plan.generated as GeneratedPlan}
          stage={progress || 'Waiting to start'}
          since={turn.created}
        />
      ) : (
        <section className="research-task" aria-label="Research task" data-state={task.state}>
          <header>
            <strong>{task.repeat ? 'Repeat of a finding' : 'Research task'}</strong>
            {task.steps.length > 0 && <small>Planned by {turn.model}</small>}
            {task.steps.length > 0 && <small>{progressOf(task)}</small>}
          </header>
          {task.approach && <p>{task.approach}</p>}
          {builtOn.length > 0 && (
            <details className="trace">
              <summary>
                <ChevronDown size={15} /> The plan could use{' '}
                {builtOn.length === 1
                  ? 'an earlier answer in this project'
                  : builtOn.length + ' earlier answers in this project'}
              </summary>
              <ul className="built-on">
                {builtOn.map((e) => (
                  <li key={e.id}>
                    {openChat ? (
                      <button className="link" onClick={() => openChat(e.thread, e.id)}>
                        {e.asked}
                      </button>
                    ) : (
                      e.asked
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!!task.offered?.length && (
            <small>
              {[
                [true, 'You added ', ' as ' + turn.model + ' suggested.'],
                [false, 'You left out ', ', which ' + turn.model + ' suggested.'],
              ].map(([added, before, after]) => {
                const names = task.offered!.filter((f) => f.added === added).map((f) => f.name)
                return names.length ? before + names.join(' and ') + after + ' ' : ''
              })}
            </small>
          )}
          {!task.report && <DataNotice look={task.look} absent={task.absent} />}
          {task.repeat && task.steps.length > 0 && (
            <RepeatPlan
              key={task.repeat.fixed}
              repeat={task.repeat}
              step={task.steps[0]}
              busy={busy}
              fix={
                task.state === 'ready' && act
                  ? (question) =>
                      void send({ action: 'start', steps: [{ id: task.steps[0].id, question }] })
                  : undefined
              }
              openChat={openChat}
            />
          )}
          {task.repeat && task.state === 'ready' ? null : task.state === 'ready' && act ? (
            <>
              <p>
                Change the questions, remove steps or add your own. Nothing has run yet. Solvio
                records this as the plan, and marks steps that a result adds or changes later.
              </p>
              <PlanEditor task={task} busy={busy} act={send} />
            </>
          ) : task.steps.length === 0 ? null : (
            <ol className="research-steps">
              {numbered(task).map(({ step, n }) => (
                <li key={step.id} data-state={step.state}>
                  <span className="mark" title={states[step.state]}>
                    {marks[step.state]}
                  </span>
                  <div>
                    <span>
                      {step.turn && step.state !== 'pending' ? (
                        <button className="link" onClick={() => jump(step.turn!)}>
                          {n && n + '. '}
                          {step.title}
                        </button>
                      ) : (
                        <strong>
                          {n && n + '. '}
                          {step.title}
                        </strong>
                      )}{' '}
                      <small>
                        {kindOf(step)}
                        {step.state === 'skipped' && ' · skipped'}
                        {step.outcome && ' · ' + step.outcome}
                      </small>
                    </span>
                    {step.state === 'running' && step.turn && stages[step.turn] && (
                      <small role="status" className="loading">
                        {stages[step.turn]}
                      </small>
                    )}
                    {step.added && <small className="why">Added · {step.why}</small>}
                    {step.changed && <small className="why">Changed · {step.changed}</small>}
                    {asksFor(step) && <small className="why">{asksFor(step)}</small>}
                    {shares(step) && <small className="why">{shares(step)}</small>}
                    {step.state === 'skipped' && step.why && (
                      <small className="why">{step.why}</small>
                    )}
                    {step.finding && <p>{step.finding}</p>}
                    {step.state !== 'skipped' && <PaperValues values={step.values} />}
                  </div>
                </li>
              ))}
            </ol>
          )}
          {task.state === 'running' && answered && (
            <small>
              Findings so far come from single steps. The report weighs them together.
            </small>
          )}
          {task.state === 'running' && task.held && (
            <p className="notice">
              {task.held} The task pauses when the steps that still run have finished.
            </p>
          )}
          {task.state === 'running' && !task.steps.some((s) => s.state === 'running') && (
            <small role="status" className="loading">
              {stage || 'Choosing the next step'}
            </small>
          )}
          {turn.status !== 'complete' && planning && (
            <p className="notice">{turn.notice || 'Stopped before a plan was ready.'}</p>
          )}
          {task.state === 'paused' && !!task.suggested?.length && (
            <SuggestedFiles files={task.suggested} model={turn.model} act={act} />
          )}
          {task.state === 'paused' &&
            (task.asked ? (
              <p className="notice">
                <strong>Solvio asks</strong> · {task.asked}
              </p>
            ) : (
              task.notice && (
                <p className="notice">
                  {task.notice.startsWith('You paused') ? '' : 'Paused. '}
                  {task.notice}
                </p>
              )
            ))}
          {task.notes.length > 0 && (
            <dl className="research-notes" aria-label="Your guidance">
              {task.notes.map((n, i) => (
                <div key={i}>
                  <dt>You · {n.text}</dt>
                  {n.reply ? (
                    <dd>Solvio · {n.reply}</dd>
                  ) : (
                    !n.used && (
                      <dd>
                        {task.steps.filter((s) => s.state === 'running').length > 1
                          ? 'Solvio reads this when the steps that run now have finished.'
                          : 'Solvio reads this when the current step finishes.'}
                      </dd>
                    )
                  )}
                </div>
              ))}
            </dl>
          )}
          {act && task.state === 'running' && (
            <div className="task-actions">
              <button
                type="button"
                className="subtle"
                disabled={busy}
                onClick={() => void send({ action: 'stop' })}
              >
                <Pause size={15} /> Pause task
              </button>
              {!task.repeat && <small>Send a message below to guide the next step.</small>}
            </div>
          )}
          {act && answerBelow && (
            <div className="task-actions">
              <small>Answer in the message box below.</small>
              {answered && (
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => void send({ action: 'report' })}
                >
                  Write the report now
                </button>
              )}
            </div>
          )}
          {act && task.repeat?.fixed && task.state === 'paused' && (
            <div className="task-actions">
              <button
                type="button"
                className="subtle"
                disabled={busy}
                onClick={() => void send({ action: 'continue' })}
              >
                {task.steps.some((s) => s.state === 'failed') ? 'Run the same plan again' : 'Continue'}
              </button>
            </div>
          )}
          {act && !answerBelow && !task.suggested?.length && !task.repeat?.fixed && (task.state === 'paused' || (planning && turn.status !== 'running')) && (
            <Guidance
              label={task.asked ? 'Your answer' : 'Guidance for the next step'}
              placeholder={task.asked ? 'Your answer' : 'Guidance for the next step (optional)'}
              button={planning ? 'Plan again' : 'Continue'}
              required={!!task.asked}
              busy={busy}
              send={(text) => send({ action: 'continue', text })}
            >
              {answered && (
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => void send({ action: 'report' })}
                >
                  Write the report now
                </button>
              )}
            </Guidance>
          )}
          {task.report && (
            <div className="task-actions">
              <button className="subtle" onClick={() => jump(task.report!)}>
                Go to the report
              </button>
            </div>
          )}
        </section>
      )}
    </>
  )
}

export function StepSummary({
  part,
  turn,
  early,
}: {
  part: TaskPart
  turn: Turn
  // The report isn't there yet, so show what the step found without opening it.
  early?: boolean
}) {
  const step = part.step
  return (
    <summary>
      <ChevronDown size={16} />
      <span>
        <strong>{part.n ? 'Step ' + part.n + ' · ' + part.title : part.title}</strong>{' '}
        <small>
          {turn.status === 'running'
            ? 'Running'
            : turn.status === 'awaiting'
              ? 'Waiting for your review'
              : step?.past?.includes(turn.id)
                ? 'Stopped'
                : (step?.outcome ?? '')}
        </small>
        {early && step?.finding && step.turn === turn.id && (
          <span className="early">
            <strong>{step.state === 'failed' ? 'No answer' : 'Early finding'}</strong> · {step.finding}
          </span>
        )}
      </span>
    </summary>
  )
}

// Deciding what to do next, or asking the researcher.
export function NextStep({ turn, progress }: { turn: Turn; progress: string }) {
  if (turn.status === 'running')
    return (
      <p role="status" className="loading">
        {progress || 'Choosing the next step'}
      </p>
    )
  return <p>{turn.answer || turn.notice || 'Stopped before the next step was chosen.'}</p>
}

const fits = { agrees: 'Agrees', differs: 'Differs', adds: 'Adds to it' }

export function ReportView({
  turn,
  report,
  task,
  root,
  planner,
  progress,
  jump,
  ask,
  openChat,
}: {
  turn: Turn
  report?: ResearchReport
  task?: ResearchTask
  root?: string
  // The model that planned the task.
  planner?: string
  progress: string
  jump: (id: string) => void
  // Run one of the suggested questions on the same files.
  ask?: (question: string) => void
  // Open the chat that holds an earlier answer.
  openChat?: (chat: string, run: string) => void
}) {
  const [copied, setCopied] = useState(false)
  if (!report)
    return turn.status === 'running' ? (
      <p role="status" className="loading">
        {progress || 'Writing the report'}
      </p>
    ) : (
      <p className="notice">{turn.notice || 'Stopped before the report was ready.'}</p>
    )
  const steps = new Map(
    (task ? numbered(task) : []).flatMap(({ step, n }) => (n ? [[n, step] as const] : [])),
  )
  const cite = (n: number) => {
    const step = steps.get(n)
    return step?.turn ? (
      <button key={n} className="link" title={step.title} onClick={() => jump(step.turn!)}>
        Step {n}
      </button>
    ) : (
      <span key={n}>Step {n}</span>
    )
  }
  const later = [...steps.values()].some((s) => s.added || s.changed)
  const file = (name: string) =>
    '/api/code/tasks/' +
    root +
    '/' +
    name +
    // The files carry a date, which should be the reader's.
    '?tz=' +
    encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC') +
    (labId ? '&lab=' + encodeURIComponent(labId) : '')
  const { certainty, chart, figures = [], record } = report
  return (
    <section className="generated research-report" aria-label="Research report">
      {report.title && <h2>{report.title}</h2>}
      <p className="code-label" data-passed>
        <strong>Research report</strong> {planner || turn.model} planned the steps and{' '}
        {planner && planner !== turn.model && turn.model + ' '}wrote this summary. No person has
        reviewed it.
      </p>
      {report.repeat && <RepeatResult found={report.repeat} openChat={openChat} />}
      {report.answer ? (
        <p className="code-answer">{report.answer}</p>
      ) : (
        <p>
          The summary quoted numbers that no step reported, so it isn’t shown. The findings below
          were checked.
        </p>
      )}
      {certainty && report.answer && (
        <div className="certainty" data-level={certainty.level}>
          <p>
            <strong>Certainty: {certainty.level}.</strong> {certainty.why}
          </p>
          {certainty.lowered && <p>Solvio lowered this: {certainty.lowered.join(' ')}</p>}
          <small>This is about these data. It doesn’t say whether other studies agree.</small>
        </div>
      )}
      {report.doubts && report.doubts.length > 0 && (
        <div className="data-notes" role="note" aria-label="Check the direction">
          <strong>Check the direction</strong>
          <p>
            A second reading by the model found that these sentences may give a result the wrong way
            round. Compare them with the numbers in the steps.
          </p>
          <ul>
            {report.doubts.map((d) => (
              <li key={d.text}>
                “{d.text}” <strong>{d.why}</strong>
              </li>
            ))}
          </ul>
        </div>
      )}
      {root && chart && (
        <figure className="code-figure">
          <a href={file('estimates.png')} target="_blank" rel="noopener noreferrer" title="Open full size">
            <img
              src={file('estimates.png')}
              alt={chart.rows
                .map((r) => `${r.name}: ${shown(r.value)} (${shown(r.low)} to ${shown(r.high)})`)
                .join('. ')}
              loading="lazy"
            />
          </a>
          <figcaption>{chart.caption}</figcaption>
        </figure>
      )}
      {figures.map((f) => (
        <figure key={f.turn + f.name} className="code-figure">
          <a
            href={outputLink(f.turn, f.name, labId)}
            target="_blank"
            rel="noopener noreferrer"
            title="Open full size"
          >
            <img
              src={outputLink(f.turn, f.name, labId)}
              width={f.width}
              height={f.height}
              alt={f.caption || f.name}
              loading="lazy"
            />
          </a>
          <figcaption>
            {f.caption || f.name} <span className="cites">{cite(f.step)}</span>{' '}
            <SaveToFiles turn={f.turn} files={[{ file: f.name }]} />
          </figcaption>
        </figure>
      ))}
      {report.findings.length > 0 && (
        <>
          <h3>Findings</h3>
          <ul>
            {report.findings.map((f) => (
              <li key={f.text}>
                {f.text}{' '}
                <span className="cites">
                  {f.steps.map(cite)}
                  {f.passages?.map((p) => (
                    <PlaceLink key={[p.turn, p.source, p.note].join()} place={p} />
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      {report.unsettled.length > 0 && (
        <>
          <h3>Not settled</h3>
          <ul>
            {report.unsettled.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </>
      )}
      {report.earlier && report.earlier.length > 0 && (
        <>
          <h3>Compared with earlier answers</h3>
          <ul>
            {report.earlier.map((e) => (
              <li key={e.id}>
                <strong>{fits[e.fit]}.</strong> {e.text}{' '}
                {openChat ? (
                  <button className="link" onClick={() => openChat(e.thread, e.id)}>
                    {e.asked}
                  </button>
                ) : (
                  <span>“{e.asked}”</span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {!!report.studies?.length && (
        <StudiesToCheck studies={report.studies} model={turn.model} />
      )}
      <PaperValues values={record?.values} title="Values from papers" />
      <DataNotice look={report.look} absent={report.absent} />
      {record && record.steps.length > 0 && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Who was analysed, and how
          </summary>
          {report.samples && (
            <>
              <strong>{report.samples.title}</strong>
              <ul>
                {report.samples.lines.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            </>
          )}
          <div className="table-wrap">
            <table className="analysed">
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Rows used</th>
                  <th>Left out</th>
                  <th>Groups</th>
                </tr>
              </thead>
              <tbody>
                {record.steps.flatMap((s) =>
                  s.rows.map((r, i) => (
                    <tr key={s.step + r.file}>
                      <td>
                        {s.step}
                        {s.rows.length > 1 && ' · ' + r.file}
                      </td>
                      <td>
                        {r.used.toLocaleString('en')} of {r.read.toLocaleString('en')}
                      </td>
                      <td>{excluded(r.excluded) || 'None'}</td>
                      <td>
                        {i === 0 &&
                          s.groups
                            .slice(0, 20)
                            .map((g) => g.label + ': ' + g.n.toLocaleString('en'))
                            .join('; ')}
                        {i === 0 && s.groups.length > 20 && `; and ${s.groups.length - 20} more`}
                      </td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
          <p>{record.summary}</p>
          {record.steps.map((s) => (
            <p key={s.step}>
              <strong>
                Step {s.step} · {s.title}
              </strong>
              <br />
              {s.method}
              {s.assumes.length > 0 && ' Assumptions: ' + s.assumes.map((a) => a.trim().replace(/[.;]+$/, '')).join('; ') + '.'}
            </p>
          ))}
        </details>
      )}
      {report.allowance && (
        <>
          <h3>Allowing for the number of tests</h3>
          <p>{report.allowance.summary}</p>
          <details
            className="trace"
            open={report.allowance.rows.some((r) => r.result === 'lost' || r.result === 'split')}
          >
            <summary>
              <ChevronDown size={15} /> Each question and its p-value
            </summary>
            <div className="table-wrap">
              <table className="tests">
                <thead>
                  <tr>
                    <th>Question</th>
                    <th>Step</th>
                    <th>p</th>
                    <th>Corrected p</th>
                    <th>After correction</th>
                  </tr>
                </thead>
                <tbody>
                  {report.allowance.rows.map((r, i) => (
                    <tr key={i}>
                      <td>
                        {r.asks}
                        {r.main && (
                          <>
                            {' '}
                            <strong>Main question</strong>
                          </>
                        )}
                        {(r.tested ?? 0) > 1 && (
                          <small> Covers {r.tested!.toLocaleString('en')} comparisons.</small>
                        )}
                        {r.many && <small> Covers many comparisons.</small>}
                      </td>
                      <td>{r.steps.join(', ')}</td>
                      <td>{r.shown[0]}</td>
                      <td>{r.shown[1]}</td>
                      <td>{r.verdict}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
      {report.study?.text && (
        <>
          <h3>Across this project</h3>
          <p>{report.study.text}</p>
        </>
      )}
      {task && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Everything that was run · {progressOf(task)}
          </summary>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Origin</th>
                  <th>Outcome</th>
                </tr>
              </thead>
              <tbody>
                {numbered(task).map(({ step, n }) => (
                  <tr key={step.id}>
                    <td>
                      {n && n + '. '}
                      {step.title}
                    </td>
                    <td>{step.added ? 'Added' : step.changed ? 'Changed' : 'Planned'}</td>
                    <td>
                      {step.outcome ??
                        (step.state === 'skipped' ? 'Skipped. ' + step.why : 'Not run')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {!report.allowance && report.tests > 1 && (
        <small>
          These steps report {report.tests} p-values, which aren’t adjusted for one another.
          {later && ' Steps that were added or changed after seeing results are exploratory.'}
        </small>
      )}
      {report.removed > 0 && (
        <small>
          Solvio removed {report.removed === 1 ? 'a statement' : report.removed + ' statements'} with
          numbers that no step reported.
        </small>
      )}
      {ask && report.next.length > 0 && (
        <>
          <h3>Ask next</h3>
          <div className="research-next">
            {report.next.map((q) => (
              <button key={q} className="subtle" onClick={() => ask(q)}>
                {q}
              </button>
            ))}
          </div>
        </>
      )}
      <div className="tools">
        {root && (
          <>
            <a className="subtle" href={file('report.docx')} download>
              <FileText size={15} /> Word
            </a>
            <a className="subtle" href={file('report.pdf')} download>
              <FileText size={15} /> PDF
            </a>
            <a
              className="subtle"
              title="The report with a Jupyter notebook, the program and the results of every step, without your files"
              href={file('bundle.zip')}
              download
            >
              <Download size={15} /> Report, notebooks and results
            </a>
            <SaveToFiles
              turn={root}
              files={[
                { file: 'report.docx', label: 'Word' },
                { file: 'report.pdf', label: 'PDF' },
              ]}
              name={report.title || 'Research report'}
              look="subtle"
            />
          </>
        )}
        <button
          className="icon"
          title={copied ? 'Copied' : 'Copy report'}
          onClick={async () => {
            await navigator.clipboard.writeText(turn.answer)
            setCopied(true)
            setTimeout(() => setCopied(false), 1800)
          }}
        >
          {copied ? <Check /> : <Copy />}
        </button>
      </div>
    </section>
  )
}
