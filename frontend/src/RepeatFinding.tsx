import { useEffect, useState } from 'react'
import { ChevronDown, Lock, Search } from 'lucide-react'
import { api, type ResearchModel } from './api'
import { fileSize, type CodeWorker } from './generatedCode'
import { mentionsOf, repeatable } from './geoStudies'
import type { Inventory } from './libraryInput'
import { searchQuestion, type RepeatRequest, type StudyFinding } from './projectStudy'
import { useStudies } from './PublicDatasets'
import { SampleGroups, useGroups } from './SampleGroups'
import { confirmedOf } from './studyGroups'
import { bytes, MAX_BYTES, MAX_TABLES, openTables, tableTypes } from './tableFiles'
import type { ColumnPair, RepeatedFinding, ResearchReport, ResearchStep } from './taskSteps'
import { WorkerStatus } from './WorkerStatus'

export type RepeatChoice = {
  files: { name: string; size: number; file?: File; version?: string }[]
  finding: StudyFinding
  check: boolean
  remember: boolean
  groups?: ReturnType<typeof confirmedOf>
}

function Findings({ offer, chosen, choose, busy }: {
  offer: RepeatRequest
  chosen: number
  choose: (index: number) => void
  busy: boolean
}) {
  return (
    <fieldset className="code-scope repeat-findings" disabled={busy} aria-label="Which finding">
      {offer.findings.map((f, i) => (
        <label key={f.step + f.estimate}>
          <input type="radio" name="finding" checked={chosen === i} onChange={() => choose(i)} />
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
  )
}

// Look for a public study that could show whether a finding holds. The answer comes in a new chat.
export function FindStudy({ offer, model, busy, run, own, cancel }: {
  offer: RepeatRequest
  model: ResearchModel
  busy: boolean
  run: (question: string, finding: StudyFinding) => void
  // Use other data instead.
  own: () => void
  cancel: () => void
}) {
  const [chosen, choose] = useState(offer.chosen ?? 0)
  const suggested = (i: number) => searchQuestion(offer.asked, offer.findings[i].estimate, offer.files)
  const [question, edit] = useState(() => suggested(chosen))
  return (
    <form
      className="task-plan"
      aria-label="Find a public dataset"
      ref={(form) => form?.scrollIntoView({ block: 'nearest' })}
      onSubmit={(e) => {
        e.preventDefault()
        if (question.trim()) run(question.trim(), offer.findings[chosen])
      }}
    >
      <strong>Find a public dataset</strong>
      <p>Solvio looks in GEO, NCBI’s archive of gene expression studies, for other people in whom this finding can be checked.</p>
      <Findings
        offer={offer}
        chosen={chosen}
        busy={busy}
        choose={(i) => {
          // What the researcher wrote stays.
          if (question === suggested(chosen)) edit(suggested(i))
          choose(i)
        }}
      />
      <textarea
        autoFocus
        rows={5}
        maxLength={2000}
        aria-label="What the study should show"
        value={question}
        disabled={busy}
        onChange={(e) => edit(e.target.value)}
      />
      <p>
        <strong>Where your data goes.</strong> {model.model} receives this text
        {offer.studies.length > 0 && ' and the title of ' + offer.studies.join(' and ')} and turns it into search
        words. NCBI receives only those words, which the answer shows. No file and no result of yours is sent.
      </p>
      {busy ? (
        <p role="status">Sending…</p>
      ) : (
        <div className="task-actions">
          <button className="primary" type="submit" disabled={!question.trim()}>
            <Search size={15} /> Search GEO
          </button>
          <button className="link" type="button" onClick={own}>
            Use data that I have
          </button>
          <button className="link" type="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
    </form>
  )
}

// Choose the finding and the new data. The plan comes next, and nothing runs before it is fixed.
export function RepeatFinding({
  offer,
  model,
  reasoning,
  worker,
  publicData,
  refresh,
  busy,
  status,
  run,
  search,
  cancel,
}: {
  offer: RepeatRequest
  model: ResearchModel
  reasoning: string
  worker: { online: boolean; workers: CodeWorker[] }
  // Whether public studies can be used here.
  publicData: boolean
  refresh: () => Promise<unknown>
  busy: boolean
  status: string
  run: (choice: RepeatChoice) => void
  // Look for a public study instead.
  search?: (chosen: number) => void
  cancel: () => void
}) {
  const [files, setFiles] = useState<File[]>([])
  const [error, fail] = useState('')
  const [chosen, choose] = useState(offer.chosen ?? 0)
  const [check, setCheck] = useState(true)
  const [remember, setRemember] = useState(true)
  const { saved } = useStudies(publicData)
  const studies = repeatable(saved, offer.project, offer.studies)
  const [open, setOpen] = useState(!!offer.study)
  const [picked, pick] = useState('')
  const [tables, setTables] = useState<{ name: string; size: number; version: string }[]>()
  // A study that was named by its number is there once the list is.
  const key = picked || (offer.study && studies.find((s) => s.accession === offer.study)?.key) || ''
  const study = open ? studies.find((s) => s.key === key) : undefined
  const finding = offer.findings[chosen]
  const groups = useGroups(
    study && tables && {
      files: tables.map((f) => f.version),
      repeat: { project: offer.project, entry: offer.entry, step: finding.step, estimate: finding.estimate },
    },
    { route: model.id, reasoning, modelVersion: model.version, name: model.model },
  )
  const asked = 'Repeat this finding in other people: ' + finding.estimate
  // The groups belong to one finding and one study.
  const about = asked + ' · ' + key
  const settled = groups.settled(about) && groups.card
  useEffect(() => {
    setTables(undefined)
    if (!study) return
    let live = true
    fail('')
    api<Inventory>('files')
      .then((data) => {
        if (!live) return
        const found = mentionsOf(study.files, data, true)
        if (found.length < 2) throw Error('The files of this study are no longer in Files.')
        setTables(found.map((f) => ({ name: f.name, size: f.versions[0].size, version: f.versions[0].id })))
      })
      .catch((e) => live && fail((e as Error).message))
    return () => {
      live = false
    }
  }, [study?.key])
  const propose = () => void groups.send({ question: asked }, about)
  useEffect(() => {
    if (tables) propose()
  }, [tables, chosen])
  const large = bytes(files) > MAX_BYTES
  const ready = open ? !!tables && !!settled : files.length > 0 && !large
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
        if (!ready) return
        const base = { finding, check, remember }
        if (open) run({ ...base, files: tables!, groups: confirmedOf(groups.card!) })
        else run({ ...base, files: files.map((file) => ({ name: file.name, size: file.size, file })) })
      }}
    >
      <strong>Repeat a finding on new data</strong>
      <p>{offer.asked}</p>
      <Findings offer={offer} chosen={chosen} choose={choose} busy={busy || !!groups.work} />
      {publicData && (
        <fieldset className="code-scope" disabled={busy} aria-label="Which new data">
          <label>
            <input type="radio" name="source" checked={!open} onChange={() => setOpen(false)} />
            <span>
              <strong>Files that I upload</strong>
              <small>From other people, samples or experiments than {offer.files.join(', ')}</small>
            </span>
          </label>
          <label>
            <input type="radio" name="source" checked={open} onChange={() => setOpen(true)} />
            <span>
              <strong>A public study</strong>
              <small>From GEO, saved in Files. Solvio looks for samples that are also in the first data</small>
            </span>
          </label>
        </fieldset>
      )}
      {open ? (
        <>
          {studies.length > 0 && (
            <label className="method-file">
              <span>Study</span>
              <select value={key} disabled={busy || !!groups.work} onChange={(e) => pick(e.target.value)}>
                {!key && <option value="">Choose a study</option>}
                {studies.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.accession} · {s.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {search && (
            <p>
              {studies.length ? 'Is none of them right? ' : 'No other public study is in Files yet. '}
              <button className="link" type="button" disabled={busy} onClick={() => search(chosen)}>
                Find a public dataset
              </button>
            </p>
          )}
          {study && tables && (
            <SampleGroups groups={groups} model={model.model} question={asked} busy={busy} fresh={propose} />
          )}
        </>
      ) : (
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
      )}
      {!open && files.length > 0 && (
        <small>{files.map((f) => f.name + ' (' + fileSize(f.size) + ')').join(', ')}</small>
      )}
      {!open && large && <p role="alert">Use files of up to 50 MB in total.</p>}
      {error && <p role="alert">{error}</p>}
      <p>
        {model.model} writes a plan that repeats the first analysis as closely as the new {open ? 'study' : 'files'}{' '}
        {open ? 'allows' : 'allow'}. You check the plan and fix it. Only then does anything run, and nothing can change
        the plan after that. Solvio compares the two results by a rule that the plan states.
      </p>
      <p>
        <strong>Where your data goes.</strong> The new files go to the server and the worker. The model
        receives the first question, method and program, the column names and types of both sets of
        files, {open && 'what the study recorded about its samples, '}the labels in columns that hold only a few, the
        typical values and range of numeric columns, and later whatever the program prints or reports.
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
          <button className="primary" type="submit" disabled={!ready}>
            {open ? 'Use these groups and plan the repeat' : 'Plan the repeat'}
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
        <strong>{first.name}</strong> · first found in {(first.data ?? first.files).join(', ')}{' '}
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
              <th>{found.counted ?? 'Rows'} used</th>
              <th>Data</th>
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
