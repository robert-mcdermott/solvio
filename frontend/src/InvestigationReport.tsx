import { useEffect, useRef, useState } from 'react'
import { ReportFigure } from './ReportFigure'
import { disclosure, type ChatFigure } from './chatFigures'
import type { SavedResult } from './chartRecall'
import { Download } from 'lucide-react'
import Markdown from 'react-markdown'
import { download, request } from './api'
import { Modal } from './Dialogs'
import './synthesis.css'
import styles from './synthesis.css?inline'

type Report = {
  findings?: { id: string; label: string }[]
  markdown: string
  counts: { rounds: number; records: number; repeats: number; review: number }
  replay: {
    sha256: string
    snapshot: { analyses?: { chart: { synthetic: boolean; title: string }; figure?: ChatFigure }[] }
  }
}

function Paper({ report }: { report: Report }) {
  const { counts } = report
  return (
    <article className="sr-paper investigation-paper">
      <div className="sr-kicker">
        <span>Solvio / Research investigation</span>
        <span>For scientific review</span>
      </div>
      <Markdown
        skipHtml
        allowedElements={['h1', 'h2', 'h3', 'p', 'strong', 'a', 'blockquote', 'hr']}
        unwrapDisallowed
        components={{
          h1: ({ children }) => (
            <>
              <h1>{children}</h1>
              <div className="sr-totals">
                <div>
                  <strong>{counts.rounds}</strong>Rounds
                </div>
                <div>
                  <strong>{counts.records}</strong>Distinct records
                </div>
                <div>
                  <strong>{counts.repeats}</strong>Repeat appearances
                </div>
                <div>
                  <strong>{counts.review}</strong>Statements to check
                </div>
              </div>
            </>
          ),
          h3: ({ children }) => {
            const index =
              typeof children === 'string' && /^A[1-4]$/.test(children)
                ? Number(children.slice(1)) - 1
                : -1
            const result = report.replay.snapshot.analyses?.[index]
            if (result)
              return (
                <>
                  <h3 id={'a' + (index + 1)}>
                    {children} · {result.chart.synthetic && 'Synthetic example · '}
                    {result.chart.title}
                  </h3>
                  {result.figure && (
                    <div className="investigation-plot">
                      <ReportFigure figure={result.figure} synthetic={result.chart.synthetic} />
                    </div>
                  )}
                </>
              )
            const id =
              typeof children === 'string' && /^[EPM]\d+$/.test(children)
                ? children.toLowerCase()
                : undefined
            return <h3 id={id}>{children}</h3>
          },
          a: ({ href, children }) => {
            if (/^#[epm]\d+$/.test(href || '')) return <a href={href}>{children}</a>
            if (href?.startsWith('https://'))
              return (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              )
            return <>{children}</>
          },
        }}
      >
        {report.markdown}
      </Markdown>
    </article>
  )
}

type Options = {
  run: string
  choices: SavedResult[]
  initial?: string
  close: () => void
  analyze?: () => void
  plan?: () => void
}

export default function InvestigationReport({
  run,
  choices,
  initial,
  analyze,
  plan,
  close,
}: Options) {
  type Selection = { level: 'summary' | 'figure'; compare?: string }
  const [selected, choose] = useState<Record<string, Selection>>(
    initial ? { [initial]: { level: 'summary' } } : {},
  )
  const ids = Object.keys(selected)
  const params = new URLSearchParams()
  for (const id of ids) {
    params.append('analysis', id)
    if (selected[id].level === 'figure') params.append('figure', id)
    if (selected[id].compare) params.append('compare', id + '.' + selected[id].compare)
  }
  const [data, setData] = useState<Report>()
  const [message, warn] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  const path = 'runs/' + run + '/report' + (ids.length ? '?' + params.toString() : '')
  const focus = useRef(initial)
  function change(id: string, level: string, compare = selected[id]?.compare) {
    focus.current = id
    const next = { ...selected }
    if (level === 'summary' || level === 'figure') next[id] = { level, compare }
    else delete next[id]
    setData(undefined)
    warn('')
    choose(next)
  }
  useEffect(() => {
    const controller = new AbortController()
    request(path, 'GET', undefined, controller.signal)
      .then((response) => response.json())
      .then((result) => {
        if (!controller.signal.aborted) setData(result)
      })
      .catch((error) => {
        if (!controller.signal.aborted) warn(error.message)
      })
    return () => {
      controller.abort()
      pending.current?.abort()
    }
  }, [path])

  const preview = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = preview.current
    const index = focus.current ? ids.indexOf(focus.current) : -1
    const anchor = el?.querySelector<HTMLElement>('#a' + (index < 0 ? ids.length : index + 1))
    if (el && anchor)
      el.scrollTop += anchor.getBoundingClientRect().top - el.getBoundingClientRect().top - 70
  }, [data, ids.length])

  async function save(format: 'html' | 'md' | 'json') {
    if (!data || pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    warn('')
    try {
      const render =
        format === 'html' ? (await import('react-dom/server')).renderToStaticMarkup : null
      if (format === 'json') {
        const response = await request(
          path + (ids.length ? '&' : '?') + 'replay=1',
          'GET',
          undefined,
          controller.signal,
        )
        const raw = await response.text()
        if (controller.signal.aborted) return
        if (JSON.parse(raw).sha256 !== data.replay.sha256) {
          warn('The report inputs changed. Reopen the report before downloading.')
          return
        }
        download('solvio-investigation-' + run.slice(0, 8) + '.json', raw, 'application/json')
        return
      }
      const current: Report = await (
        await request(path, 'GET', undefined, controller.signal)
      ).json()
      if (controller.signal.aborted) return
      if (current.replay.sha256 !== data.replay.sha256) {
        setData(current)
        warn('The report inputs changed. Check the updated report before downloading.')
        return
      }
      const name = 'solvio-investigation-' + run.slice(0, 8) + '.' + format
      if (render) {
        const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Solvio · Investigation report</title><style>body{margin:0;background:#f3f6f6}${styles}</style></head><body>${render(<Paper report={current} />)}</body></html>`
        download(name, html, 'text/html')
      } else {
        download(name, current.markdown, 'text/markdown')
      }
    } catch {
      if (!controller.signal.aborted)
        warn('Could not verify this report. Reopen the chat and try again.')
    } finally {
      pending.current = null
      setBusy(false)
    }
  }

  return (
    <Modal title="Investigation report" close={close}>
      <div className="synthesis-tools investigation-tools">
        <div>
          Includes this round and its predecessors. The replay file also contains saved answers and
          source excerpts. Review before sharing.
        </div>
        <div>
          <button className="primary" onClick={() => save('html')} disabled={busy || !data}>
            <Download size={16} />
            HTML
          </button>
          <button className="subtle" onClick={() => save('md')} disabled={busy || !data}>
            Markdown
          </button>
          <button className="subtle" onClick={() => save('json')} disabled={busy || !data}>
            Replay JSON
          </button>
        </div>
      </div>
      {(choices.length > 0 || analyze) && (
        <details className="investigation-data" open={initial ? true : undefined}>
          <summary>Analyses from this chat · {ids.length} included</summary>
          <p>
            Choose up to four results. Selections clear when you close this report. The summary
            includes saved labels and estimates. Replay JSON also includes saved settings and any
            figure data you select. No model call.
          </p>
          {[...choices].reverse().map(({ turn, source }) => (
            <div key={turn.id}>
              <label>
                <span>
                  {source.chart.synthetic && 'Synthetic · '}
                  {source.chart.title}
                  {turn.plan.evidencePlan && <small>Linked summaries include the saved research goal.</small>}
                  <small>
                    {source.chart.axis} · {new Date(turn.created).toLocaleString()}
                  </small>
                </span>
                <select
                  value={selected[turn.id]?.level ?? ''}
                  disabled={busy || (ids.length >= 4 && !selected[turn.id])}
                  onChange={(e) => change(turn.id, e.target.value)}
                >
                  <option value="">Leave out</option>
                  <option value="summary">Summary only</option>
                  {source.figure && <option value="figure">Summary and figure</option>}
                </select>
              </label>
              {source.figure && <small>{disclosure(source.figure)}</small>}
              {selected[turn.id] && (data?.findings?.length || selected[turn.id].compare) ? (
                <label className="investigation-comparison">
                  Compare with a published finding
                  <select
                    disabled={busy}
                    value={selected[turn.id].compare ?? ''}
                    onChange={(e) => change(turn.id, selected[turn.id].level, e.target.value)}
                  >
                    <option value="">No comparison</option>
                    {!data && selected[turn.id].compare && (
                      <option value={selected[turn.id].compare}>Checking selected finding…</option>
                    )}
                    {data?.findings?.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.label}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
            </div>
          ))}
          {plan && (
            <button
              className="subtle"
              disabled={busy}
              onClick={() => {
                close()
                plan()
              }}
            >
              Plan analysis with my data
            </button>
          )}
          {analyze && (
            <p>
              <button
                className="subtle"
                disabled={busy}
                onClick={() => {
                  close()
                  analyze()
                }}
              >
                Analyze data in chat
              </button>{' '}
              Save a result, then reopen this report to choose it.
            </p>
          )}
        </details>
      )}
      {message && <p role="alert">{message}</p>}
      {!data && !message && <p role="status">Checking saved citations and linked rounds…</p>}
      {data && (
        <div
          ref={preview}
          className="synthesis-preview"
          onClick={(e) => {
            const href = (e.target as HTMLElement).closest('a')?.getAttribute('href')
            if (href && /^#[epm]\d+$/.test(href)) {
              e.preventDefault()
              e.currentTarget.querySelector(href)?.scrollIntoView({ block: 'start' })
            }
          }}
        >
          <Paper report={data} />
        </div>
      )}
    </Modal>
  )
}
