import { useContext, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from 'react'
import { ArrowLeft, ArrowUpRight, Check, Database, FolderInput, Library, MessageCircle, RefreshCw, Repeat2, X } from 'lucide-react'
import { api, type Turn, type Workspace } from './api'
import { Modal } from './Dialogs'
import { sizeText } from './fileSpaces'
import type { Entry, Inventory } from './libraryInput'
import { OpenPlace } from './PaperValues'
import {
  amount,
  copyShare,
  dayText,
  defaultFolder,
  factName,
  factText,
  mentionsOf,
  stageText,
  studiesHeading,
  studyFacts,
  studyGaps,
  studyNumber,
  studyPill,
  studyReason,
  tableText,
  valuesText,
  type DatasetOrigin,
  type FoundStudy,
  type SavedStudy,
  type Study,
  type StudyAnswer,
  type StudyCopy,
  type StudyList,
} from './geoStudies'
import './files-page.css'
import './papers.css'
import './datasets.css'

const problemOf = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong. Try again.')

// The studies in Files and those on their way. One list for the chat, the panel and the Files page.
let list: StudyList | undefined
let timer = 0
let asked = 0
const listeners = new Set<() => void>()
function take(next: StudyList) {
  list = next
  clearTimeout(timer)
  if (next.copies.some((c) => c.state === 'waiting') && listeners.size)
    timer = window.setTimeout(() => void refresh(), 1500)
  for (const tell of listeners) tell()
}
async function refresh() {
  const n = ++asked
  try {
    const next = await api<StudyList>('public-datasets/copies')
    // A change that was sent later knows more.
    if (n === asked) take(next)
  } catch {
    // The list stays as it is. An action that fails says so itself.
    clearTimeout(timer)
    if (listeners.size && list?.copies.some((c) => c.state === 'waiting'))
      timer = window.setTimeout(() => void refresh(), 6000)
  }
}
async function change(path: string, method: string, data?: unknown) {
  asked++
  const next = await api<StudyList & { copy?: string }>(path, method, data)
  asked++
  take(next)
  return next
}
function subscribe(tell: () => void) {
  listeners.add(tell)
  if (listeners.size === 1) void refresh()
  return () => {
    listeners.delete(tell)
    if (!listeners.size) clearTimeout(timer)
  }
}
const nothing: StudyList = { copies: [], saved: [] }
export const useStudies = (on = true) =>
  useSyncExternalStore(on ? subscribe : () => () => {}, () => (on ? list : undefined) ?? nothing)

const home = (ws: Workspace) => (ws.lab ? 'Lab files' : 'My files')
const spaceName = (ws: Workspace, project: string | null) =>
  project && project !== 'lab' ? (ws.projects.find((p) => p.id === project)?.title ?? 'Project') : home(ws)
const placeName = (ws: Workspace, at: { project: string | null; folder: string }) =>
  [spaceName(ws, at.project), ...at.folder.split('/')].filter(Boolean).join(' / ')

function StudyRow({ study: s, saved, now, reading, open }: {
  study: FoundStudy
  saved: boolean
  now?: boolean
  reading?: boolean
  open?: () => void
}) {
  const pill = studyPill(s, saved)
  const why = studyReason(s)
  return (
    <li>
      <button type="button" aria-current={now || undefined} disabled={reading || !open} onClick={open}>
        {s.state === 'waiting' && reading ? (
          <span className="paper-spin" aria-label="Reading" />
        ) : (
          <Database size={17} aria-hidden="true" />
        )}
        <span>
          <b>{s.title}</b>
          <small>{studyFacts(s)}</small>
          {why && <span className="study-why">{why}</span>}
        </span>
        {pill && (
          <span className="study-pill" data-look={pill.look}>
            {pill.text}
          </span>
        )}
      </button>
    </li>
  )
}

/** The studies of a report in which its finding could be checked. */
export function StudiesToCheck({ studies, model }: { studies: (FoundStudy & { turn: string })[]; model: string }) {
  const { saved } = useStudies()
  const open = useContext(OpenPlace)
  return (
    <section className="studies" aria-label="Public studies to check this in">
      <h3>Public studies to check this in</h3>
      <ul>
        {studies.map((s) => (
          <StudyRow
            key={s.accession}
            study={s}
            saved={saved.some((x) => x.accession === s.accession)}
            open={open && (() => open({ turn: s.turn, source: s.source }))}
          />
        ))}
      </ul>
      <p className="fine">
        {model} judged them from what their authors recorded in GEO. They weren’t analysed for this report, and some of
        their people may also be in the data used here. Open one to look at its samples and save it to Files. You can
        then repeat the finding on it from the study record.
      </p>
    </section>
  )
}

/** The studies that a question found, with the reason why each one fits or doesn't. */
export function StudiesFound({ turn, open, opened }: {
  turn: Turn
  // Shows a study beside the chat.
  open: (index: number) => void
  opened?: number
}) {
  const found = turn.plan.datasets
  const { saved } = useStudies(turn.status !== 'running')
  if (!found?.studies.length) return null
  const reading = turn.status === 'running'
  return (
    <section className="studies" aria-label="Public datasets">
      <h4>{studiesHeading(found)}</h4>
      <ul>
        {found.studies.map((s) => (
          <StudyRow
            key={s.accession}
            study={s}
            saved={saved.some((x) => x.accession === s.accession)}
            now={opened === s.source - 1}
            reading={reading}
            open={() => open(s.source - 1)}
          />
        ))}
      </ul>
      {!reading && (
        <p className="fine">
          {found.unjudged
            ? turn.model + ' didn’t say which of them fit. Open a study to check its samples yourself.'
            : turn.model + ' judged the fit from the sample descriptions, and a program counted the samples. Solvio copies nothing until you save a study.'}
        </p>
      )}
    </section>
  )
}

// Asks for the record of a study until the worker has read it.
function useStudy(accession: string) {
  const [answer, setAnswer] = useState<StudyAnswer>()
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    let wait = 0
    setAnswer(undefined)
    setProblem('')
    async function look(tries: number) {
      try {
        const next = await api<StudyAnswer>('public-datasets/' + accession)
        if (!live) return
        setAnswer(next)
        if (next.state !== 'reading') return
        if (tries < 60) wait = window.setTimeout(() => void look(tries + 1), tries < 5 ? 1000 : 2500)
        else setProblem('NCBI is slow at the moment. Try again later.')
      } catch (e) {
        if (live) setProblem(problemOf(e))
      }
    }
    void look(0)
    return () => {
      live = false
      clearTimeout(wait)
    }
  }, [accession, attempt])
  return { answer, problem, again: () => setAttempt((n) => n + 1) }
}

