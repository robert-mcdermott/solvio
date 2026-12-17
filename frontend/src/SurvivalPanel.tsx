import { SkillSave } from './SkillSave'
import { survivalRecord, verifySkill, type SurvivalRecord, type ReusedSkill } from './skillHistory'
import type { SaveOptions } from './ProjectArtifacts'
import type { Recalculated } from './chatReplay'
import { survivalData } from './chatFigures'
import { BringToChat } from './ChatResult'
import { survivalSummary } from './resultSummary'
import { useMemo, useRef, useState } from 'react'
import { ChevronLeft, Download, MonitorCheck } from 'lucide-react'
import { measurement } from './descriptive'
import { download } from './api'
import type { Dataset } from './dataset'
import {
  atTime,
  endTime,
  checkSurvival,
  eventCSV,
  initialSurvival,
  isSurvivalExample,
  legacySurvivalExample,
  kmFields,
  kmKeys,
  medianPlateau,
  readSurvival,
  riskTicks,
  statusCodes,
  survivalExample,
  survivalReport,
  units,
  type SurvivalPlan,
  type SurvivalReport,
} from './survival'
import { ComparisonOptions, InferenceResults } from './SurvivalComparison'
import { checkComparison } from './survivalInference'
import { SurvivalFigure } from './SurvivalFigure'
import './forest.css'
import './survival.css'

