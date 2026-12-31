import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronUp,
  Database,
  Download,
  Library,
  MessageCircle,
  ScanSearch,
  X,
} from 'lucide-react'
import { api, labQuery, type Source, type Turn } from './api'
import { studiesIn, studiesNamed } from './geoStudies'
import { pagesText } from './paperFiles'
import { PdfPages } from './PdfPages'
import {
  byline,
  counted,
  headLine,
  highlights,
  noteAt,
  pageMarks,
  type Block,
  type Cell,
  type PaperNote,
  type PaperText,
  type ReadPaper,
  textsOf,
  usedNotes,
} from './wholePapers'

function Lines({ text }: { text: string }) {
  return text.split('\n').map((line, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      {line}
    </Fragment>
  ))
}

function Cells({ cells }: { cells: Cell[] }) {
  return cells.map((cell, i) => {
    const Tag = cell.h ? 'th' : 'td'
    return (
      <Tag key={i} colSpan={cell.c} rowSpan={cell.r}>
        <Lines text={cell.t} />
      </Tag>
    )
  })
}

// Opens a study that the paper names, where public datasets are available.
const OpenStudy = createContext<((accession: string) => void) | undefined>(undefined)

function Named({ text }: { text: string }) {
  const open = useContext(OpenStudy)
  if (!open || !text.includes('GSE')) return text
  return studiesIn(text).map((part, i) =>
    part.study ? (
      <button key={i} type="button" className="link" title={'Show the study ' + part.study} onClick={() => open(part.study!)}>
        {part.text}
      </button>
    ) : (
      <Fragment key={i}>{part.text}</Fragment>
    ),
  )
}

function Passage({ text, notes, current }: { text: string; notes: PaperNote[]; current?: PaperNote }) {
  if (!notes.length) return <Named text={text} />
  return highlights(text, notes, current).map((part, i) =>
    part.mark ? (
      <mark key={i} data-now={part.now || undefined}>
        <Named text={part.text} />
      </mark>
    ) : (
      <Named key={i} text={part.text} />
    ),
  )
}

