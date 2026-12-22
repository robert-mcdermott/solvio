import { StoredEstimates } from './StoredEstimates'
import { useEffect, useRef, useState } from 'react'
import { ReportFigure } from './ReportFigure'
import { disclosure, followupTimes } from './chatFigures'
import { ExpressionComparison, ComparisonAppendix } from './ExpressionComparisonPanel'
import type { Comparison, SavedExpressionInput } from './expressionComparison'
import type { SavedResult } from './chartRecall'
import { Download } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { download, request } from './api'
import { Modal } from './Dialogs'
import './synthesis.css'
import styles from './synthesis.css?inline'

type Report = {
  findings?: { id: string; label: string }[]
  markdown: string
  counts:
    | { analyses: number; figures: number; examples: number; settings: number }
    | { rounds: number; records: number; repeats: number; review: number }
  replay: {
    sha256: string
    snapshot: {
      analyses?: (SavedExpressionInput & {storedFit?:import('./storageSummary').Fit})[]
      rounds?: { analysisOrigin?: { clinical?: boolean; turn: string; index: number } }[]
    }
  }
}

function analysisFigure(result: SavedExpressionInput, report: Report) {
  const figure = result.figure
  if (figure?.kind !== 'survival') return figure
  const focus = report.replay.snapshot.rounds?.find(
    ({ analysisOrigin: origin }) => origin?.clinical && origin.turn === result.id,
  )?.analysisOrigin
  if (!focus) return figure
  return { ...figure, initial: followupTimes(figure)[focus.index] }
}