function percent(value: number | null) {
  if (value === null) return '—'
  if (value > 0 && value < 0.0005) return '<0.1%'
  if (value < 1 && value >= 0.9995) return '>99.9%'
  return (100 * value).toFixed(1) + '%'
}
function Results({ report, initial }: { report: SurvivalReport; initial?: number }) {
  const { plan, curves } = report
  const stops = useMemo(
    () =>
      [
        ...new Set([
          ...riskTicks(endTime(curves)),
          ...curves.flatMap((c) => c.steps.map((s) => s.time)),
        ]),
      ].sort((a, b) => a - b),
    [curves],
  )
  const [selection, choose] = useState(() =>
    String(initial ?? stops[Math.floor((stops.length - 1) / 2)]),
  )
  const entered = measurement(selection)
  const valid = entered !== null && entered >= 0 && entered <= endTime(curves)
  const time = valid ? entered : undefined
  const times =
    time === undefined || stops.includes(time) ? stops : [...stops, time].sort((a, b) => a - b)
  const [bands, shade] = useState(false)
  const [error, fail] = useState('')
  function inspect(target: number) {
    choose(
      String(
        stops.reduce((best, t) => (Math.abs(target - t) < Math.abs(target - best) ? t : best)),
      ),
    )
  }
  async function exportFigure() {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      download(
        'solvio-kaplan-meier.svg',
        renderToStaticMarkup(<SurvivalFigure report={report} bands={bands} />),
        'image/svg+xml',
      )
    } catch {
      fail('Could not export the figure. Please try again.')
    }
  }
  return (
    <>
      <div className="study-scroll">
        <SurvivalFigure report={report} bands={bands} time={time} inspect={inspect} />
      </div>
      {time !== undefined && (
        <BringToChat
          source={() => ({
            input: report.sha256,
            report,
            settings: { kind: 'survival', plan: report.plan, time },
          })}
          plot={() => survivalData(report, time)}
          build={() => survivalSummary(report, time)}
        />
      )}
      <div className="km-control">
        <label>
          <input
            type="text"
            inputMode="decimal"
            aria-label="Follow-up time"
            aria-invalid={!valid}
            value={selection}
            maxLength={64}
            onChange={(e) => choose(e.target.value)}
          />
          {plan.unit}
        </label>
        <input
          type="range"
          aria-label="Inspect follow-up"
          aria-valuetext={time === undefined ? 'Select follow-up' : time + ' ' + plan.unit}
          min={0}
          max={times.length - 1}
          value={time === undefined ? 0 : times.indexOf(time)}
          onChange={(e) => choose(String(times[Number(e.target.value)]))}
        />
        <label>
          <input type="checkbox" checked={bands} onChange={(e) => shade(e.target.checked)} />
          Show 95% intervals
        </label>
      </div>
      {time === undefined ? (
        <p role="status">
          Enter a follow-up time between 0 and {endTime(curves)} {plan.unit}.
        </p>
      ) : (
        <div className="study-scroll" aria-live="polite">
          <table aria-label="Survival at selected follow-up">
            <thead>
              <tr>
                <th>Cohort</th>
                <th>At risk</th>
                <th>Events</th>
                <th>Censored</th>
                <th>Survival</th>
                <th>95% interval</th>
              </tr>
            </thead>
            <tbody>
              {curves.map((c) => {
                const s = atTime(c, time)
                return (
                  <tr key={c.name}>
                    <td>{c.name}</td>
                    <td>{s.risk}</td>
                    <td>{s.events}</td>
                    <td>{s.censored}</td>
                    <td>{percent(s.survival)}</td>
                    <td>{s.lower === null ? '—' : percent(s.lower) + ' – ' + percent(s.upper)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <p>
        Type an exact time or select a nearby observation or tick on the plot. Event and censor
        counts apply at the selected time. Overlapping censor marks share a single +.
      </p>
      <div className="study-actions">
        <button className="primary" onClick={() => void exportFigure()}>
          <Download size={15} />
          Export SVG
        </button>
        <button
          className="subtle"
          onClick={() => download('solvio-survival-events.csv', eventCSV(report), 'text/csv')}
        >
          Event table CSV
        </button>
        {report.sha256 && (
          <button
            className="subtle"
            onClick={() =>
              download('solvio-survival.json', JSON.stringify(report, null, 2), 'application/json')
            }
          >
            Run JSON
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <h3>Follow-up summary</h3>
      <div className="study-scroll">
        <table aria-label="Follow-up summary">
          <thead>
            <tr>
              <th>Cohort</th>
              <th>Participants</th>
              <th>Events</th>
              <th>Censored</th>
              <th>Median ({plan.unit})</th>
            </tr>
          </thead>
          <tbody>
            {curves.map((c) => (
              <tr key={c.name}>
                <td>{c.name}</td>
                <td>{c.n}</td>
                <td>{c.events}</td>
                <td>{c.n - c.events}</td>
                <td>{c.median ?? 'Not reached'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Median is the first time estimated survival reaches 50% or less. Pointwise 95% intervals use
        Greenwood variance and a log–log transformation. Intervals are blank at 0% and 100%. No
        estimate is shown beyond each cohort’s last observation.
      </p>
      {curves.map((curve) => {
        const note = medianPlateau(curve, plan.unit)
        return note && <p key={curve.name}>{note}</p>
      })}
      <p>
        Small risk sets can make late estimates unstable. These descriptive curves do not establish
        a treatment effect. Exports include cohort labels and observed times. Keep the original file
        to replay a run.
      </p>
    </>
  )
}

type Props = {
  goal?: string
  project?: Extract<ReusedSkill, { kind: 'survival' }>
  saveOptions?: SaveOptions
  replay?: Extract<Recalculated, { kind: 'survival' }>
  table: Dataset
  back: () => void
  exit: () => void
}
export function Survival({ goal, table, back, exit, replay, project, saveOptions }: Props) {
  const example = useMemo(() => isSurvivalExample(table), [table])
  const [plan, setPlan] = useState(
    () => project?.plan ?? replay?.report.plan ?? initialSurvival(table, goal),
  )
  const [confirmed, confirm] = useState(false)
  const [report, setReport] = useState<SurvivalReport | undefined>(replay?.report)
  const [message, notify] = useState('')
  const scroll = useRef<HTMLDivElement>(null)
  const file = useRef<HTMLInputElement>(null)
  const codes = statusCodes(table, plan.columns.status)
  const preview = useMemo(() => {
    try {
      return checkSurvival(table, plan)
    } catch (e) {
      return (e as Error).message
    }
  }, [table, plan])
  const [resultsTab, setResultsTab] = useState(
    !!replay?.report.inference && replay.time === undefined,
  )
  let comparisonIssue = ''
  if (plan.comparison && typeof preview !== 'string') {
    try {
      checkComparison(
        table,
        plan,
        preview.map((g) => g.name),
        plan.comparison,
      )
    } catch (e) {
      comparisonIssue = (e as Error).message
    }
  }
  function update(patch: Partial<SurvivalPlan>) {
    setPlan({
      ...plan,
      ...patch,
      ...(patch.columns && !patch.comparison ? { comparison: undefined } : {}),
    })
    confirm(false)
    notify('')
  }
  async function reopen(f: File) {
    try {
      if (f.size > 4000000) throw Error('Select a smaller run JSON.')
      update(readSurvival(table, await f.text()))
      notify(
        'Recalculation matches the file. Confirm the saved coding and study assumptions again.',
      )
    } catch (e) {
      notify(e instanceof SyntaxError ? 'Choose a valid run JSON.' : (e as Error).message)
    }
  }
  const [verified, setVerified] = useState<SurvivalRecord>()
  const [running, setRunning] = useState(false)
  async function run() {
    setRunning(true)
    try {
      const next = survivalReport(table, plan)
      if (project) {
        const current = await survivalRecord(table, next)
        await verifySkill(project.base.snapshot, current)
        setVerified(current)
      }
      changeView(next)
    } catch (e) {
      notify((e as Error).message)
    } finally {
      setRunning(false)
    }
  }
  function changeView(next?: SurvivalReport) {
    setResultsTab(!!next?.inference)
    setReport(next)
    confirm(false)
    notify('')
    scroll.current?.closest('.analysis-draft')?.scrollIntoView({ block: 'start' })
    scroll.current?.scrollTo(0, 0)
  }
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          {project ? 'Back to project' : 'Close analysis'}
        </button>
        <span>
          <MonitorCheck size={16} />
          Browser analysis · Save results explicitly
        </span>
        {!project && (
          <button className="subtle" onClick={back}>
            Other analyses
          </button>
        )}
      </div>
      <div className="transcript" ref={scroll}>
        <div className="study-tool survival">
          <div className="study-actions">
            <h2>Kaplan–Meier survival</h2>
            {report ? (
              <button className="subtle" onClick={() => changeView()}>
                Review settings
              </button>
            ) : project ? (
              <small>
                {project.base.item.title} · v{project.base.item.version}
              </small>
            ) : (
              <>
                {example && (
                  <button
                    className="link"
                    onClick={() =>
                      download(
                        'synthetic-survival.csv',
                        table.columns.length === 4 ? legacySurvivalExample : survivalExample,
                        'text/csv',
                      )
                    }
                  >
                    Example CSV
                  </button>
                )}
                {table.sha256 && (
                  <>
                    <button className="subtle" onClick={() => file.current?.click()}>
                      Reopen JSON
                    </button>
                    <input
                      hidden
                      ref={file}
                      type="file"
                      accept=".json"
                      onChange={(e) => {
                        const f = e.target.files?.[0]
                        if (f) void reopen(f)
                        e.target.value = ''
                      }}
                    />
                  </>
                )}
              </>
            )}
          </div>
          <p>
            {example ? 'Synthetic example · ' : ''}
            {table.name} · {table.rows.length} rows
          </p>
          {message && <p role="status">{message}</p>}
          {report ? (
            <>
              <SkillSave
                options={saveOptions}
                base={project?.base}
                checked={verified}
                prepare={() => survivalRecord(table, report)}
              />
              {report.inference && (
                <div className="study-actions km-tabs">
                  <button
                    className={resultsTab ? 'subtle' : 'primary'}
                    aria-pressed={!resultsTab}
                    onClick={() => setResultsTab(false)}
                  >
                    Survival curves
                  </button>
                  <button
                    className={resultsTab ? 'primary' : 'subtle'}
                    aria-pressed={resultsTab}
                    onClick={() => setResultsTab(true)}
                  >
                    Comparisons
                  </button>
                </div>
              )}
              {resultsTab ? (
                <>
                  <BringToChat
                    source={() => ({
                      input: report.sha256,
                      report,
                      settings: { kind: 'survival', plan: report.plan, time: null },
                    })}
                    build={() => survivalSummary(report)}
                  />
                  <InferenceResults report={report} />
                </>
              ) : (
                <Results
                  initial={replay?.report === report ? replay.time : undefined}
                  report={report}
                />
              )}
            </>
          ) : (
            <>
              <fieldset className="workflow-controls" disabled={!!project || running}>
                <h3>Match one row per participant</h3>
                <div className="study-grid">
                  {kmKeys.map((k) => (
                    <label key={k}>
                      {kmFields[k]}
                      <select
                        value={plan.columns[k]}
                        onChange={(e) =>
                          update({
                            columns: { ...plan.columns, [k]: Number(e.target.value) },
                            ...(k === 'status' ? { event: '', censored: '' } : {}),
                            ...(k === 'time' ? { unit: '' } : {}),
                          })
                        }
                      >
                        <option value={-1}>
                          {k === 'group' ? 'All participants' : 'Select column'}
                        </option>
                        {table.columns.map((col, i) => (
                          <option key={i} value={i}>
                            {col}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                </div>
                <h3>Define follow-up and status codes</h3>
                <div className="study-grid">
                  <label className="wide">
                    Time origin
                    <input
                      value={plan.origin}
                      maxLength={48}
                      placeholder="Enrollment"
                      onChange={(e) => update({ origin: e.target.value })}
                    />
                  </label>
                  <label className="wide">
                    Event of interest
                    <input
                      value={plan.endpoint}
                      maxLength={64}
                      placeholder="Death from any cause"
                      onChange={(e) => update({ endpoint: e.target.value })}
                    />
                  </label>
                  <label>
                    Time unit
                    <select value={plan.unit} onChange={(e) => update({ unit: e.target.value })}>
                      <option value="">Select unit</option>
                      {units.map((u) => (
                        <option key={u}>{u}</option>
                      ))}
                    </select>
                  </label>
                  {(['event', 'censored'] as const).map((k) => (
                    <label key={k}>
                      {k === 'event' ? 'Event code' : 'Right-censored code'}
                      <select
                        disabled={codes.length === 0 || codes.length > 2}
                        value={plan[k]}
                        onChange={(e) => update({ [k]: e.target.value })}
                      >
                        <option value="">
                          {codes.length === 1 ? 'None observed' : 'Select code'}
                        </option>
                        {codes.length <= 2 && codes.map((v) => <option key={v}>{v}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
                <p>
                  Use elapsed times from the same starting point. Right censoring means follow-up
                  ended without an observed event. Tied events count before censoring. No incomplete
                  rows are silently dropped.
                </p>
              </fieldset>
              {typeof preview === 'string' ? (
                <p role="status">{preview}</p>
              ) : (
                <>
                  <h3>Check the counts</h3>
                  <div className="study-scroll">
                    <table aria-label="Cohort preview">
                      <thead>
                        <tr>
                          <th>Cohort</th>
                          <th>Participants</th>
                          <th>Events</th>
                          <th>Censored</th>
                          <th>Time range ({plan.unit})</th>
                        </tr>
                      </thead>
                      <tbody>
                        {preview.map((g) => {
                          const n = g.observations.length,
                            events = g.observations.filter((o) => o.event).length,
                            times = g.observations.map((o) => o.time)
                          return (
                            <tr key={g.name}>
                              <td>{g.name}</td>
                              <td>{n}</td>
                              <td>{events}</td>
                              <td>{n - events}</td>
                              <td>
                                {Math.min(...times)} – {Math.max(...times)}
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                  <p>
                    Use public or synthetic data. Exports include cohort labels and observed times.
                    Participant IDs are used only to check uniqueness. This workflow does not
                    support delayed entry, competing risks, recurrent events or interval censoring.
                  </p>
                  <fieldset className="workflow-controls" disabled={!!project || running}>
                    <ComparisonOptions
                      table={table}
                      plan={plan}
                      names={preview.map((g) => g.name)}
                      change={(comparison) => update({ comparison })}
                    />
                  </fieldset>
                  {comparisonIssue && <p role="status">{comparisonIssue}</p>}
                  <label className="study-confirm">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => confirm(e.target.checked)}
                    />
                    I checked the time origin, units, status codes and cohort counts. Independent
                    participants and non-informative right censoring are reasonable assumptions
                    within each cohort.
                    {plan.comparison && ' I reviewed the selected comparison and its assumptions.'}
                  </label>
                  <button
                    className="primary"
                    disabled={running || !confirmed || !!comparisonIssue}
                    onClick={run}
                  >
                    Estimate survival
                  </button>
                </>
              )}
            </>
          )}
          {!table.sha256 && (
            <p>Run replay requires a secure browser context with file fingerprinting.</p>
          )}
        </div>
      </div>
    </div>
  )
}
