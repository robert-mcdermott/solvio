import { SkillSave } from './SkillSave'
import { survivalRecord, verifySkill, type SurvivalRecord, type ReusedSkill } from './skillHistory'
import type { SaveOptions } from './ProjectArtifacts'
import type { Recalculated } from './chatReplay'
import { survivalData } from './chatFigures'
import { unmatchedTerms } from './regressionPlan'
import { BringToChat } from './ChatResult'
import { survivalSummary } from './resultSummary'
import { runSurvival } from './survivalRunner'
import { bandAt } from './curveChecks'
import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronLeft, Download, MonitorCheck } from 'lucide-react'
import { measurement } from './descriptive'
import { download } from './api'
import type { Dataset } from './dataset'
import {
  atTime,
  endTime,
  checkSurvival,
  competingCount,
  eventCSV,
  initialSurvival,
  isSurvivalExample,
  legacySurvivalExample,
  kmFields,
  kmKeys,
  medianPlateau,
  readSurvival,
  requestedFollowUp,
  riskTicks,
  statusCodes,
  survivalExample,
  units,
  type SurvivalPlan,
  type SurvivalReport,
} from './survival'
import {
  adjustedAt,
  modelEntries,
  checkRisks,
  modelsCSV,
  modelNotes,
  predictionsCSV,
} from './competingModels'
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
function Results({
  report,
  initial,
  goal,
}: {
  report: SurvivalReport
  initial?: number
  goal?: string
}) {
  const { plan, curves } = report
  const aj = !!plan.competing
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
  const requested = requestedFollowUp(goal ?? '', plan.unit)
  const [selection, choose] = useState(() =>
    requested.warning
      ? ''
      : String(initial ?? requested.time ?? stops[Math.floor((stops.length - 1) / 2)]),
  )
  const entered = measurement(selection)
  const valid = entered !== null && entered >= 0 && entered <= endTime(curves)
  const time = valid ? entered : undefined
  const times =
    time === undefined || stops.includes(time) ? stops : [...stops, time].sort((a, b) => a - b)
  const [bands, shade] = useState(!!report.models?.gray?.result?.adjusted.checks)
  const [error, fail] = useState('')
  function inspect(target: number) {
    choose(
      String(
        stops.reduce((best, t) => (Math.abs(target - t) < Math.abs(target - best) ? t : best)),
      ),
    )
  }
  const adjusted = report.models?.gray?.result?.adjusted
  async function exportFigure(standardized = false) {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      download(
        standardized
          ? 'solvio-standardized-incidence.svg'
          : aj
            ? 'solvio-incidence.svg'
            : 'solvio-kaplan-meier.svg',
        renderToStaticMarkup(
          <SurvivalFigure
            report={report}
            adjusted={standardized ? adjusted : undefined}
            bands={bands}
          />,
        ),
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
      {adjusted && (
        <div className="study-scroll">
          <SurvivalFigure
            report={report}
            adjusted={adjusted}
            bands={bands}
            time={time}
            inspect={inspect}
          />
        </div>
      )}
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
          {requested.warning} Enter a follow-up time between 0 and {endTime(curves)} {plan.unit}.
        </p>
      ) : (
        <div className="study-scroll" aria-live="polite">
          <table
            aria-label={aj ? 'Incidence at selected follow-up' : 'Survival at selected follow-up'}
          >
            <thead>
              <tr>
                <th>Cohort</th>
                <th>At risk</th>
                <th>Events</th>
                <th>Censored</th>
                <th>{aj ? 'Cumulative incidence' : 'Survival'}</th>
                {aj && <th>Competing incidence</th>}
                <th>{aj ? 'Observed target 95% interval' : '95% interval'}</th>
                {adjusted && <th>Standardized target</th>}
              </tr>
            </thead>
            <tbody>
              {curves.map((c, i) => {
                const s = atTime(c, time)
                const limits =
                  adjusted && s.incidence && bandAt(adjusted, time, adjustedAt(adjusted, i, time))
                return (
                  <tr key={c.name}>
                    <td>{c.name}</td>
                    <td>{s.risk}</td>
                    <td>{s.events}</td>
                    <td>{s.censored}</td>
                    <td>{percent(aj ? (s.incidence?.target ?? null) : s.survival)}</td>
                    {aj && <td>{percent(s.incidence?.other ?? null)}</td>}
                    <td>{s.lower === null ? '—' : percent(s.lower) + ' – ' + percent(s.upper)}</td>
                    {adjusted && (
                      <td>
                        {s.incidence ? percent(adjustedAt(adjusted, i, time)) : '—'}
                        {limits && (
                          <small>
                            95% band {percent(limits[0])} – {percent(limits[1])}
                          </small>
                        )}
                      </td>
                    )}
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
      {report.models && (
        <>
          <h3>Competing-risk models</h3>
          <div className="study-scroll">
            <table aria-label="Competing-risk model estimates">
              <thead>
                <tr>
                  <th>Model and event</th>
                  <th>Term</th>
                  <th>Ratio</th>
                  <th>95% interval</th>
                  <th>Wald p</th>
                </tr>
              </thead>
              <tbody>
                {modelEntries(report.models, plan).map(({ title, fit, measure }) =>
                  fit?.result?.coefficients.map((term, i) => (
                    <tr key={title + i}>
                      <td>{title}</td>
                      <td>{term.name}</td>
                      <td>
                        {measure} {+term.hr.toPrecision(4)}
                      </td>
                      <td>
                        {+term.lower.toPrecision(4)} – {+term.upper.toPrecision(4)}
                      </td>
                      <td>{term.p < 0.001 ? '<0.001' : term.p.toFixed(3)}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
          {time !== undefined &&
            modelNotes(report.models, plan, curves, time, true).map((note, i) => (
              <p key={i}>{note}</p>
            ))}
          <button
            className="subtle"
            onClick={() =>
              download('solvio-risk-models.csv', modelsCSV(report.models!, plan), 'text/csv')
            }
          >
            Model estimates CSV
          </button>
          {adjusted && (
            <>
              <button className="subtle" onClick={() => exportFigure(true)}>
                Standardized SVG
              </button>
              <button
                className="subtle"
                onClick={() =>
                  download(
                    'solvio-standardized.csv',
                    predictionsCSV(adjusted, curves, plan),
                    'text/csv',
                  )
                }
              >
                Standardized curves CSV
              </button>
            </>
          )}
        </>
      )}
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
              <th>{aj ? 'Competing events' : 'Median (' + plan.unit + ')'}</th>
            </tr>
          </thead>
          <tbody>
            {curves.map((c) => (
              <tr key={c.name}>
                <td>{c.name}</td>
                <td>{c.n}</td>
                <td>{c.events}</td>
                <td>{c.n - c.events - competingCount(c)}</td>
                <td>{aj ? competingCount(c) : (c.median ?? 'Not reached')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        {aj ? (
          <>
            Aalen–Johansen cumulative incidence accounts for {plan.competing!.name} as a competing
            event. Intervals for the target use a pointwise normal approximation bounded to 0–100%.
            No interval is shown at zero variance. Estimates stop at last follow-up.
          </>
        ) : (
          <>
            Median is the first time estimated survival reaches 50% or less. Pointwise 95% intervals
            use Greenwood variance and a log–log transformation. Intervals are blank at 0% and 100%.
            No estimate is shown beyond each cohort’s last observation.
          </>
        )}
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
  const [reopened, setReopened] = useState(false)
  const [confirmed, confirm] = useState(false)
  const [report, setReport] = useState<SurvivalReport | undefined>(replay?.report)
  const [message, notify] = useState('')
  const scroll = useRef<HTMLDivElement>(null)
  const file = useRef<HTMLInputElement>(null)
  const codes = statusCodes(table, plan.columns.status)
  const aj = !!plan.competing
  const unsupported =
    !replay &&
    !project &&
    /\b(?:gray['’]?s? test|delayed entry|recurrent events?|interval[ -]censored|time[ -]varying|left truncation)\b/i.test(
      goal ?? '',
    )
  const incompatible = aj && !replay && !reopened && /\b(?:log[ -]?rank)\b/i.test(goal ?? '')
  const omitted =
    !project &&
    !replay &&
    !reopened &&
    unmatchedTerms(
      goal ?? '',
      plan.risks || plan.comparison?.cox
        ? [plan.columns.group, ...(plan.risks ?? plan.comparison!).covariates]
            .filter((i) => i >= 0)
            .map((i) => table.columns[i])
        : [],
    )
  const preview = useMemo(() => {
    if (incompatible)
      return 'The ordinary log-rank comparison needs a single event type. Review a competing-risk model instead.'
    if (unsupported)
      return 'This request needs a different method. Supported designs use a common time origin, one first event per participant and fixed baseline predictors. Gray’s test is unavailable.'
    try {
      return checkSurvival(table, plan)
    } catch (e) {
      return (e as Error).message
    }
  }, [table, plan, unsupported, incompatible])
  const [resultsTab, setResultsTab] = useState(
    !!replay?.report.inference && replay.time === undefined,
  )
  let comparisonIssue = ''
  if (plan.risks && typeof preview !== 'string') {
    try {
      checkRisks(
        table,
        plan,
        preview.map((g) => g.name),
        plan.risks,
      )
    } catch (e) {
      comparisonIssue = (e as Error).message
    }
  }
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
    setReopened(false)
    const next = { ...plan, ...patch }
    if (patch.columns) {
      next.comparison = undefined
      if (next.risks && next.competing) {
        const group = next.columns.group
        const values = group >= 0 ? [...new Set(table.rows.map((r) => r[group]))] : []
        next.risks = {
          ...next.risks,
          reference:
            values.length > 1
              ? values.includes(next.risks.reference)
                ? next.risks.reference
                : values[0]
              : '',
          covariates: next.risks.covariates.filter((i) => !Object.values(next.columns).includes(i)),
        }
      } else next.risks = undefined
    }
    setPlan(next)
    confirm(false)
    notify('')
  }
  async function reopen(f: File) {
    try {
      if (f.size > 4000000) throw Error('Select a smaller run JSON.')
      setPlan(readSurvival(table, await f.text()))
      setReopened(true)
      confirm(false)
      notify(
        'Recalculation matches the file. Confirm the saved coding and study assumptions again.',
      )
    } catch (e) {
      notify(e instanceof SyntaxError ? 'Choose a valid run JSON.' : (e as Error).message)
    }
  }
  const [verified, setVerified] = useState<SurvivalRecord>()
  const [running, setRunning] = useState(false)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])
  async function run() {
    active.current = new AbortController()
    setRunning(true)
    try {
      const chosen =
        plan.comparison?.cox && !project && !replay && !reopened
          ? { ...plan, comparison: { ...plan.comparison, kmCheck: true } }
          : plan
      const next = await runSurvival(table, chosen, active.current.signal)
      if (project) {
        const current = await survivalRecord(table, next)
        await verifySkill(project.base.snapshot, current)
        setVerified(current)
      }
      changeView(next)
    } catch (e) {
      notify((e as Error).message)
    } finally {
      active.current = null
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
            <h2>
              {aj
                ? 'Cumulative incidence'
                : plan.comparison?.cox
                  ? 'Survival and Cox regression'
                  : 'Kaplan–Meier survival'}
            </h2>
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
              {!aj && (
                <SkillSave
                  options={saveOptions}
                  base={project?.base}
                  checked={verified}
                  prepare={() => survivalRecord(table, report)}
                />
              )}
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
                  <p>
                    To keep the interactive plot with these results, choose{' '}
                    <strong>Survival curves</strong>, review the follow-up time and choose{' '}
                    <strong>Save chart and settings</strong>.
                  </p>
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
                  goal={replay || reopened || project ? undefined : goal}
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
                            ...(k === 'status'
                              ? {
                                  event: '',
                                  censored: '',
                                  competing:
                                    aj || statusCodes(table, Number(e.target.value)).length === 3
                                      ? { code: '', name: '' }
                                      : undefined,
                                }
                              : {}),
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
                <p>
                  {aj
                    ? 'A competing event prevents the outcome from happening first. Confirm all codes before estimating cumulative incidence.'
                    : 'Use Kaplan–Meier for right censoring. Cox regression estimates hazard ratios with fixed baseline predictors. Verify the reference group and every requested predictor.'}
                </p>
                <label>
                  <input
                    type="checkbox"
                    checked={aj}
                    disabled={codes.length >= 3}
                    onChange={(e) =>
                      update({
                        competing: e.target.checked ? { code: '', name: '' } : undefined,
                        comparison: undefined,
                        risks: undefined,
                      })
                    }
                  />{' '}
                  Account for a competing event
                </label>
                {codes.length > 3 && (
                  <p role="alert">
                    This analysis supports a single competing cause. Check your status codes.
                  </p>
                )}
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
                      placeholder={aj ? 'Target event' : 'Death from any cause'}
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
                        disabled={codes.length === 0 || codes.length > (aj ? 3 : 2)}
                        value={plan[k]}
                        onChange={(e) => update({ [k]: e.target.value })}
                      >
                        <option value="">
                          {codes.length === 1 || (aj && k === 'censored')
                            ? 'None observed'
                            : 'Select code'}
                        </option>
                        {codes.length <= (aj ? 3 : 2) &&
                          codes.map((v) => <option key={v}>{v}</option>)}
                      </select>
                    </label>
                  ))}
                  {plan.competing && (
                    <>
                      <label>
                        Competing event code
                        <select
                          value={plan.competing.code}
                          onChange={(e) =>
                            update({ competing: { ...plan.competing!, code: e.target.value } })
                          }
                        >
                          <option value="">Select code</option>
                          {codes.map((v) => (
                            <option key={v}>{v}</option>
                          ))}
                        </select>
                      </label>
                      <label>
                        Competing event name
                        <input
                          maxLength={64}
                          value={plan.competing.name}
                          onChange={(e) =>
                            update({ competing: { ...plan.competing!, name: e.target.value } })
                          }
                        />
                      </label>
                    </>
                  )}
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
                          {aj && <th>Competing</th>}
                          <th>Time range ({plan.unit})</th>
                        </tr>
                      </thead>
                      <tbody>
                        {preview.map((g) => {
                          const n = g.observations.length,
                            events = g.observations.filter((o) => o.event).length,
                            competing = g.observations.filter((o) => o.competing).length,
                            times = g.observations.map((o) => o.time)
                          return (
                            <tr key={g.name}>
                              <td>{g.name}</td>
                              <td>{n}</td>
                              <td>{events}</td>
                              <td>{n - events - competing}</td>
                              {aj && <td>{competing}</td>}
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
                    support delayed entry, recurrent events or interval censoring.
                  </p>
                  {aj && (
                    <p>
                      Aalen–Johansen estimates the observed probability of each first event. Review
                      any additional models below.
                    </p>
                  )}
                  {
                    <fieldset className="workflow-controls" disabled={!!project || running}>
                      <ComparisonOptions
                        table={table}
                        plan={plan}
                        names={preview.map((g) => g.name)}
                        changeRisks={(risks) => update({ risks })}
                        change={(comparison) => update({ comparison })}
                      />
                    </fieldset>
                  }
                  {omitted && (
                    <p role="alert" className="km-caution">
                      I couldn't match “{omitted}” to the selected model terms. Check the cohort and
                      baseline predictors before continuing. Only the selected terms will be used.
                    </p>
                  )}
                  {comparisonIssue && <p role="status">{comparisonIssue}</p>}
                  <label className="study-confirm">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => confirm(e.target.checked)}
                    />
                    {omitted && 'I accept the model as selected despite the unmatched terms. '}I
                    checked the time origin, units, status codes and cohort counts. Independent
                    participants and non-informative right censoring are reasonable assumptions
                    within each cohort.
                    {(plan.comparison || plan.risks) &&
                      ' I reviewed the selected comparison and its assumptions.'}
                  </label>
                  <button
                    className="primary"
                    disabled={running || !confirmed || !!comparisonIssue}
                    onClick={run}
                  >
                    {running && plan.risks?.uncertainty
                      ? 'Refitting bootstrap samples…'
                      : aj
                        ? 'Estimate cumulative incidence'
                        : 'Estimate survival'}
                  </button>
                  {running && plan.risks?.uncertainty && (
                    <button className="subtle" onClick={() => active.current?.abort()}>
                      Cancel bootstrap
                    </button>
                  )}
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
