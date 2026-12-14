import { forestData } from './chatFigures'
import { BringToChat } from './ChatResult'
import { forestSummary } from './resultSummary'
import { useRef, useState } from 'react'
import { ChevronLeft, Download, MonitorCheck } from 'lucide-react'
import { download } from './api'
import type { Dataset } from './dataset'
import {
  auditCSV,
  exampleStudies,
  fields,
  included,
  initialPlan,
  measures,
  optional,
  planIssue,
  reportFor,
  reviewStudies,
  roles,
  verifyReport,
  type ForestPlan,
  type ForestReport,
  type Study,
} from './forest'
import './forest.css'

import { ForestFigure as Figure, interval } from './ForestFigure'

type Props = {
  restored?: ForestReport
  table: Dataset
  example: boolean
  back: () => void
  exit: () => void
}
export function ForestPlot({ table, example, back, exit, restored }: Props) {
  const [plan, setPlan] = useState(() => restored?.plan ?? initialPlan(table, example))
  const [synthetic, setSynthetic] = useState(example)
  const [omitted, setOmitted] = useState<number[]>(restored?.omitted ?? [])
  const [confirmed, confirm] = useState(false)
  const [plotted, plot] = useState(!!restored)
  const [active, select] = useState<number>()
  const [message, notify] = useState('')
  const scroll = useRef<HTMLDivElement>(null)
  const replay = useRef<HTMLInputElement>(null)
  const issue = planIssue(table, plan)
  const report = issue ? undefined : reportFor(reviewStudies(table, plan, synthetic), omitted)
  const rows = report ? included(report) : []
  const current = rows.find((s) => s.row === active) ?? rows[0]
  function update(patch: Partial<ForestPlan>) {
    setPlan({ ...plan, ...patch })
    confirm(false)
    notify('')
  }
  function toggle(s: Study) {
    setOmitted(omitted.includes(s.row) ? omitted.filter((n) => n !== s.row) : [...omitted, s.row])
    notify('')
    if (plotted && omitted.includes(s.row)) changeView(false)
    else if (!plotted) confirm(false)
  }
  function changeView(show: boolean) {
    plot(show)
    confirm(false)
    select(undefined)
    notify('')
    scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
    scroll.current?.scrollTo(0, 0)
  }
  async function restore(file: File) {
    try {
      if (file.size > 512000) throw Error('Choose a forest plot JSON up to 500 KiB.')
      const saved = verifyReport(table, await file.text(), example)
      changeView(false)
      setPlan(saved.plan)
      setSynthetic(saved.synthetic)
      setOmitted(saved.omitted)
      notify('Results match this file. Review the saved settings and omissions before plotting.')
    } catch (e) {
      notify(e instanceof SyntaxError ? 'Choose a valid JSON file.' : (e as Error).message)
    }
  }
  async function svg(data: ForestReport) {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      download('solvio-forest.svg', renderToStaticMarkup(<Figure report={data} />), 'image/svg+xml')
    } catch {
      notify('Could not create the SVG. Please try again.')
    }
  }
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          Close analysis
        </button>
        <span>
          <MonitorCheck size={16} />
          Browser only · Not yet saved to chat
        </span>
        <button className="subtle" onClick={back}>
          Other analyses
        </button>
      </div>
      <div className="transcript" ref={scroll}>
        <div className="forest study-tool">
          <div className="study-actions">
            <h2>Forest plot</h2>
            {plotted ? (
              <button className="subtle" onClick={() => changeView(false)}>
                Review settings
              </button>
            ) : (
              <>
                {example && (
                  <button
                    className="link"
                    onClick={() =>
                      download('synthetic-fatigue-studies.csv', exampleStudies, 'text/csv')
                    }
                  >
                    Example CSV
                  </button>
                )}
                {table.sha256 && (
                  <>
                    <button className="subtle" onClick={() => replay.current?.click()}>
                      Reopen JSON
                    </button>
                    <input
                      type="file"
                      ref={replay}
                      hidden
                      accept=".json"
                      onChange={(e) => {
                        const f = e.target.files?.[0]
                        if (f) void restore(f)
                        e.target.value = ''
                      }}
                    />
                  </>
                )}
              </>
            )}
          </div>
          <p>
            {synthetic ? 'Synthetic example · ' : ''}
            {table.name} · {table.rows.length} data rows
          </p>
          {message && <p role="status">{message}</p>}
          {!plotted && (
            <>
              <h3>Match the study columns</h3>
              <div className="study-grid">
                {roles.map((key) => (
                  <label key={key}>
                    {fields[key]}
                    {optional.has(key) ? ' (optional)' : ''}
                    <select
                      value={plan.columns[key]}
                      onChange={(e) =>
                        update({ columns: { ...plan.columns, [key]: Number(e.target.value) } })
                      }
                    >
                      <option value={-1}>
                        {optional.has(key) ? 'Not mapped' : 'Select column'}
                      </option>
                      {table.columns.map((c, i) => (
                        <option key={i} value={i}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              <h3>Define a common comparison</h3>
              <div className="study-grid">
                <label className="wide">
                  Outcome and time point
                  <input
                    maxLength={80}
                    placeholder="Fatigue score at week 12"
                    value={plan.outcome}
                    onChange={(e) => update({ outcome: e.target.value })}
                  />
                </label>
                <label className="wide">
                  Comparison in reported order
                  <input
                    maxLength={80}
                    placeholder="Exercise program vs usual care"
                    value={plan.comparison}
                    onChange={(e) => update({ comparison: e.target.value })}
                  />
                </label>
                <label className="wide">
                  Effect measure
                  <select
                    value={plan.measure}
                    onChange={(e) =>
                      update({ measure: e.target.value as ForestPlan['measure'], units: '' })
                    }
                  >
                    <option value="">Select measure</option>
                    {Object.entries(measures).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v} ({k})
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Confidence interval
                  <select value={plan.level} onChange={(e) => update({ level: e.target.value })}>
                    <option value="">Select level</option>
                    {['90', '95', '99'].map((n) => (
                      <option key={n} value={n}>
                        {n}%
                      </option>
                    ))}
                  </select>
                </label>
                {plan.measure === 'MD' && (
                  <label>
                    Common units
                    <input
                      value={plan.units}
                      maxLength={24}
                      onChange={(e) => update({ units: e.target.value })}
                    />
                  </label>
                )}
              </div>
              {issue && <p role="status">{issue}</p>}
            </>
          )}
          {plotted && report && current && (
            <>
              <div className="study-scroll">
                <Figure report={report} active={current.row} select={select} />
              </div>
              <div className="forest-detail" aria-live="polite">
                <strong>{current.study}</strong> · Row {current.row} · {interval(current.values)}
                {current.source && ' · ' + current.source}
              </div>
              <div className="study-actions">
                <BringToChat
                  source={() => ({
                    input: report.sha256,
                    report,
                    settings: { kind: 'forest', plan: report.plan, omitted: report.omitted },
                  })}
                  plot={() => forestData(report)}
                  build={() => forestSummary(report)}
                />
                <button className="primary" onClick={() => void svg(report)}>
                  <Download size={16} />
                  Export SVG
                </button>
                <button
                  className="subtle"
                  onClick={() => download('solvio-forest-review.csv', auditCSV(report), 'text/csv')}
                >
                  Row review CSV
                </button>
                {table.sha256 && (
                  <button
                    className="subtle"
                    onClick={() =>
                      download(
                        'solvio-forest.json',
                        JSON.stringify(report, null, 2),
                        'application/json',
                      )
                    }
                  >
                    Replay JSON
                  </button>
                )}
              </div>
              <p>Exports include study and source labels. Keep the original table for replay.</p>
            </>
          )}
          {report && (
            <>
              <h3>
                Review studies · {rows.length} included · {report.studies.length - rows.length}{' '}
                excluded
              </h3>
              {!plotted && (
                <p>
                  Verify each estimate against its source. Only mapped fields are checked. Manual
                  exclusions follow row numbers when you edit settings.
                </p>
              )}
              <div className="study-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Row</th>
                      <th>Study and source</th>
                      <th>N</th>
                      <th>
                        {plan.measure} [{plan.level}% CI]
                      </th>
                      <th>Include</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.studies.map((s) => {
                      const show = !s.issue && !omitted.includes(s.row)
                      return (
                        <tr
                          key={s.row}
                          className={plotted && current?.row === s.row ? 'selected' : ''}
                        >
                          <td>{s.row}</td>
                          <td>
                            {plotted && show ? (
                              <button className="link" onClick={() => select(s.row)}>
                                {s.study}
                              </button>
                            ) : (
                              s.study || '—'
                            )}
                            <small>{s.source}</small>
                          </td>
                          <td>{s.size ?? '—'}</td>
                          <td>{s.values ? interval(s.values) : '—'}</td>
                          <td>
                            {s.issue || (
                              <label>
                                <input
                                  type="checkbox"
                                  checked={show}
                                  aria-label={'Include row ' + s.row}
                                  disabled={plotted && show && rows.length === 1}
                                  onChange={() => toggle(s)}
                                />
                                {show ? 'Included' : 'Omitted'}
                              </label>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              {!plotted && (
                <>
                  <label className="study-confirm">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => confirm(e.target.checked)}
                    />
                    I checked the included sources, outcome, timing, comparison direction, units,
                    measure and confidence level.
                  </label>
                  <button
                    className="primary"
                    disabled={!confirmed || !rows.length}
                    onClick={() => changeView(true)}
                  >
                    Create forest plot
                  </button>
                </>
              )}
              {!table.sha256 && (
                <p>File fingerprint unavailable. JSON replay requires a secure browser context.</p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
