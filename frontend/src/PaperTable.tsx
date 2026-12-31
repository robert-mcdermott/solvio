import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, Check, Download, Plus, RefreshCw, ScanSearch, X } from 'lucide-react'
import { api, download, type Turn } from './api'
import { Modal } from './Dialogs'
import { PaperProgress } from './PapersBehind'
import { byline, counted, wasRead } from './wholePapers'
import {
  cellOf,
  emptyText,
  notesOf,
  paperLabel,
  places,
  retriable,
  tableCsv,
  tallyLine,
  unread,
  type TableField,
} from './comparePapers'
import './paper-table.css'

export type TableChange = { ask: string } | { more: true } | { drop: string } | { cell: string; checked: boolean }
export type ChangeTable = (turn: Turn, change: TableChange) => Promise<void>

/** A row that shows the passages of one cell, for papers that don't open beside the chat. */
type Shown = { source: number; field: string }

export function PaperTable({ turn, progress, busy, open, opened, change, most }: {
  turn: Turn
  progress: string
  busy: boolean
  // Opens a paper beside the chat at one of its notes.
  open: (source: number, note?: number) => void
  opened?: { source: number; note?: number }
  // Where the table can be changed.
  change?: ChangeTable
  // How many columns a table can have.
  most: number
}) {
  const table = turn.plan.comparison!
  const papers = turn.plan.reading?.papers ?? []
  const running = turn.status === 'running'
  const frame = useRef<HTMLDivElement>(null)
  const [wide, setWide] = useState<{ width: number; marginLeft: number }>()
  const [shown, show] = useState<Shown>()
  const [adding, add] = useState(false)
  const [error, fail] = useState('')
  const [working, work] = useState(false)
  const left = unread(turn)
  const again = left.length ? [] : retriable(turn)
  // Stopped before there was a column to fill in.
  const early = ['stopped', 'failed'].includes(turn.status) && (!papers.length || !table.fields.length)

  // The table may be wider than the text of the chat.
  useLayoutEffect(() => {
    const box = frame.current?.closest('.scroll') ?? frame.current?.closest('main')
    const line = frame.current?.parentElement
    if (!box || !line) return
    const fit = () => {
      const width = Math.min(1320, box.clientWidth - (box.clientWidth > 820 ? 48 : 32))
      setWide({ width, marginLeft: (line.clientWidth - width) / 2 })
    }
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(box)
    watch.observe(line)
    return () => watch.disconnect()
  }, [])

  // Keep the open cell in view, also when the paper beside the chat makes the table narrower.
  const width = wide?.width
  useEffect(() => {
    frame.current?.querySelector('td[data-now]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [opened?.source, opened?.note, width])

  async function act(what: TableChange) {
    if (!change || working) return
    work(true)
    fail('')
    try {
      await change(turn, what)
    } catch (e) {
      fail((e as Error).message)
    }
    work(false)
  }

  const passages = (source: number, field: TableField) => {
    const paper = papers.find((p) => p.source === source)
    return paper ? notesOf(paper, cellOf(table, source, field.id)) : []
  }
  return (
    <>
      {running && (
        <div role="status" className="loading">
          {progress || 'Preparing the table'}
        </div>
      )}
      {running && !table.fields.length && papers.length > 0 && <PaperProgress turn={turn} />}
      <div ref={frame} className="paper-table" style={wide}>
        {table.fields.length > 0 && papers.length > 0 && (
          <div className="table-wrap" tabIndex={0} role="region" aria-label={'Comparison of ' + papers.length + ' papers'}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Paper</th>
                  {table.fields.map((field) => (
                    <th key={field.id} scope="col" title={field.ask}>
                      <span className="table-field">
                        {field.name}
                        {change && !running && !busy && table.fields.length > 1 && (
                          <button
                            type="button"
                            className="icon"
                            title={'Remove the column ' + field.name}
                            disabled={working}
                            onClick={() =>
                              window.confirm('Remove the column “' + field.name + '” with its values?') &&
                              void act({ drop: field.id })
                            }
                          >
                            <X size={14} />
                          </button>
                        )}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {papers.map((paper) => {
                  const source = turn.sources[paper.source - 1]
                  if (!source) return null
                  const field = shown?.source === paper.source && table.fields.find((f) => f.id === shown.field)
                  return (
                    <Fragment key={paper.source}>
                      <tr>
                        <th scope="row">
                          <span className="paper-number">{paper.source}</span>
                          <span>
                            <button type="button" className="table-paper" title={source.title} onClick={() => open(paper.source)}>
                              {byline(source) || source.title}
                            </button>
                            {byline(source) && <span className="table-title">{source.title}</span>}
                            <small data-less={!wasRead(paper) || undefined}>{paperLabel(paper, running)}</small>
                          </span>
                        </th>
                        {table.fields.map((f) => {
                          const cell = cellOf(table, paper.source, f.id)
                          const key = paper.source + ':' + f.id
                          if (!cell?.value) {
                            const text = emptyText(paper, cell, running)
                            return (
                              <td key={f.id} className="none">
                                {text || <span className="paper-spin" role="img" aria-label="Not filled in yet" />}
                              </td>
                            )
                          }
                          const notes = notesOf(paper, cell)
                          const whole = wasRead(paper) && !!turn.id
                          const here = shown?.source === paper.source && shown.field === f.id
                          const now = whole && opened?.source === paper.source && notes.some((n) => n.id === opened.note)
                          return (
                            <td key={f.id} data-now={now || here || undefined}>
                              <button
                                type="button"
                                className="table-value"
                                aria-expanded={whole ? undefined : here}
                                aria-label={cell.value.replace(/\.$/, '') + '. ' + (whole ? 'Open in the paper' : 'Show the passage')}
                                onClick={() => (whole ? open(paper.source, notes[0]?.id) : show(here ? undefined : { source: paper.source, field: f.id }))}
                              >
                                <span>{cell.value}</span>
                                <small>{places(notes)}</small>
                              </button>
                              {notes.some((n) => n.check) && (
                                <small className="table-doubt">
                                  <ScanSearch size={13} aria-hidden="true" /> Check on the page
                                </small>
                              )}
                              {change && !running && (
                                <label className="table-check" data-on={!!table.checked[key] || undefined}>
                                  <input
                                    type="checkbox"
                                    checked={!!table.checked[key]}
                                    disabled={working}
                                    onChange={(e) => void act({ cell: key, checked: e.target.checked })}
                                  />
                                  {table.checked[key] ? 'Checked by you' : 'Mark as checked'}
                                </label>
                              )}
                              {!change && table.checked[key] && (
                                <small className="table-checked">
                                  <Check size={13} aria-hidden="true" /> Checked by you
                                </small>
                              )}
                            </td>
                          )
                        })}
                      </tr>
                      {field && (
                        <tr className="table-passage">
                          <td colSpan={table.fields.length + 1}>
                            <div>
                              {passages(paper.source, field).map((note) => (
                                <p key={note.id}>
                                  <b>{note.where}</b> “{note.quote}”
                                </p>
                              ))}
                              {source.url && (
                                <a className="link" target="_blank" rel="noreferrer" href={source.url}>
                                  Open the record <ArrowUpRight size={14} aria-hidden="true" />
                                </a>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {!running && (papers.length > 0 || early) && (
          <div className="table-actions">
            {change && !busy && table.fields.length > 0 && table.fields.length < most && (
              <button type="button" className="subtle" disabled={working} onClick={() => add(true)}>
                <Plus /> Add a question
              </button>
            )}
            {change && !busy && early && (
              <button type="button" className="subtle" disabled={working} onClick={() => void act({ more: true })}>
                <RefreshCw /> Continue
              </button>
            )}
            {change && !busy && !early && (left.length > 0 || again.length > 0) && (
              <button type="button" className="subtle" disabled={working} onClick={() => void act({ more: true })}>
                <RefreshCw /> {left.length ? 'Continue with ' : 'Try again to get '}
                {counted((left.length ? left : again).length, 'paper')}
              </button>
            )}
            {table.fields.length > 0 && papers.length > 0 && (
              <button type="button" className="subtle" onClick={() => download('paper-comparison.csv', '\ufeff' + tableCsv(turn), 'text/csv')}>
                <Download /> CSV
              </button>
            )}
            <span className="fine">{tallyLine(turn)}</span>
          </div>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
      </div>
      {adding && (
        <AddField
          papers={papers.filter((p) => p.state !== 'out').length}
          model={turn.model}
          close={() => add(false)}
          add={(ask) => {
            add(false)
            void act({ ask })
          }}
        />
      )}
    </>
  )
}

function AddField({ papers, model, close, add }: {
  papers: number
  model: string
  close: () => void
  add: (ask: string) => void
}) {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => input.current?.focus(), [])
  function send(e: FormEvent) {
    e.preventDefault()
    if (text.trim().length > 2) add(text.trim())
  }
  return (
    <Modal title="Add a question" close={close}>
      <form className="file-ask" onSubmit={send}>
        <p>{model} answers it for every paper in this table and links each answer to its passage.</p>
        <label>
          Question
          <input
            ref={input}
            required
            minLength={3}
            maxLength={300}
            value={text}
            placeholder="How long was the follow-up?"
            onChange={(e) => setText(e.target.value)}
          />
        </label>
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={text.trim().length < 3}>
            Read {counted(papers, 'paper')}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export async function changeTable(turn: string, change: TableChange) {
  return api<Partial<Turn> & { comparison?: Turn['plan']['comparison']; reading?: Turn['plan']['reading'] }>(
    'papers/comparisons/' + turn, 'POST', change,
  )
}