function Facts({ study }: { study: Study }) {
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Recorded facts">
      <table className="study-facts">
        <thead>
          <tr>
            <th>Fact</th>
            <th>What it says</th>
          </tr>
        </thead>
        <tbody>
          {study.facts.map((f) => (
            <tr key={f.name}>
              <td>{factName(f)}</td>
              <td>{factText(f, study.count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Samples({ study }: { study: Study }) {
  const [rows, setRows] = useState(study.rows)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  async function all() {
    setBusy(true)
    setProblem('')
    try {
      const next = await api<StudyAnswer>('public-datasets/' + study.accession + '?rows=all')
      if (next.state === 'ready') setRows(next.study.rows)
    } catch (e) {
      setProblem(problemOf(e))
    }
    setBusy(false)
  }
  return (
    <>
      <div className="table-wrap study-samples" tabIndex={0} role="region" aria-label="Samples">
        <table>
          <thead>
            <tr>
              {study.columns.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row[0]}>
                {row.map((cell, i) => (
                  <td key={i} title={cell.length > 60 ? cell : undefined}>
                    {cell || <span className="muted">blank</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fine">
        {rows.length < study.count
          ? 'The first ' + rows.length + ' of ' + amount(study.count, 'sample') + '. '
          : 'All ' + amount(study.count, 'sample') + '. '}
        {rows.length < study.count && (
          <button type="button" className="link" disabled={busy} onClick={() => void all()}>
            {busy ? 'Loading…' : 'Show all'}
          </button>
        )}{' '}
        These are the authors’ own words.
      </p>
      {problem && <p role="alert">{problem}</p>}
    </>
  )
}

function Overview({ study, found }: { study: Study; found?: FoundStudy }) {
  const pill = found && studyPill(found)
  const gaps = studyGaps(study)
  const reason = found && [studyReason(found), !found.said && found.note].filter(Boolean).join(' ')
  return (
    <>
      {study.problem ? (
        <p className="study-fit" data-look="warn">
          <b>Can’t be used.</b> {study.problem}
        </p>
      ) : (
        pill &&
        reason && (
          <p className="study-fit" data-look={pill.look}>
            <b>{pill.text}.</b> {reason}
          </p>
        )
      )}
      {study.tooLarge && (
        <p className="study-fit" data-look="warn">
          The values are larger than this server allows, so the study can’t be saved.
        </p>
      )}
      <dl className="study-about">
        <dt>Samples</dt>
        <dd>
          {study.count.toLocaleString('en-US')}
          {study.organisms.length > 0 && ', ' + study.organisms.join(', ')}
        </dd>
        <dt>Measured</dt>
        <dd>{[study.kinds.join('; '), study.platforms.join(', ')].filter(Boolean).join(' · ')}</dd>
        <dt>Table of values</dt>
        <dd>
          {tableText(study)}
          {study.size > 0 && ' · ' + sizeText(study.size)}
        </dd>
        <dt>Paper</dt>
        <dd>
          {study.pubmed.length
            ? study.pubmed.map((id) => (
                <a key={id} className="link" target="_blank" rel="noreferrer" href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'}>
                  PMID {id}
                </a>
              ))
            : 'None named in the record'}
        </dd>
        <dt>Public since</dt>
        <dd>{dayText(study.released)}</dd>
      </dl>
      {gaps.map((text) => (
        <p key={text}>{text}</p>
      ))}
      <h3>Recorded for the samples</h3>
      {study.facts.length ? <Facts study={study} /> : <p>The authors recorded nothing that tells the samples apart.</p>}
      {study.summary && (
        <>
          <h3>Summary by the authors</h3>
          <p>{study.summary}</p>
        </>
      )}
      {study.design && (
        <>
          <h3>Design</h3>
          <p>{study.design}</p>
        </>
      )}
    </>
  )
}

/** A public study beside the chat or the Files page: its samples, what is recorded, and saving it. */
export function DatasetPanel({ accession, title, found, moment, ws, project, write, all, back, ask, repeat, openFile, close }: {
  accession: string
  title?: string
  // What the chat found out about it.
  found?: FoundStudy
  // Changes when someone opens the study again.
  moment?: unknown
  ws: Workspace
  // The project of the chat, which is suggested first.
  project: string | null
  write: boolean
  // Lists all sources of the answer.
  all?: () => void
  // Goes back to the paper that names the study.
  back?: () => void
  ask?: (files: Entry[]) => void
  // Repeats the finding of this chat on the study, once it is in Files.
  repeat?: () => Promise<void>
  openFile: (id: string) => void
  close: () => void
}) {
  const panel = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const trigger = useRef<Element | null>(null)
  const [tab, setTab] = useState<'about' | 'samples'>('about')
  const { answer, problem, again } = useStudy(accession)
  const study = answer?.state === 'ready' ? answer.study : undefined
  useEffect(() => setTab('about'), [accession])
  // Remember what opened the panel, so that closing it goes back there.
  useEffect(() => {
    if (!panel.current?.contains(document.activeElement)) {
      trigger.current = document.activeElement
      heading.current?.focus({ preventScroll: true })
    }
  }, [accession, moment])
  useEffect(
    () => () => {
      const from = trigger.current
      if (from instanceof HTMLElement && from.isConnected) from.focus({ preventScroll: true })
    },
    [],
  )
  return (
    <aside ref={panel} className="paper-reader dataset-panel" aria-label={'Dataset ' + accession}>
      <header>
        <div className="paper-head">
          <span className="paper-number">
            <Database size={15} aria-hidden="true" />
          </span>
          <div>
            <h2 ref={heading} tabIndex={-1}>
              {study?.title ?? title ?? accession}
            </h2>
            <p className="fine">{[accession, answer?.state === 'ready' && 'Read at GEO on ' + dayText(answer.read.slice(0, 10))].filter(Boolean).join(' · ')}</p>
          </div>
          <button type="button" className="icon" title="Close dataset" onClick={close}>
            <X />
          </button>
        </div>
        <div className="paper-links">
          <span className="paper-tabs" role="group" aria-label="View">
            {(['about', 'samples'] as const).map((name) => (
              <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>
                {name === 'about' ? 'Overview' : 'Samples'}
              </button>
            ))}
          </span>
          <a
            className="link"
            target="_blank"
            rel="noreferrer"
            href={'https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=' + accession}
          >
            Open at NCBI
            <ArrowUpRight size={15} />
          </a>
          {back && (
            <button type="button" className="link" onClick={back}>
              <ArrowLeft size={15} />
              Back to the paper
            </button>
          )}
          {all && (
            <button type="button" className="link" onClick={all}>
              <Library size={15} />
              All sources
            </button>
          )}
        </div>
      </header>
      <div className="paper-text" tabIndex={0} role="region" aria-label={tab === 'about' ? 'Overview' : 'Samples'}>
        {problem || answer?.state === 'failed' ? (
          <p role="alert">
            {problem || (answer?.state === 'failed' && answer.problem)}{' '}
            <button type="button" className="link" onClick={again}>
              Try again
            </button>
          </p>
        ) : !study ? (
          <p role="status">Reading the record at NCBI…</p>
        ) : tab === 'about' ? (
          <Overview study={study} found={found} />
        ) : (
          <Samples key={accession} study={study} />
        )}
      </div>
      {study && <SaveBar study={study} ws={ws} project={project} write={write} ask={ask} repeat={found?.first ? undefined : repeat} openFile={openFile} />}
    </aside>
  )
}

function Bar({ share, name }: { share: number; name: string }) {
  return (
    <span className="file-bar" role="progressbar" aria-label={name} aria-valuemin={0} aria-valuemax={100} aria-valuenow={share}>
      <i style={{ width: share + '%' }} />
    </span>
  )
}

// Where a study is saved, how far it is, or the button that saves it.
function SaveBar({ study, ws, project, write, ask, repeat, openFile }: {
  study: Study
  ws: Workspace
  project: string | null
  write: boolean
  ask?: (files: Entry[]) => void
  repeat?: () => Promise<void>
  openFile: (id: string) => void
}) {
  const { copies, saved } = useStudies()
  const [asking, setAsking] = useState(false)
  const [problem, setProblem] = useState('')
  const here = saved.filter((s) => s.accession === study.accession)
  const mine = copies.filter((c) => c.accession === study.accession)
  const busy = mine.find((c) => c.state === 'waiting')
  const failed = mine.find((c) => c.state === 'failed')
  const may = !!ws.publicDatasets?.save && write
  if (!may && !here.length)
    return study.problem ? null : (
      <div className="study-bar">
        <p>{ws.publicDatasets?.save ? 'You can read files here, but not add any.' : 'Public datasets can’t be saved on this server.'}</p>
      </div>
    )
  if (study.problem && !here.length) return null
  async function start(s: SavedStudy) {
    setProblem('')
    try {
      ask!(mentionsOf(s.files, await api<Inventory>('files'), !!ws.generatedCode?.enabled))
    } catch (e) {
      setProblem(problemOf(e))
    }
  }
  return (
    <div className="study-bar">
      {busy ? (
        <CopyState copy={busy} />
      ) : (
        <>
          {failed && (
            <p role="alert" className="study-trouble">
              {failed.problem}
            </p>
          )}
          {here.length > 0 ? (
            <>
              <p>
                <Check size={15} aria-hidden="true" /> In{' '}
                <button type="button" className="link" onClick={() => openFile(here[0].files[0].file)}>
                  {placeName(ws, here[0])}
                </button>
                {here.length > 1 && ' and ' + amount(here.length - 1, 'other place')}
              </p>
              {may && !study.problem && (
                <button type="button" className="link" onClick={() => setAsking(true)}>
                  {ws.projects.length ? 'Save elsewhere' : 'Save again'}
                </button>
              )}
              {ask && (
                <button type="button" className="subtle" onClick={() => void start(here[0])}>
                  <MessageCircle /> Ask about it
                </button>
              )}
              {repeat && here.some((s) => !s.project || s.project === 'lab' || s.project === project) && (
                <button
                  type="button"
                  className="primary"
                  onClick={() => {
                    setProblem('')
                    repeat().catch((e) => setProblem(problemOf(e)))
                  }}
                >
                  <Repeat2 /> Repeat the finding on it
                </button>
              )}
            </>
          ) : (
            <>
              <p>{sizeText(study.size)} to copy from NCBI. Large tables take a few minutes.</p>
              <button type="button" className="primary" disabled={study.tooLarge} onClick={() => setAsking(true)}>
                <FolderInput /> {failed ? 'Try again' : 'Save to Files'}
              </button>
            </>
          )}
          {problem && <p role="alert">{problem}</p>}
        </>
      )}
      {asking && (
        <SaveStudy study={study} ws={ws} project={failed ? failed.project : project} close={() => setAsking(false)} />
      )}
    </div>
  )
}

/** Asks in which space a study goes. Its folder is always the same, so that people find it. */
function SaveStudy({ study, ws, project, close }: {
  study: Pick<Study, 'accession' | 'tables' | 'count' | 'size'> & Partial<Study>
  ws: Workspace
  project: string | null
  close: () => void
}) {
  const [at, setAt] = useState(project && ws.projects.some((p) => p.id === project) ? project : '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { saved } = useStudies()
  const folder = defaultFolder(study.accession)
  const space = at || (ws.lab ? 'lab' : null)
  const there = saved.some((s) => s.accession === study.accession && s.project === space && s.folder === folder)
  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await change('public-datasets/copies', 'POST', { accession: study.accession, project: space })
      close()
    } catch (problem) {
      setError(problemOf(problem))
      setBusy(false)
    }
  }
  return (
    <Modal title={'Save ' + study.accession + ' to Files'} close={close}>
      <form className="file-ask" onSubmit={(e) => void save(e)}>
        <p>
          Solvio copies {sizeText(study.size)} from NCBI and saves{' '}
          {study.tables.length > 1 ? 'two tables for each kind of chip' : 'two tables'}: one row per sample, and one row
          per gene or probe. You can leave this page meanwhile.
        </p>
        <label>
          Space
          <select value={at} onChange={(e) => setAt(e.target.value)}>
            <option value="">{home(ws)}</option>
            {ws.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
        <p>
          <small>
            Folder: {folder}.{' '}
            {there
              ? 'The study is already there. A changed table becomes a new version, and the earlier one stays.'
              : ws.lab && !at
                ? 'Everyone in ' + ws.lab.name + ' can use it.'
                : ''}
          </small>
        </p>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={busy}>
            {busy ? 'Starting…' : 'Save'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

function CopyState({ copy }: { copy: StudyCopy }) {
  const [problem, setProblem] = useState('')
  const share = copyShare(copy)
  return (
    <div className="study-copy">
      <p role="status">
        {stageText(copy)}
        {share !== undefined && ' · ' + sizeText(copy.done) + ' of ' + sizeText(copy.size)}
      </p>
      {share !== undefined && <Bar share={share} name={'Copying ' + copy.accession} />}
      <button
        type="button"
        className="link"
        aria-label={'Cancel saving ' + copy.accession}
        onClick={() => void change('public-datasets/copies/' + copy.id, 'DELETE').catch((e) => setProblem(problemOf(e)))}
      >
        Cancel
      </button>
      {problem && <p role="alert">{problem}</p>}
    </div>
  )
}

/** Studies on their way to Files, and those that couldn't be saved, on the Files page. */
export function StudyCopies({ ws, changed }: { ws: Workspace; changed: () => void }) {
  const { copies } = useStudies(!!ws.publicDatasets)
  const [problem, setProblem] = useState('')
  const finished = copies.filter((c) => c.state === 'ready').map((c) => c.id).join(' ')
  const before = useRef<string>(undefined)
  const tell = useRef(changed)
  tell.current = changed
  useEffect(() => {
    // The files of a study that was saved meanwhile are not on the page yet.
    if (before.current !== undefined && finished !== before.current) tell.current()
    before.current = finished
  }, [finished])
  const shown = copies.filter((c) => c.state !== 'ready')
  if (!shown.length) return null
  const act = (run: Promise<unknown>) => {
    setProblem('')
    run.catch((e) => setProblem(problemOf(e)))
  }
  return (
    <section className="file-uploads" aria-label="Public datasets being saved">
      {shown.map((c) => {
        const share = copyShare(c)
        return (
          <div className={'file-upload' + (c.state === 'failed' ? ' halted' : '')} key={c.id}>
            <div>
              <b>{c.accession}</b> <small>to {placeName(ws, c)}</small>
              {share !== undefined && <Bar share={share} name={'Copying ' + c.accession} />}
              <small role="status">
                {c.state === 'failed'
                  ? c.problem
                  : stageText(c) + (share !== undefined ? ' · ' + sizeText(c.done) + ' of ' + sizeText(c.size) : '')}
              </small>
            </div>
            {c.state === 'failed' && (
              <button
                type="button"
                className="subtle"
                aria-label={'Try again ' + c.accession}
                onClick={() =>
                  act(change('public-datasets/copies', 'POST', { accession: c.accession, project: c.project, folder: c.folder }))
                }
              >
                <RefreshCw /> Try again
              </button>
            )}
            <button
              type="button"
              className="icon"
              aria-label={(c.state === 'failed' ? 'Remove the message about ' : 'Cancel saving ') + c.accession}
              title={c.state === 'failed' ? 'Remove this message' : 'Cancel'}
              onClick={() => act(change('public-datasets/copies/' + c.id, 'DELETE'))}
            >
              <X />
            </button>
          </div>
        )
      })}
      {problem && <p role="alert">{problem}</p>}
    </section>
  )
}

/** Asks for a GEO number, on the Files page. */
export function AddDataset({ look, close }: { look: (accession: string) => void; close: () => void }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  return (
    <Modal title="Add public dataset" close={close}>
      <form
        className="file-ask"
        onSubmit={(e) => {
          e.preventDefault()
          const accession = studyNumber(text)
          if (!accession) return setError('Use a GEO number such as GSE18732, or the address of its page.')
          look(accession)
        }}
      >
        <p>Gene expression studies from NCBI’s public archive GEO. You see the samples before anything is saved.</p>
        <label>
          GEO number
          <input
            required
            maxLength={300}
            placeholder="GSE18732"
            value={text}
            aria-invalid={!!error}
            onChange={(e) => {
              setText(e.target.value)
              setError('')
            }}
          />
        </label>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <p>
          <small>To search by topic, ask in a chat, for example “Is there a public dataset of airway cells from smokers?”</small>
        </p>
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary">Look it up</button>
        </footer>
      </form>
    </Modal>
  )
}

/** Where a saved table came from, in the details of its file. */
export function DatasetFacts({ from, at, sha256, show }: {
  from: DatasetOrigin
  // The space and folder of the file, if a newer version can be added there.
  at?: { project: string | null; folder: string }
  sha256: string
  show?: (accession: string) => void
}) {
  const { copies } = useStudies(!!at)
  const [problem, setProblem] = useState('')
  const [asked, setAsked] = useState('')
  const copy = copies.find((c) => c.id === asked)
  const added = copy?.result?.files.some((f) => f.new)
  async function check() {
    setProblem('')
    try {
      const next = await change('public-datasets/copies', 'POST', { accession: from.accession, ...at })
      setAsked(next.copy ?? '')
    } catch (e) {
      setProblem(problemOf(e))
    }
  }
  return (
    <>
      <dl>
        <div>
          <dt>Study</dt>
          <dd>
            {from.title}{' '}
            {show && (
              <button type="button" className="link" onClick={() => show(from.accession)}>
                Show the study
              </button>
            )}
          </dd>
        </div>
        <div>
          <dt>GEO</dt>
          <dd>
            <a className="link" target="_blank" rel="noreferrer" href={from.url}>
              {from.accession}
            </a>
            {from.platform && (from.source === 'matrix' ? ', chip ' : ', platform ') + from.platform}
          </dd>
        </div>
        <div>
          <dt>Cite</dt>
          <dd>
            {from.pubmed.length
              ? from.pubmed.map((id) => (
                  <a key={id} className="link" target="_blank" rel="noreferrer" href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'}>
                    PMID {id}
                  </a>
                ))
              : 'The record names no paper. Cite the GEO number.'}
          </dd>
        </div>
        {from.table === 'values' && (
          <div>
            <dt>Values</dt>
            <dd>{valuesText(from)}</dd>
          </div>
        )}
        {from.lacking > 0 && (
          <div>
            <dt>Gaps</dt>
            <dd>{amount(from.lacking, 'sample')} without values</dd>
          </div>
        )}
        <div>
          <dt>Copied</dt>
          <dd>
            {dayText(from.read)}
          </dd>
        </div>
        <div>
          <dt>Checksum</dt>
          <dd>
            <code>{sha256}</code>
          </dd>
        </div>
      </dl>
      {at && (
        <p role="status">
          {copy?.state === 'waiting' ? (
            stageText(copy)
          ) : copy?.state === 'failed' ? (
            copy.problem
          ) : copy ? (
            added ? 'GEO has changed this study. The new version is saved.' : 'GEO still has the same tables.'
          ) : (
            <button type="button" className="link" onClick={() => void check()}>
              Check for a new version
            </button>
          )}
          {problem && ' ' + problem}
        </p>
      )}
    </>
  )
}