function Paper({ report, comparison }: { report: Report; comparison?: Comparison }) {
  const { counts } = report
  return (
    <article className="sr-paper investigation-paper">
      <div className="sr-kicker">
        <span>Solvio / {'analyses' in counts ? 'Data analysis' : 'Research investigation'}</span>
        <span>For scientific review</span>
      </div>
      <Markdown
        skipHtml
        remarkPlugins={[remarkGfm]}
        allowedElements={[
          'h1', 'h2', 'h3', 'p', 'strong', 'a', 'blockquote', 'hr', 'ul', 'ol', 'li',
          'table', 'thead', 'tbody', 'tr', 'th', 'td',
        ]}
        unwrapDisallowed
        components={{
          table: ({ children }) => (
            <div className="sr-table-scroll" tabIndex={0} role="region" aria-label="Evidence table">
              <table>{children}</table>
            </div>
          ),
          h1: ({ children }) => (
            <>
              <h1>{children}</h1>
              <div className="sr-totals">
                {'analyses' in counts ? (
                  <>
                    <div>
                      <strong>{counts.analyses}</strong>Analyses
                    </div>
                    <div>
                      <strong>{counts.figures}</strong>Figures
                    </div>
                    <div>
                      <strong>{counts.settings}</strong>Saved configurations
                    </div>
                    <div>
                      <strong>{counts.examples}</strong>Synthetic examples
                    </div>
                  </>
                ) : (
                  <>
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
                  </>
                )}
              </div>
            </>
          ),
          h3: ({ children }) => {
            const index =
              typeof children === 'string' && /^A[1-4]$/.test(children)
                ? Number(children.slice(1)) - 1
                : -1
            const result = report.replay.snapshot.analyses?.[index]
            const figure = result && analysisFigure(result, report)
            if (result)
              return (
                <>
                  <h3 id={'a' + (index + 1)}>
                    {children} · {result.chart.synthetic && 'Synthetic example · '}
                    {result.chart.title}
                  </h3>
                  {result.storedFit && <StoredEstimates fit={result.storedFit} title={result.chart.title} summary={result.text} sources={[]} printOnly />}
                  {figure && (
                    <div className="investigation-plot">
                      {figure.kind === 'survival' && figure !== result.figure && (
                        <p>Investigated time · {figure.initial} {figure.unit} from {figure.origin}</p>
                      )}
                      <ReportFigure figure={figure} synthetic={result.chart.synthetic} />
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
      {comparison && <ComparisonAppendix data={comparison} hash={report.replay.sha256} />}
    </article>
  )
}

type Options = {
  run?: string
  inline?: {
    question: string
    results: string[]
    figures: boolean
    evidence: boolean
    investigations: { id: string; question: string }[]
  }
  choices: SavedResult[]
  initial?: string
  cohortIds?: string[]
  investigate?: import('./expressionDiscussion').DiscussionAction
  close: () => void
  analyze?: () => void
  plan?: () => void
}

export default function InvestigationReport({
  run: original,
  inline,
  choices,
  initial,
  investigate,
  cohortIds,
  analyze,
  plan,
  close,
}: Options) {
  type Selection = { level: 'summary' | 'figure'; compare?: string }
  const [run, setRun] = useState(original)
  const container = useRef<HTMLElement>(null)
  useEffect(() => {
    container.current?.scrollIntoView({ block: 'start' })
  }, [])
  const hasFigure = (id: string) => choices.some(c => c.turn.id === id && (c.source.figure || c.source.storedFit?.investigation))
  const [selected, choose] = useState<Record<string, Selection>>(() =>
    cohortIds
      ? Object.fromEntries(cohortIds.map(id => [id, {level:'figure'} as Selection]))
      : inline
      ? Object.fromEntries(
          inline.results.map((id) => [
            id,
            {
              level:
                inline.figures && hasFigure(id)
                  ? 'figure'
                  : 'summary',
            } as Selection,
          ]),
        )
      : initial
        ? { [initial]: { level: 'summary' } }
        : {},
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
  const title = run ? 'Investigation report' : 'Analysis report'
  const base = run
    ? 'solvio-investigation-' + run.slice(0, 8)
    : 'solvio-analysis-' + ids[0]?.slice(0, 8)
  const path =
    !run && !ids.length
      ? ''
      : 'runs/' +
        (run ? run + '/report' : ids[0] + '/analysis-report') +
        (ids.length ? '?' + params.toString() : '')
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
    if (!path) return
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
    if (el && anchor && focus.current)
      el.scrollTop += anchor.getBoundingClientRect().top - el.getBoundingClientRect().top - 70
  }, [data, ids.length])

  async function save(format: 'html' | 'md' | 'json', comparison?: Comparison) {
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
        download(base + '.json', raw, 'application/json')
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
      const name = base + (comparison ? '-comparison' : '') + '.' + format
      if (render) {
        const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Solvio · ${title}</title><style>body{margin:0;background:#f3f6f6}${styles}</style></head><body>${render(<Paper report={current} comparison={comparison} />)}</body></html>`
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

  const body = (
    <>
      {inline && inline.investigations.length > 0 && (
        <label className="report-scope">
          Evidence
          <select
            disabled={busy}
            value={run ?? ''}
            onChange={(e) => {
              focus.current = undefined
              setRun(e.target.value || undefined)
              setData(undefined)
              warn('')
              choose(Object.fromEntries(ids.map((id) => [id, { level: selected[id].level }])))
            }}
          >
            {choices.length > 0 && <option value="">Analyses only</option>}
            {[...inline.investigations].reverse().map((t) => (
              <option key={t.id} value={t.id}>
                {t.question}
              </option>
            ))}
          </select>
        </label>
      )}
      {inline && choices.length > 4 && (
        <p role="status">Check the selection below. Reports include up to four analyses. You can replace a result by choosing Leave out first.</p>
      )}
      {inline?.evidence && !run && (
        <p role="status">
          No investigation selected. For citations, complete an investigation in this chat and
          include it in the report.
        </p>
      )}
      {inline?.figures &&
        ids.some((id) => !hasFigure(id)) && (
          <p role="status">
            Some results have only a summary. Reopen the original data and save the chart to include
            those figures.
          </p>
        )}
      <div className="synthesis-tools investigation-tools">
        <div>
          {run
            ? 'Includes this round and its predecessors. Replay JSON includes saved answers and source excerpts.'
            : 'Uses saved results only. No new search or model call.'}{' '}
          {inline &&
            ids.some((id) => selected[id].level === 'figure') &&
            'Replay JSON includes plotted data. '}
          Review before sharing.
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
        <details
          className="investigation-data"
          open={initial || (inline && choices.length > 4) ? true : undefined}
        >
          <summary>
            Analyses from this chat · {ids.length} included{inline && ' · Edit selection'}
          </summary>
          <p>
            Choose up to four results. Selections clear when you close this report. The summary
            includes saved labels and estimates. Replay JSON also includes saved settings and any
            figure data you select. No model call.
            {choices.filter(c => c.source.figure?.kind === 'volcano' && c.source.figure.pathways).length > 1 && (
              <strong> Choose Summary and figure for two or more expression results to compare their saved pathways.</strong>
            )}
          </p>
          {[...choices].reverse().map(({ turn, source }) => (
            <div key={turn.id}>
              <label>
                <span>
                  {source.chart.synthetic && 'Synthetic · '}
                  {source.chart.title}
                  {turn.plan.evidencePlan && (
                    <small>Linked summaries include the saved research goal.</small>
                  )}
                  {source.figure?.kind === 'volcano' && source.figure.pathways && source.run && (
                    <small>{source.figure.contrast} vs {source.figure.baseline} · {source.figure.pathways.hits} mapped hits · Input {source.run.input.slice(0, 8)}</small>
                  )}
                  <small>
                    {source.figure?.kind === 'scatter'
                      ? source.figure.x + ' vs ' + source.figure.y
                      : source.chart.axis}{' '}
                    · {new Date(turn.created).toLocaleString()}
                  </small>
                </span>
                <select
                  value={selected[turn.id]?.level ?? ''}
                  disabled={busy || (ids.length >= 4 && !selected[turn.id])}
                  onChange={(e) => change(turn.id, e.target.value)}
                >
                  <option value="">Leave out</option>
                  <option value="summary">Summary only</option>
                  {(source.figure || source.storedFit?.investigation) && <option value="figure">Summary and figure</option>}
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
      {data?.replay.snapshot.analyses && (
        <ExpressionComparison
          key={data.replay.sha256}
          items={data.replay.snapshot.analyses}
          investigate={investigate && {
            ...investigate,
            submit: async (brief, terms) => {
              const sent = await investigate.submit(brief, terms)
              if (sent) close()
              return sent
            },
          }}
          busy={busy}
          save={(comparison) => save('html', comparison)}
        />
      )}
      {message && <p role="alert">{message}</p>}
      {!data && !message && (
        <p role="status">
          {!path
            ? 'Choose a saved analysis to preview your report.'
            : run
              ? 'Checking saved citations and linked rounds…'
              : 'Checking saved analyses…'}
        </p>
      )}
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
    </>
  )
  return inline ? (
    <section className="chat-report" ref={container} aria-label="Report preview">
      <div className="question">{inline.question}</div>
      <header>
        <h3>{title}</h3>
        <button className="subtle" onClick={close}>
          Close preview
        </button>
      </header>
      {body}
    </section>
  ) : (
    <Modal title={title} close={close}>
      {body}
    </Modal>
  )
}
