import { useMemo, useRef, useState } from 'react'
import { ArrowRight, Check, ChevronLeft, FileJson } from 'lucide-react'
import { download } from './api'
import { sampleTable, type Dataset } from './dataset'
import { isMissing, profile, type Method, type MissingRule } from './descriptive'
import { calculate, id, type Plan } from './dataPlans'
import { groupProblem, followupProblem } from './comparison'
import { AnalysisResults } from './AnalysisResults'
import { readReplay, checkInput, checkReport, type Replay, type Result } from './replay'
import './analysis.css'

export function ReplayAnalysis({
  table,
  open,
}: {
  table: Dataset
  open: (report: Replay) => void
}) {
  const picker = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  async function verify(file: File) {
    setError('')
    setLoading(true)
    try {
      const report = await readReplay(file)
      checkInput(table, report)
      open(report)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }
  return (
    <>
      <input
        type="file"
        hidden
        ref={picker}
        accept=".json"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) void verify(file)
        }}
      />
      <button
        className="link"
        disabled={loading}
        title="Check a saved Analysis JSON against this table"
        onClick={() => picker.current?.click()}
      >
        <FileJson size={16} aria-hidden="true" />
        Replay analysis
      </button>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </>
  )
}

export function ReviewTable({
  table,
  back,
  sample,
  report,
}: {
  report?: Replay
  sample: boolean
  table: Dataset
  back: () => void
}) {
  const [replay, setReplay] = useState(report)
  const [rule, setRule] = useState<MissingRule>(replay?.rule ?? 'blank')
  const [index, setIndex] = useState<number | undefined>(replay && replay.column.position - 1)
  const [override, setOverride] = useState<Method | undefined>(replay?.method)
  const [unit, setUnit] = useState(replay?.unit ?? '')
  const [by, setBy] = useState<number | undefined>(replay?.groupBy && replay.groupBy.position - 1)
  const [followup, setFollowup] = useState(replay?.saved.version === 'solvio-followup-1')
  const [paired, setPaired] = useState(!!replay?.yColumn)
  const [yIndex, setYIndex] = useState<number | undefined>(
    replay?.yColumn && replay.yColumn.position - 1,
  )
  const [yUnit, setYUnit] = useState(replay?.yColumn?.unit ?? '')
  const [result, setResult] = useState<{ plan: Plan; analysis: Result }>()
  const [error, setError] = useState('')
  const columns = useMemo(() => profile(table, rule), [table, rule])
  const selected = index === undefined ? undefined : columns[index]
  const method =
    override ?? (selected?.invalid || selected?.leadingZero ? 'categorical' : 'numeric')
  const y = yIndex === undefined ? undefined : columns[yIndex]
  const grouping = !paired && method === 'numeric' && by !== undefined ? columns[by] : undefined
  const observed = table.rows.length - (selected?.missing ?? 0)
  const invalidColumn = selected?.invalid
    ? selected
    : paired && y?.invalid
      ? y
      : followup && grouping?.invalid
        ? grouping
        : undefined
  const problem = !selected
    ? ''
    : !paired && !observed
      ? 'This column has no observed values.'
      : (paired || method === 'numeric') && invalidColumn
        ? 'Check the numeric format in ' +
          invalidColumn.name +
          ' at data ' +
          (invalidColumn.invalid === 1 ? 'row ' : 'rows ') +
          invalidColumn.invalidRows.join(', ') +
          (invalidColumn.invalid > 5 ? ' and others.' : '.') +
          ' Review missing markers or count categories.'
        : paired
          ? ''
          : method === 'categorical' && selected.distinct > 30
            ? 'Choose a column with at most 30 categories.'
            : grouping
              ? followup
                ? followupProblem(grouping.missing, table.rows.length)
                : groupProblem(grouping.distinct)
              : ''

  function run() {
    if (!selected || problem || (paired && !y)) return
    try {
      const other = paired ? y : grouping
      const plan: Plan = {
        operation: paired
          ? 'scatter'
          : grouping
            ? followup
              ? 'followup'
              : 'groups'
            : method === 'numeric'
              ? 'summary'
              : 'counts',
        x: id(selected.index),
        y: other ? id(other.index) : null,
        unit: paired || method === 'numeric' ? unit : '',
        yUnit: paired ? yUnit : '',
        missing: rule,
      }
      setResult({ plan, analysis: calculate(table, plan) })
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <>
      <div className="analysis-file">
        <div>
          <strong>{table.name}</strong>
          <small>
            {table.rows.length.toLocaleString()} {table.rows.length === 1 ? 'row' : 'rows'} ·{' '}
            {columns.length} {columns.length === 1 ? 'column' : 'columns'} ·{' '}
            {table.delimiter === ',' ? 'CSV' : 'TSV'}
          </small>
        </div>
        <button className="link" onClick={back}>
          <ChevronLeft size={16} /> Back to table
        </button>
      </div>
      {result ? (
        <AnalysisResults
          table={table}
          analysis={result.analysis}
          plan={result.plan}
          verification={replay && checkReport(result.analysis, replay)}
          savedFigure={replay?.figure}
          back={() => {
            setReplay(undefined)
            setResult(undefined)
          }}
        />
      ) : replay ? (
        <div className="replay-review">
          <div className="replay-status" role="status">
            <Check size={18} aria-hidden="true" />
            Original table matches the saved fingerprint
          </div>
          <h3>Review saved settings</h3>
          <dl>
            <dt>Analysis</dt>
            <dd>
              {replay.yColumn
                ? 'Scatter plot and correlation'
                : replay.groupBy
                  ? followup
                    ? 'Baseline by follow-up status'
                    : 'Group comparison'
                  : replay.method === 'numeric'
                    ? 'Numeric summary'
                    : 'Category counts'}
            </dd>
            <dt>{replay.yColumn ? 'X axis' : 'Column'}</dt>
            <dd>
              {replay.column.name}
              {replay.unit && ' (' + replay.unit + ')'}
            </dd>
            {replay.yColumn && (
              <>
                <dt>Y axis</dt>
                <dd>
                  {replay.yColumn.name}
                  {replay.yColumn.unit && ' (' + replay.yColumn.unit + ')'}
                </dd>
              </>
            )}
            {replay.groupBy && (
              <>
                <dt>{followup ? 'Follow-up measurement' : 'Group by'}</dt>
                <dd>{replay.groupBy.name}</dd>
              </>
            )}
            <dt>Missing values</dt>
            <dd>{replay.rule === 'blank' ? 'Blanks only' : 'Blanks, NA, N/A and NULL'}</dd>
            {replay.figure && (
              <>
                <dt>{replay.yColumn ? 'Scatter plot' : 'Box plot'}</dt>
                <dd>
                  {replay.figure.width} mm ·{' '}
                  {replay.figure.palette === 'mono' ? 'Monochrome' : 'Teal'}
                </dd>
              </>
            )}
            <dt>Saved analysis</dt>
            <dd>{replay.name}</dd>
          </dl>
          <p>
            Solvio will calculate from the table and compare the new results with the saved report.
          </p>
          {(problem || error) && (
            <p className="notice" role="alert">
              {problem || error}
            </p>
          )}
          <div className="analysis-actions">
            <button
              className="link"
              onClick={() => {
                setReplay(undefined)
                setError('')
              }}
            >
              Edit settings
            </button>
            <button
              className="primary"
              onClick={run}
              disabled={!selected || !!problem || (paired && !y)}
            >
              Recalculate
              <ArrowRight aria-hidden="true" />
            </button>
          </div>
        </div>
      ) : (
        <>
          {columns.length > 1 && (
            <div className="analysis-mode" role="group" aria-label="Analysis type">
              <button
                aria-pressed={!paired}
                onClick={() => {
                  setPaired(false)
                  setError('')
                }}
              >
                Summary &amp; groups
              </button>
              <button
                aria-pressed={paired}
                onClick={() => {
                  setPaired(true)
                  setError('')
                }}
              >
                Scatter &amp; correlation
              </button>
            </div>
          )}
          <div className="data-review-heading">
            <h3>{paired ? 'Choose the X axis' : 'Choose a column'}</h3>
            <label>
              Missing values
              <select value={rule} onChange={(e) => setRule(e.target.value as MissingRule)}>
                <option value="blank">Blanks only</option>
                <option value="common">Blanks, NA, N/A and NULL</option>
              </select>
            </label>
          </div>
          <div className="column-list" role="group" aria-label="Columns">
            {columns.map((column) => (
              <button
                key={column.index}
                aria-pressed={index === column.index}
                onClick={() => {
                  if (column.index !== index) {
                    setUnit('')
                    if (column.index === yIndex) {
                      setYIndex(undefined)
                      setYUnit('')
                    }
                    setIndex(column.index)
                    setBy(undefined)
                    setFollowup(false)
                    setOverride(undefined)
                    setError('')
                  }
                }}
              >
                <span className="column-mark">
                  {index === column.index && <Check size={14} aria-hidden="true" />}
                </span>
                <span>
                  <strong>{column.name}</strong>
                  <small>
                    {column.examples
                      .map((x) => (x.length > 50 ? x.slice(0, 49) + '…' : x))
                      .join(' · ') || 'No values'}
                  </small>
                </span>
                <span>
                  {column.missing.toLocaleString()} missing
                  <small>{column.distinct.toLocaleString()} distinct</small>
                </span>
              </button>
            ))}
          </div>
          {selected && (
            <div className="analysis-options">
              {paired ? (
                <label>
                  Y axis
                  <select
                    value={yIndex ?? ''}
                    onChange={(e) => {
                      setYUnit('')
                      setYIndex(e.target.value === '' ? undefined : Number(e.target.value))
                      setError('')
                    }}
                  >
                    <option value="">Choose a measurement</option>
                    {columns
                      .filter((c) => c.index !== index)
                      .map((c) => (
                        <option key={c.index} value={c.index}>
                          {c.name}
                        </option>
                      ))}
                  </select>
                </label>
              ) : (
                <label>
                  Summarize as
                  <select value={method} onChange={(e) => setOverride(e.target.value as Method)}>
                    <option value="numeric">Numeric measurement</option>
                    <option value="categorical">Category counts</option>
                  </select>
                </label>
              )}
              {(paired || method === 'numeric') && (
                <label>
                  {paired ? 'X unit (optional)' : 'Unit (optional)'}
                  <input
                    maxLength={40}
                    value={unit}
                    placeholder="e.g. months"
                    onChange={(e) => setUnit(e.target.value)}
                  />
                </label>
              )}
              {paired && (
                <label>
                  Y unit (optional)
                  <input
                    maxLength={40}
                    disabled={!y}
                    value={yUnit}
                    placeholder="e.g. points"
                    onChange={(e) => setYUnit(e.target.value)}
                  />
                </label>
              )}
              {!paired && method === 'numeric' && columns.length > 1 && (
                <label>
                  Group by
                  <select
                    value={by ?? ''}
                    onChange={(e) => {
                      if (e.target.value !== '') setOverride('numeric')
                      setBy(e.target.value === '' ? undefined : Number(e.target.value))
                      setFollowup(false)
                    }}
                  >
                    <option value="">All rows</option>
                    {columns
                      .filter((c) => c.index !== selected.index)
                      .map((c) => (
                        <option key={c.index} value={c.index}>
                          {c.name} · {c.distinct} distinct
                        </option>
                      ))}
                  </select>
                </label>
              )}
              {grouping && (
                <label>
                  Group definition
                  <select
                    value={followup ? 'followup' : 'groups'}
                    onChange={(e) => {
                      setError('')
                      setFollowup(e.target.value === 'followup')
                    }}
                  >
                    <option value="groups">Distinct labels</option>
                    <option value="followup">Follow-up recorded or missing</option>
                  </select>
                </label>
              )}
            </div>
          )}
          {problem || error ? (
            <p role="alert" className="notice">
              {problem || error}
            </p>
          ) : (
            selected && (
              <p role="status">
                {paired ? (
                  y ? (
                    <>
                      <b>
                        {table.rows
                          .filter(
                            (row) =>
                              !isMissing(row[selected.index], rule) &&
                              !isMissing(row[y.index], rule),
                          )
                          .length.toLocaleString()}{' '}
                        complete pairs
                      </b>{' '}
                      out of {table.rows.length.toLocaleString()} rows. Check for identifiers, coded
                      categories and repeated visits.
                    </>
                  ) : (
                    'Choose a second numeric measurement. The missing-value rule applies to both axes.'
                  )
                ) : (
                  <>
                    <b>{selected.name}</b> · {observed.toLocaleString()} observed,{' '}
                    {selected.missing.toLocaleString()} missing.{' '}
                    {grouping
                      ? followup
                        ? 'Compare available baseline values by follow-up status. Verify one row per participant and confirm the columns are in time order.'
                        : grouping.distinct +
                          ' labeled groups. ' +
                          (grouping.missing
                            ? 'Rows without a group label (' +
                              grouping.missing +
                              ') are shown separately. '
                            : '') +
                          'Check that units match across groups.'
                      : method === 'numeric'
                        ? 'Check for identifiers, coded categories and mixed units. Missing rows are excluded from statistics.'
                        : 'Labels are case-sensitive. Counts use all rows, including a separate group for missing values.'}
                  </>
                )}
              </p>
            )
          )}
          <div className="analysis-actions">
            {sample ? (
              <button
                className="link"
                onClick={() => download('synthetic-oncology-fatigue.csv', sampleTable, 'text/csv')}
              >
                Download sample
              </button>
            ) : (
              <small>Review your choices before calculating.</small>
            )}
            <button className="primary" disabled={!selected || !!problem} onClick={run}>
              {paired ? 'Plot pairs' : grouping ? 'Compare groups' : 'Run summary'}
              <ArrowRight aria-hidden="true" />
            </button>
          </div>
        </>
      )}
    </>
  )
}
