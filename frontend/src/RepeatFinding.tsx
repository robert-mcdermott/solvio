import { useState } from 'react'
import { ChevronDown, Lock } from 'lucide-react'
import type { ResearchModel } from './api'
import { fileSize, type CodeWorker } from './generatedCode'
import type { RepeatRequest, StudyFinding } from './projectStudy'
import { bytes, MAX_BYTES, MAX_TABLES, openTables, tableTypes } from './tableFiles'
import type { ColumnPair, RepeatedFinding, ResearchReport, ResearchStep } from './taskSteps'
import { WorkerStatus } from './WorkerStatus'

export type RepeatChoice = {
  files: File[]
  finding: StudyFinding
  check: boolean
  remember: boolean
}

// Choose the finding and the new data. The plan comes next, and nothing runs before it is fixed.
export function RepeatFinding({
  offer,
  model,
  worker,
  refresh,
  busy,
  status,
  run,
  cancel,
}: {
  offer: RepeatRequest
  model: ResearchModel
  worker: { online: boolean; workers: CodeWorker[] }
  refresh: () => Promise<unknown>
  busy: boolean
  status: string
  run: (choice: RepeatChoice) => void
  cancel: () => void
}) {
  const [files, setFiles] = useState<File[]>([])
  const [error, fail] = useState('')
  const [chosen, choose] = useState(0)
  const [check, setCheck] = useState(true)
  const [remember, setRemember] = useState(true)
  const large = bytes(files) > MAX_BYTES
  async function attach(picked: File[]) {
    fail('')
    try {
      const { tables } = await openTables(picked)
      if (tables.length > MAX_TABLES) throw Error('Use up to ' + MAX_TABLES + ' tables.')
      setFiles(tables)
    } catch (e) {
      setFiles([])
      fail((e as Error).message)
    }
  }
  return (
    <form
      className="task-plan"
      aria-label="Repeat a finding on new data"
      ref={(form) => form?.scrollIntoView({ block: 'nearest' })}
      onSubmit={(e) => {
        e.preventDefault()
        if (files.length && !large) run({ files, finding: offer.findings[chosen], check, remember })
      }}
    >
      <strong>Repeat a finding on new data</strong>
      <p>{offer.asked}</p>
      <fieldset className="code-scope repeat-findings" disabled={busy} aria-label="Which finding">
        {offer.findings.map((f, i) => (
          <label key={f.step + f.estimate}>
            <input
              type="radio"
              name="finding"
              checked={chosen === i}
              onChange={() => choose(i)}
            />
            <span>
              <strong>{f.estimate}</strong>
              <small>
                {f.shown}
                {f.main && ' · Main result'}
              </small>
            </span>
          </label>
        ))}
      </fieldset>
      <label className="method-file">
        <span>New data, from other people, samples or experiments than {offer.files.join(', ')}</span>
        <input
          autoFocus
          type="file"
          multiple
          accept={tableTypes}
          disabled={busy}
          onChange={(e) => {
            const picked = [...(e.target.files ?? [])]
            if (picked.length) void attach(picked)
          }}
        />
      </label>
      {files.length > 0 && (
        <small>{files.map((f) => f.name + ' (' + fileSize(f.size) + ')').join(', ')}</small>
      )}
      {large && <p role="alert">Use files of up to 50 MB in total.</p>}
      {error && <p role="alert">{error}</p>}
      <p>
        {model.model} writes a plan that repeats the first analysis as closely as the new files
        allow. You check the plan and fix it. Only then does anything run, and nothing can change the
        plan after that. Solvio compares the two results by a rule that the plan states.
      </p>
      <p>
        <strong>Where your data goes.</strong> The new files go to the server and the worker. The model
        receives the first question, method and program, the column names and types of both sets of
        files, the labels in columns that hold only a few, the typical values and range of numeric
        columns, and later whatever the program prints or reports.
      </p>
      <WorkerStatus workers={worker.workers} refresh={refresh} />
      {!worker.online && (
        <p role="alert">
          No worker is connected right now. You can plan the repeat, and it runs once one connects.
        </p>
      )}
      <label className="code-check">
        <input
          type="checkbox"
          checked={remember}
          disabled={busy}
          onChange={(e) => setRemember(e.target.checked)}
        />
        <span>
          <strong>Follow the project’s instructions</strong> · {model.model} also receives them, if
          there are any.
        </span>
      </label>
      <label className="code-check">
        <input
          type="checkbox"
          checked={check}
          disabled={busy}
          onChange={(e) => setCheck(e.target.checked)}
        />
        <span>
          <strong>Check the answer</strong> · Solvio runs the program again, tries it on copies with a
          shuffled outcome, and compares it with a second program written without seeing the first.
        </span>
      </label>
      {busy ? (
        <p role="status">{status || 'Sending…'}</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!files.length || large}>
            Plan the repeat
          </button>
          <button className="link" type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
    </form>
  )
}

function Columns({ pairs }: { pairs: ColumnPair[] }) {
  return (
    <div className="table-wrap">
      <table className="repeat-columns">
        <thead>
          <tr>
            <th>Column at first</th>
            <th>Column now</th>
            <th>Note</th>
          </tr>
        </thead>
        <tbody>
          {pairs.map((c, i) => (
            <tr key={i}>
              <td>{c.first || 'Not used'}</td>
              <td>{c.now}</td>
              <td>{c.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const moment = (at: string) =>
  new Date(at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

// The plan of a repeat. It can be changed until the researcher fixes it.
export function RepeatPlan({
  repeat,
  step,
  busy,
  fix,
  openChat,
}: {
  repeat: RepeatedFinding
  step: ResearchStep
  busy: boolean
  // Absent once the plan is fixed, and for readers.
  fix?: (question: string) => void
  openChat?: (chat: string, run: string) => void
}) {
  const [question, edit] = useState(step.question)
  const { first, columns = [], differs = [], notes = [] } = repeat
  const setup = (
    <>
      {columns.length > 0 && <Columns pairs={columns} />}
      {differs.length > 0 && (
        <div className="data-notes" role="note" aria-label="What differs from the first analysis">
          <strong>What differs from the first analysis</strong>
          <ul>
            {differs.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>
      )}
      <p>
        <strong>The verdict.</strong> {repeat.rule}
      </p>
      {repeat.chance && <p>{repeat.chance}</p>}
      {notes.map((n) => (
        <p key={n}>{n}</p>
      ))}
    </>
  )
  return (
    <div className="repeat-plan">
      <p>
        <strong>{first.name}</strong> · first found in {first.files.join(', ')}{' '}
        {openChat && (
          <button className="link" onClick={() => openChat(first.thread, first.entry)}>
            Open the first answer
          </button>
        )}
      </p>
      {fix ? (
        <form
          className="research-plan"
          onSubmit={(e) => {
            e.preventDefault()
            if (question.trim().length >= 12) fix(question.trim())
          }}
        >
          <textarea
            rows={4}
            maxLength={2000}
            aria-label="The analysis that will run"
            value={question}
            disabled={busy}
            onChange={(e) => edit(e.target.value)}
          />
          {setup}
          <p>
            Check that the columns, labels and units match. Nothing has run yet. Once you fix the
            plan, it can’t be changed.
          </p>
          <div className="task-actions">
            <button className="primary" type="submit" disabled={busy || question.trim().length < 12}>
              <Lock size={15} /> Fix the plan and run it
            </button>
          </div>
        </form>
      ) : (
        <details className="trace">
          <summary>
            <ChevronDown size={15} />{' '}
            {repeat.fixed ? 'Plan fixed on ' + moment(repeat.fixed) : 'The plan'}
          </summary>
          <p>{step.question}</p>
          {setup}
        </details>
      )}
    </div>
  )
}

// The verdict above the report, with both results.
export function RepeatResult({
  found,
  openChat,
}: {
  found: NonNullable<ResearchReport['repeat']>
  openChat?: (chat: string, run: string) => void
}) {
  return (
    <div className="repeat-result" data-verdict={found.verdict}>
      <p>
        <strong>{found.label}.</strong> {found.text}
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{found.name}</th>
              <th>Result</th>
              <th>Rows used</th>
              <th>Files</th>
            </tr>
          </thead>
          <tbody>
            {found.rows.map((r, i) => (
              <tr key={r.source}>
                <td>
                  {i === 0 && openChat ? (
                    <button className="link" onClick={() => openChat(found.thread, found.entry)}>
                      {r.source}
                    </button>
                  ) : (
                    r.source
                  )}
                </td>
                <td>{r.shown}</td>
                <td>{found.used[i].toLocaleString('en')}</td>
                <td>{found.files[i].join(', ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details className="trace">
        <summary>
          <ChevronDown size={15} /> Plan fixed on {moment(found.fixed)}
        </summary>
        <p>{found.rule}</p>
        <Columns pairs={found.columns} />
        {[...found.differs, ...found.notes].map((n) => (
          <p key={n}>{n}</p>
        ))}
      </details>
    </div>
  )
}
