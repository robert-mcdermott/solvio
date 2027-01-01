import { Fragment, useContext, useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, ArrowUpRight, Check, Database, FolderInput, Library, MessageCircle, RefreshCw, Repeat2, X } from 'lucide-react'
import { api, type Turn, type Workspace } from './api'
import { Modal } from './Dialogs'
import { sizeText } from './fileSpaces'
import type { Entry, Inventory } from './libraryInput'
import { OpenPlace } from './PaperValues'
import {
  afterSaving,
  amount,
  cancerGenes,
  collectionOf,
  copyShare,
  dayText,
  defaultFolder,
  factName,
  factText,
  genesIn,
  measuredText,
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
  type Collection,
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
/** Reads the list again, for example after files were deleted. */
export async function refresh() {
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
export async function change(path: string, method: string, data?: unknown) {
  asked++
  try {
    const next = await api<StudyList & { copy?: string }>(path, method, data)
    asked++
    take(next)
    return next
  } catch (e) {
    // The list can be why it failed, and an answer on its way was no longer waited for.
    void refresh()
    throw e
  }
}
let soon = false
function subscribe(tell: () => void) {
  listeners.add(tell)
  // Files can have changed since the list was read. Parts that open together ask once.
  if (!soon) {
    soon = true
    queueMicrotask(() => {
      soon = false
      if (listeners.size) void refresh()
    })
  }
  return () => {
    listeners.delete(tell)
    if (!listeners.size) clearTimeout(timer)
  }
}
const nothing: StudyList = { copies: [], saved: [] }
export const useStudies = (on = true) =>
  useSyncExternalStore(on ? subscribe : () => () => {}, () => (on ? list : undefined) ?? nothing)

// Where a study can be seen before its record is here.
const pageOf = (accession: string) =>
  ({
    GEO: 'https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=' + accession,
    cBioPortal: 'https://www.cbioportal.org/study/summary?id=' + accession,
    CELLxGENE: 'https://cellxgene.cziscience.com/e/' + accession + '.cxg/',
  })[collectionOf(accession) ?? 'GEO']

// A dataset of single cells has no number that a reader knows.
const nameOf = (c: StudyCopy) => (collectionOf(c.accession) === 'CELLxGENE' ? c.title || 'Single-cell dataset' : c.accession)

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
        {model} judged them from what their authors recorded. They weren’t analysed for this report, and some of
        their people may also be in the data used here. Open one to look at its samples and save it to Files.{' '}
        {afterSaving(studies.map((s) => s.accession))}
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
        else setProblem((collectionOf(accession) ?? 'The service') + ' is slow at the moment. Try again later.')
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
              <td>{factText(f, study.count, study.unit)}</td>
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
  // A donor who gave several tissues has a row for each.
  const noun = study.unit === 'donor' ? 'row' : 'sample'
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
            {rows.map((row, n) => (
              <tr key={study.unit === 'donor' ? n : row[0]}>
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
          ? 'The first ' + rows.length + ' of ' + amount(study.count, noun) + '. '
          : 'All ' + amount(study.count, noun) + '. '}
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
        {study.donors ? (
          <>
            <dt>Donors</dt>
            <dd>{[amount(study.donors, 'donor'), ...study.organisms].join(', ')}</dd>
            <dt>Cells</dt>
            <dd>
              {(study.cells ?? 0).toLocaleString('en-US')}
              {study.copy && '. All of them are also in another dataset of CELLxGENE.'}
            </dd>
          </>
        ) : (
          <>
            <dt>Samples</dt>
            <dd>{[study.count.toLocaleString('en-US'), ...study.organisms].join(', ')}</dd>
          </>
        )}
        <dt>Measured</dt>
        <dd>
          {study.measured
            ? measuredText(study) || 'Only what is recorded about the samples'
            : [study.kinds.join('; '), study.platforms.join(', ')].filter(Boolean).join(' · ')}
        </dd>
        {study.group && (
          <>
            <dt>Collection</dt>
            <dd>{study.group}</dd>
          </>
        )}
        <dt>{study.collection === 'CELLxGENE' ? 'File' : 'Table of values'}</dt>
        <dd>
          {tableText(study)}
          {study.size > 0 && ' · ' + sizeText(study.size)}
        </dd>
        <dt>Paper</dt>
        <dd>
          <PaperOf study={study}>None named in the record</PaperOf>
        </dd>
        {study.released && (
          <>
            <dt>{study.collection === 'cBioPortal' ? 'In cBioPortal since' : 'Public since'}</dt>
            <dd>{dayText(study.released)}</dd>
          </>
        )}
      </dl>
      {gaps.map((text) => (
        <p key={text}>{text}</p>
      ))}
      <h3>Recorded for the {study.unit}s</h3>
      {study.facts.length ? <Facts study={study} /> : <p>The authors recorded nothing that tells the {study.unit}s apart.</p>}
      {!!study.often?.length && <Often genes={study.often} />}
      {!!study.cellTypes?.length && <CellTypes types={study.cellTypes} />}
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

// How to cite a study: the number of its paper, or its DOI.
function PaperOf({ study, children }: {
  study: { pubmed: string[]; paper?: string; doi?: string }
  // What is said if there is no paper.
  children: string
}) {
  const { pubmed, paper, doi } = study
  if (!pubmed.length && !doi) return paper || children
  return (
    <>
      {paper && paper + ' '}
      {pubmed.map((id, i) => (
        <Fragment key={id}>
          {i > 0 && ', '}
          <a className="link" target="_blank" rel="noreferrer" href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'}>
            PMID {id}
          </a>
        </Fragment>
      ))}
      {!pubmed.length && (
        <a className="link" target="_blank" rel="noreferrer" href={'https://doi.org/' + doi}>
          doi:{doi}
        </a>
      )}
    </>
  )
}

function Few<T>({ all, most, noun, children }: { all: T[]; most: number; noun: string; children: (few: T[]) => ReactNode }) {
  const [every, setEvery] = useState(false)
  return (
    <>
      {children(every ? all : all.slice(0, most))}
      {all.length > most && (
        <p className="fine">
          <button type="button" className="link" onClick={() => setEvery(!every)}>
            {every ? 'Show fewer' : 'Show ' + amount(all.length, noun)}
          </button>
        </p>
      )}
    </>
  )
}

function Often({ genes }: { genes: [string, number, number][] }) {
  return (
    <>
      <h3>Often mutated here</h3>
      <Few all={genes} most={8} noun="gene">
        {(few) => (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Often mutated genes">
            <table className="study-facts">
              <thead>
                <tr>
                  <th>Gene</th>
                  <th className="number">With a mutation</th>
                  <th className="number">Tested</th>
                </tr>
              </thead>
              <tbody>
                {few.map(([gene, n, tested]) => (
                  <tr key={gene}>
                    <td>{gene}</td>
                    <td className="number">
                      {n.toLocaleString('en-US')} ({Math.round((100 * n) / tested)}%)
                    </td>
                    <td className="number">{tested.toLocaleString('en-US')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Few>
      <p className="fine">Not every gene was tested in every sample. A sample that wasn’t tested stays blank in the saved table.</p>
    </>
  )
}

function CellTypes({ types }: { types: [string, number, number][] }) {
  return (
    <>
      <h3>Kinds of cells</h3>
      <Few all={types} most={8} noun="kind of cell">
        {(few) => (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Kinds of cells">
            <table className="study-facts">
              <thead>
                <tr>
                  <th>Named by the authors</th>
                  <th className="number">Cells</th>
                  <th className="number">Donors</th>
                </tr>
              </thead>
              <tbody>
                {few.map(([name, cells, donors]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td className="number">{cells.toLocaleString('en-US')}</td>
                    <td className="number">{donors.toLocaleString('en-US')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Few>
    </>
  )
}

/** A public study beside the chat or the Files page: its samples, what is recorded, and saving it. */
export function DatasetPanel({ accession, title, found, genes, moment, ws, project, write, all, back, ask, repeat, openFile, close }: {
  accession: string
  title?: string
  // What the chat found out about it.
  found?: FoundStudy
  // The genes that the question of the chat needs.
  genes?: string[]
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
  const from = collectionOf(accession) ?? 'GEO'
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
            <p className="fine">
              {[from !== 'CELLxGENE' && accession, answer?.state === 'ready' && 'Read at ' + from + ' on ' + dayText(answer.read.slice(0, 10))]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </div>
          <button type="button" className="icon" title="Close dataset" onClick={close}>
            <X />
          </button>
        </div>
        <div className="paper-links">
          <span className="paper-tabs" role="group" aria-label="View">
            {(['about', 'samples'] as const).map((name) => (
              <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>
                {name === 'about' ? 'Overview' : from === 'CELLxGENE' ? 'Donors' : 'Samples'}
              </button>
            ))}
          </span>
          <a
            className="link"
            target="_blank"
            rel="noreferrer"
            href={study?.url ?? pageOf(accession)}
          >
            Open at {from === 'GEO' ? 'NCBI' : from}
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
      <div className="paper-text" tabIndex={0} role="region" aria-label={tab === 'about' ? 'Overview' : from === 'CELLxGENE' ? 'Donors' : 'Samples'}>
        {problem || answer?.state === 'failed' ? (
          <p role="alert">
            {problem || (answer?.state === 'failed' && answer.problem)}{' '}
            <button type="button" className="link" onClick={again}>
              Try again
            </button>
          </p>
        ) : !study ? (
          <p role="status">
            {from === 'CELLxGENE' ? 'Reading the donors in the file at CELLxGENE. A large file takes up to a minute…' : 'Reading the record at ' + from + '…'}
          </p>
        ) : tab === 'about' ? (
          <Overview study={study} found={found} />
        ) : (
          <Samples key={accession} study={study} />
        )}
      </div>
      {study && (
        <SaveBar
          study={study}
          genes={genes}
          ws={ws}
          project={project}
          write={write}
          ask={ask}
          repeat={found?.first || from !== 'GEO' ? undefined : repeat}
          openFile={openFile}
        />
      )}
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
function SaveBar({ study, genes, ws, project, write, ask, repeat, openFile }: {
  study: Study
  genes?: string[]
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
  const tumors = study.collection === 'cBioPortal'
  const may = !!ws.publicDatasets?.save && write
  if (!may && !here.length)
    return study.problem ? null : (
      <div className="study-bar">
        <p>{ws.publicDatasets?.save ? 'You can read files here, but not add any.' : 'Public datasets can’t be saved on this server.'}</p>
      </div>
    )
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])
  if (study.problem && !here.length) return null
  async function start(s: SavedStudy) {
    setProblem('')
    try {
      const files = mentionsOf(s.files, await api<Inventory>('files'), !!ws.generatedCode?.enabled)
      // Another chat can be open by now.
      if (!live.current) return
      if (!files.length) {
        void refresh()
        throw Error('The files of this study are no longer in Files.')
      }
      ask!(files)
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
                {tumors && (here[0].genes?.length ? ' with ' + amount(here[0].genes.length, 'gene') : ' without genes')}
                {!!here[0].unknown?.length && '. cBioPortal doesn’t know ' + here[0].unknown.join(', ') + '.'}
              </p>
              {may && !study.problem && (
                <button type="button" className="link" onClick={() => setAsking(true)}>
                  {tumors ? 'Add genes' : ws.projects.length ? 'Save elsewhere' : 'Save again'}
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
              <p>
                {tumors
                  ? 'You choose the genes. The samples come with everything recorded about them.'
                  : study.collection === 'CELLxGENE'
                    ? sizeText(study.size) + ' to copy from CELLxGENE, with all cells and genes.'
                    : sizeText(study.size) + ' to copy from NCBI. Large tables take a few minutes.'}
              </p>
              <button type="button" className="primary" disabled={study.tooLarge} onClick={() => setAsking(true)}>
                <FolderInput /> {failed ? 'Try again' : 'Save to Files'}
              </button>
            </>
          )}
          {problem && <p role="alert">{problem}</p>}
        </>
      )}
      {asking && (
        <SaveStudy
          study={study}
          genes={failed?.genes?.length ? failed.genes : genes}
          ws={ws}
          project={failed ? failed.project : here.length && tumors ? here[0].project : project}
          close={() => setAsking(false)}
        />
      )}
    </div>
  )
}

/** Asks in which space a study goes. Its folder is always the same, so that people find it. */
function SaveStudy({ study, genes = [], ws, project, close }: {
  study: Study
  // The genes that the question needs.
  genes?: string[]
  ws: Workspace
  project: string | null
  close: () => void
}) {
  const [at, setAt] = useState(project && ws.projects.some((p) => p.id === project) ? project : '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { saved } = useStudies()
  const folder = defaultFolder(study)
  const space = at || (ws.lab ? 'lab' : null)
  const there = saved.find((s) => s.accession === study.accession && s.project === space && s.folder === folder)
  const measured = measuredText(study)
  const choose = study.collection === 'cBioPortal' && !!measured
  const [chosen, setChosen] = useState(genes.join(', '))
  const most = ws.publicDatasets?.mostGenes ?? 100
  const have = new Set((there?.genes ?? []).map((g) => g.toUpperCase()))
  const typed = genesIn(chosen)
  const fresh = typed.genes.filter((g) => !have.has(g.toUpperCase()))
  const total = have.size + fresh.length
  const trouble = !choose
    ? ''
    : typed.wrong.length
      ? '“' + typed.wrong[0] + '” isn’t a gene symbol. Use symbols such as TP53.'
      : total > most
        ? 'A study can be saved with up to ' + most + ' genes. These are ' + total + '.'
        : ''
  const room = most - total
  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    if (trouble) return setError(trouble)
    setBusy(true)
    setError('')
    try {
      await change('public-datasets/copies', 'POST', {
        accession: study.accession, project: space, ...(choose && fresh.length && { genes: fresh }),
      })
      close()
    } catch (problem) {
      setError(problemOf(problem))
      setBusy(false)
    }
  }
  return (
    <Modal title={study.collection === 'CELLxGENE' ? 'Save the dataset to Files' : 'Save ' + study.accession + ' to Files'} close={close}>
      <form className="file-ask" onSubmit={(e) => void save(e)}>
        {study.collection === 'cBioPortal' ? (
          <p>
            Solvio saves one row per sample with everything recorded about it
            {choose && ', and ' + measured + ' of the genes that you choose. You can add more genes later'}.
          </p>
        ) : study.collection === 'CELLxGENE' ? (
          <p>
            Solvio copies {sizeText(study.size)} from CELLxGENE and saves the original file with all cells, and a table
            with one row per donor and sample. You can leave this page meanwhile.
          </p>
        ) : (
          <p>
            Solvio copies {sizeText(study.size)} from NCBI and saves{' '}
            {study.tables.length > 1 ? 'two tables for each kind of chip' : 'two tables'}: one row per sample, and one row
            per gene or probe. You can leave this page meanwhile.
          </p>
        )}
        {choose && (
          <div className="study-genes">
            <label>
              Genes
              <textarea
                data-first
                rows={3}
                maxLength={4000}
                spellCheck={false}
                placeholder="TP53, PIK3CA, ERBB2"
                value={chosen}
                aria-invalid={!!trouble}
                aria-describedby="study-genes-note"
                onChange={(e) => {
                  setChosen(e.target.value)
                  setError('')
                }}
              />
            </label>
            <p id="study-genes-note" className="fine" role="status">
              {trouble ||
                (fresh.length ? amount(fresh.length, 'gene') + (have.size ? ' to add' : '') : have.size ? 'No new genes' : 'No genes: only what is recorded about the samples')}
              {!trouble && have.size > 0 && '. ' + [...have].slice(0, 6).join(', ') + (have.size > 6 ? ' and ' + (have.size - 6) + ' more are' : have.size > 1 ? ' are' : ' is') + ' already there'}
              {!trouble && '. '}
              {!trouble && room > 0 && <CommonGenes have={[...have, ...typed.genes.map((g) => g.toUpperCase())]} room={room} add={(more) => setChosen([...typed.genes, ...more].join(', '))} />}
            </p>
          </div>
        )}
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
              ? choose
                ? 'The study is already there. New genes, or a change at cBioPortal, make a new version of its tables, and the earlier one stays.'
                : 'The study is already there. A changed table becomes a new version, and the earlier one stays.'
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

// Fills the list with genes that many studies of tumors are about.
function CommonGenes({ have, room, add }: { have: string[]; room: number; add: (genes: string[]) => void }) {
  const more = cancerGenes.filter((g) => !have.includes(g)).slice(0, room)
  if (!more.length) return null
  return (
    <button type="button" className="link" onClick={() => add(more)}>
      Add {amount(more.length, 'common cancer gene')}
    </button>
  )
}

export function CopyState({ copy }: { copy: StudyCopy }) {
  const [problem, setProblem] = useState('')
  const share = copyShare(copy)
  return (
    <div className="study-copy">
      <p role="status">
        {stageText(copy)}
        {share !== undefined && ' · ' + sizeText(copy.done) + ' of ' + sizeText(copy.size)}
      </p>
      {share !== undefined && <Bar share={share} name={'Copying ' + nameOf(copy)} />}
      <button
        type="button"
        className="link"
        aria-label={'Cancel saving ' + nameOf(copy)}
        onClick={() => void change('public-datasets/copies/' + copy.id, 'DELETE').catch((e) => setProblem(problemOf(e)))}
      >
        Cancel
      </button>
      {problem && <p role="alert">{problem}</p>}
    </div>
  )
}

const told: Record<Collection, string> = {
  GEO: 'GEO, the archive of NCBI: gene expression studies, such as GSE18732',
  cBioPortal: 'cBioPortal: tumors with mutations and survival, such as brca_metabric',
  CELLxGENE: 'CELLxGENE: single cells. Paste the address of a dataset’s page.',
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
              <b>{nameOf(c)}</b> <small>to {placeName(ws, c)}</small>
              {share !== undefined && <Bar share={share} name={'Copying ' + nameOf(c)} />}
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
                aria-label={'Try again ' + nameOf(c)}
                onClick={() =>
                  act(
                    change('public-datasets/copies', 'POST', {
                      accession: c.accession, project: c.project, folder: c.folder, ...(c.genes?.length && { genes: c.genes }),
                    }),
                  )
                }
              >
                <RefreshCw /> Try again
              </button>
            )}
            <button
              type="button"
              className="icon"
              aria-label={(c.state === 'failed' ? 'Remove the message about ' : 'Cancel saving ') + nameOf(c)}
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

/** Asks for the number of a study, on the Files page. */
export function AddDataset({ from, look, close }: {
  from: Collection[]
  look: (accession: string) => void
  close: () => void
}) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  return (
    <Modal title="Add public dataset" close={close}>
      <form
        className="file-ask"
        onSubmit={(e) => {
          e.preventDefault()
          const accession = studyNumber(text)
          const kind = collectionOf(accession)
          if (!kind) return setError('Use a number such as GSE18732, or the address of the study’s page.')
          if (!from.includes(kind)) return setError(kind + ' isn’t available in this workspace.')
          look(accession)
        }}
      >
        <ul>
          {from.map((name) => (
            <li key={name}>{told[name]}</li>
          ))}
        </ul>
        <p>You see who was measured before anything is saved.</p>
        <label>
          Number or address of the study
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
          <small>
            To search by topic, ask in a chat, for example “Is there a public dataset of{' '}
            {from.includes('GEO') ? 'airway cells from smokers' : from.includes('cBioPortal') ? 'bladder tumors with survival' : 'single cells of the kidney'}?”
          </small>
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
  const kind = collectionOf(from.accession) ?? 'GEO'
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
          <dt>{kind}</dt>
          <dd>
            <a className="link" target="_blank" rel="noreferrer" href={from.url}>
              {kind === 'CELLxGENE' ? 'Page of the dataset' : from.accession}
            </a>
            {from.platform && (from.source === 'matrix' ? ', chip ' : ', platform ') + from.platform}
          </dd>
        </div>
        <div>
          <dt>Cite</dt>
          <dd>
            <PaperOf study={from}>
              {'The record names no paper. Cite ' + (kind === 'CELLxGENE' ? 'the page of the dataset.' : 'the ' + (kind === 'GEO' ? 'GEO' : 'study') + ' number.')}
            </PaperOf>
          </dd>
        </div>
        {!!from.chosen?.length && (
          <div>
            <dt>Genes</dt>
            <dd>
              {from.chosen.join(', ')}
              {!!from.unmeasured?.length && '. The study has no values for ' + from.unmeasured.join(', ')}
              {!!from.unknown?.length && '. ' + kind + ' doesn’t know ' + from.unknown.join(', ')}
            </dd>
          </div>
        )}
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
            added ? kind + ' has changed this study. The new version is saved.' : kind + ' still has the same tables.'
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