function PaperBlock({ block, used, current }: { block: Block; used: PaperNote[]; current?: PaperNote }) {
  const at = (n: number) => used.filter((note) => note.p === n)
  if (block.k === 'h') {
    const Tag = block.d === 1 ? 'h3' : 'h4'
    return <Tag>{block.t}</Tag>
  }
  if (block.k === 'p')
    return (
      <p className={block.item ? 'paper-item' : undefined}>
        {block.item && <span aria-hidden="true">{block.item}</span>}
        <span>
          <Passage text={block.t} notes={at(block.n)} current={current} />
        </span>
      </p>
    )
  if (block.k === 'f')
    return (
      <p className="paper-caption">
        {block.label && <b>{block.label}. </b>}
        <Passage text={block.t} notes={at(block.n)} current={current} />
      </p>
    )
  const title = [block.label, block.caption].filter(Boolean).join('. ')
  return (
    <figure>
      <figcaption>
        <Passage text={title} notes={at(block.n)} current={current} />
      </figcaption>
      {block.picture && <p className="fine">This table is a picture. Open the paper to see it.</p>}
      {(block.head.length > 0 || block.rows.length > 0) && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label={block.label || 'Table'}>
          <table>
            {block.head.length > 0 && (
              <thead>
                {block.head.map((cells, i) => {
                  // A note about the column names, which often give the size of each group.
                  const notes = at(block.n).filter((note) => note.columns && note.quote === headLine(cells))
                  return (
                    <tr
                      key={i}
                      className={notes.length ? 'used' : undefined}
                      data-now={(current && notes.includes(current)) || undefined}
                    >
                      <Cells cells={cells.map((c) => ({ ...c, h: true }))} />
                    </tr>
                  )
                })}
              </thead>
            )}
            <tbody>
              {block.rows.map((row) => {
                const notes = at(row.n)
                return (
                  <tr
                    key={row.n}
                    className={notes.length ? 'used' : undefined}
                    title={row.u ? 'This row was hard to tell apart. Check it on the page.' : undefined}
                    data-now={(current && notes.includes(current)) || undefined}
                  >
                    <Cells cells={row.c} />
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {block.notes.map((note) => (
        <p className="fine" key={note.n}>
          <Passage text={note.t} notes={at(note.n)} current={current} />
        </p>
      ))}
    </figure>
  )
}

/** The paper beside the chat, with the passages that the answer cites. */
export function PaperReader({
  turn,
  source,
  number,
  paper,
  at,
  note,
  moment,
  go,
  list,
  ask,
  study,
  top,
  close,
}: {
  turn: Turn
  source: Source
  number: number
  paper: ReadPaper
  // Which citation of this paper is open, counted from 1, or which of its notes.
  at?: number
  note?: number
  // Changes when someone opens a passage, and not when the answer is loaded again.
  moment: unknown
  go: (place: { at?: number; note: number }) => void
  list: () => void
  ask?: () => void
  // Shows a public study that the paper names. `top` is how far the reader had scrolled, to come back there.
  study?: (accession: string, top: number) => void
  top?: number
  close: () => void
}) {
  const panel = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const trigger = useRef<Element | null>(null)
  const [text, setText] = useState<PaperText | null>()
  const [problem, setProblem] = useState('')
  const [attempt, setAttempt] = useState(0)
  const pdf = !!paper.version
  const [view, setView] = useState<'pages' | 'text'>('pages')
  const used = usedNotes(turn, number, note)
  const current = note
    ? paper.notes?.find((n) => n.id === note)
    : at
      ? noteAt(turn.plan.reading, number, at)
      : undefined
  const table = !!turn.plan.comparison
  const place = used.findIndex(({ note }) => note === current)
  const file = text?.file
  const pages = !!file && view === 'pages'
  const marks = useMemo(
    () => pageMarks(text?.places, usedNotes(turn, number, note).map((u) => u.note), current),
    [text, turn, number, note, current],
  )
  const path = 'runs/' + turn.id + '/papers/' + number
  const named = useMemo(() => (study && text ? studiesNamed(textsOf(text.blocks)) : []), [text, !study])

  useEffect(() => {
    let live = true
    setText(undefined)
    setProblem('')
    api<{ paper: PaperText | null }>(path).then(
      (found) => live && setText(found.paper),
      (e) => live && setProblem(e instanceof Error ? e.message : 'The paper could not be opened.'),
    )
    return () => {
      live = false
    }
  }, [path, attempt])

  // Remember what opened the paper, so that closing it goes back there.
  useEffect(() => {
    if (!panel.current?.contains(document.activeElement)) {
      trigger.current = document.activeElement
      heading.current?.focus({ preventScroll: true })
    }
  }, [path, at, note])
  useEffect(
    () => () => {
      const from = trigger.current
      if (from instanceof HTMLElement && from.isConnected) from.focus({ preventScroll: true })
    },
    [],
  )
  useEffect(() => {
    if (pages) return
    const words = panel.current?.querySelector('.paper-text')
    if (words && text && top) words.scrollTop = top
    else words?.querySelector('[data-now]')?.scrollIntoView({ block: 'center' })
  }, [text, moment, pages])
  const showStudy = study && ((accession: string) => study(accession, panel.current?.querySelector('.paper-text')?.scrollTop ?? 0))

  function step(by: number) {
    const next = place < 0 ? (by > 0 ? 0 : used.length - 1) : (place + by + used.length) % used.length
    go({ at: used[next].at, note: used[next].note.id })
  }
  return (
    <aside ref={panel} className="paper-reader" aria-label={'Paper ' + number + '. ' + source.title}>
      <header>
        <div className="paper-head">
          <span className="paper-number">{number}</span>
          <div>
            <h2 ref={heading} tabIndex={-1}>
              {source.title}
            </h2>
            <p className="fine">
              {[
                byline(source),
                text?.journal,
                paper.manuscript ? 'Author manuscript' : paper.license,
                pdf
                  ? ['Your PDF', paper.file, 'v' + paper.number, pagesText(paper.pages)].filter(Boolean).join(' · ')
                  : text?.fetched &&
                    'Retrieved from ' + text.service + ' on ' + new Date(text.fetched).toLocaleDateString(),
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </div>
          <button type="button" className="icon" title="Close paper" onClick={close}>
            <X />
          </button>
        </div>
        <div className="paper-links">
          {file && (
            <span className="paper-tabs" role="group" aria-label="View">
              {(['pages', 'text'] as const).map((name) => (
                <button key={name} type="button" aria-pressed={view === name} onClick={() => setView(name)}>
                  {name === 'pages' ? 'Pages' : 'Text'}
                </button>
              ))}
            </span>
          )}
          {paper.pmcid && (
            <a
              className="link"
              target="_blank"
              rel="noreferrer"
              href={'https://pmc.ncbi.nlm.nih.gov/articles/' + paper.pmcid + '/'}
            >
              Open in PubMed Central
              <ArrowUpRight size={15} />
            </a>
          )}
          {ask && (
            <button type="button" className="link" onClick={ask}>
              <MessageCircle size={15} />
              Ask about this paper
            </button>
          )}
          {file && (
            <a className="link" download={file.name} href={'/api/files/versions/' + file.version + labQuery}>
              <Download size={15} />
              Download
            </a>
          )}
          <button type="button" className="link" onClick={list}>
            <Library size={15} />
            All sources
          </button>
        </div>
      </header>
      <div className="paper-used" aria-live="polite">
        {current?.check ? (
          <span className="paper-match paper-doubt">
            <ScanSearch size={15} aria-hidden="true" />
            Check on the page. The rows of this table were hard to tell apart.
          </span>
        ) : current ? (
          <span className="paper-match">
            <Check size={15} aria-hidden="true" />
            {current.kind === 'row' || current.columns ? 'Row matches the paper' : 'Quote matches the paper'}
          </span>
        ) : (
          <span>
            {used.length
              ? counted(used.length, 'passage') + (table ? ' used in this table' : ' cited in this answer')
              : 'No passage of this paper is ' + (table ? 'used in this table' : 'cited in this answer')}
          </span>
        )}
        {used.length > 0 && (
          <>
            {place >= 0 && (
              <span>
                {place + 1} of {used.length}
              </span>
            )}
            <button
              type="button"
              className="icon"
              title="Previous passage"
              disabled={used.length < 2 && place >= 0}
              onClick={() => step(-1)}
            >
              <ChevronUp />
            </button>
            <button
              type="button"
              className="icon"
              title="Next passage"
              disabled={used.length < 2 && place >= 0}
              onClick={() => step(1)}
            >
              <ChevronDown />
            </button>
          </>
        )}
        {!current && !!paper.missing?.length && (
          <p>
            <b>What the model didn’t find here.</b> {paper.missing.join('. ')}.
          </p>
        )}
        {current && (current.says || current.others) && (
          <p>
            {current.says && (
              <>
                <b>{table ? 'In the table.' : 'What the model noted.'}</b> {current.says}
              </>
            )}
            {current.others && ' The paper reports this from other studies.'}
          </p>
        )}
      </div>
      {named.length > 0 && (
        <p className="paper-data">
          <Database size={15} aria-hidden="true" /> {named.length === 1 ? 'Public dataset' : 'Public datasets'} named in this
          paper:{' '}
          {named.slice(0, 6).map((n) => (
            <button key={n} type="button" className="link" onClick={() => showStudy!(n)}>
              {n}
            </button>
          ))}
          {named.length > 6 && ' and ' + (named.length - 6) + ' more in the text'}
        </p>
      )}
      {file && (
        <div className="paper-view" hidden={!pages}>
          <PdfPages version={file.version} marks={marks} focus={pages ? moment : undefined} />
        </div>
      )}
      <div className="paper-text" hidden={pages} tabIndex={0} role="region" aria-label="Text of the paper">
        {problem ? (
          <p role="alert">
            {problem}{' '}
            <button type="button" className="link" onClick={() => setAttempt(attempt + 1)}>
              Try again
            </button>
          </p>
        ) : text === undefined ? (
          <p role="status">Opening the paper…</p>
        ) : text ? (
          <OpenStudy.Provider value={showStudy}>
            {text.blocks.map((block, i) => (
              <PaperBlock key={i} block={block} used={used.map((u) => u.note)} current={current} />
            ))}
          </OpenStudy.Provider>
        ) : (
          <>
            <p className="notice">
              {pdf
                ? 'The PDF is no longer in Files, or you can’t open it there.'
                : 'The text was removed after 30 days without use.'}{' '}
              {used.length > 0
                ? 'These are the passages that the ' + (table ? 'table uses.' : 'answer cites.')
                : !pdf && 'Open the paper in PubMed Central to read it.'}
            </p>
            {used.map(({ note }) => (
              <Fragment key={note.id}>
                <h3>{note.where}</h3>
                <p>
                  {note.kind === 'row' ? (
                    <mark data-now={note === current || undefined}>{note.text ?? note.quote}</mark>
                  ) : (
                    <Passage text={note.text ?? note.quote} notes={[note]} current={current} />
                  )}
                </p>
              </Fragment>
            ))}
          </>
        )}
      </div>
    </aside>
  )
}
