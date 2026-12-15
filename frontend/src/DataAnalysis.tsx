import { useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  Check,
  FileSpreadsheet,
  MonitorCheck,
  FileJson,
  Table2,
  Upload,
} from 'lucide-react'
import { download } from './api'
import { readDataset, sampleTable, type Dataset } from './dataset'
import { analyze, isMissing, profile, type Method, type MissingRule } from './descriptive'
import { correlate } from './correlation'
import type { Result } from './replay'
import { compare, groupProblem, followupProblem } from './comparison'
import { AnalysisResults } from './AnalysisResults'
import { readReplay, checkInput, checkReport, type Replay } from './replay'
import './analysis.css'

export function DataAnalysis() {
  const picker = useRef<HTMLInputElement>(null)
  const savedPicker = useRef<HTMLInputElement>(null)
  const [replay, setReplay] = useState<Replay>()
  const [table, setTable] = useState<Dataset>()
  const [sample, setSample] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function open(file: File, kind: 'table' | 'sample' | 'report' = 'table') {
    setSample(kind === 'sample')
    setError('')
    setLoading(true)
    setTable(undefined)
    try {
      if (kind === 'report') {
        setReplay(await readReplay(file))
      } else {
        const data = await readDataset(file)
        if (replay) checkInput(data, replay)
        setTable(data)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="data-analysis">
      <input
        ref={picker}
        type="file"
        hidden
        accept=".csv,.tsv"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) open(file)
        }}
      />
      <input
        type="file"
        hidden
        ref={savedPicker}
        accept=".json"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) open(file, 'report')
        }}
      />
      <div className="analysis-local">
        <MonitorCheck size={17} aria-hidden="true" /> Local until saved · No model calls
      </div>
      {!table ? (
        <>
          {replay ? (
            <div className="replay-source">
              <div className="data-review-heading">
                <h3>Replay analysis</h3>
                <button
                  className="link"
                  disabled={loading}
                  onClick={() => {
                    setReplay(undefined)
                    setError('')
                  }}
                >
                  Start over
                </button>
              </div>
              <strong>{replay.name}</strong>
              <small>
                {replay.input.rows.toLocaleString()} rows · {replay.input.columns} columns ·{' '}
                {replay.input.delimiter === ',' ? 'CSV' : 'TSV'}
              </small>
              <p>
                Choose the original table so Solvio can check its SHA-256 fingerprint before
                recalculating.
              </p>
            </div>
          ) : (
            <p>
              Explore a public, non-sensitive table. Review missing values, then summarize a
              measurement, compare groups or explore correlations.
            </p>
          )}
          <div className="analysis-picker">
            <FileSpreadsheet size={38} aria-hidden="true" />
            <h3>
              {replay
                ? 'Original ' + (replay.input.delimiter === ',' ? 'CSV' : 'TSV') + ' file'
                : 'Start with a CSV or TSV'}
            </h3>
            <small>UTF-8 with a header · Up to 1 MiB and 10,000 rows</small>
            <button className="primary" disabled={loading} onClick={() => picker.current?.click()}>
              <Upload aria-hidden="true" />
              {loading ? 'Reading table…' : 'Choose file'}
            </button>
          </div>
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
          <button
            className="sample-data"
            disabled={loading}
            onClick={() =>
              open(new File([sampleTable], 'synthetic-oncology-fatigue.csv'), 'sample')
            }
          >
            <Table2 size={20} aria-hidden="true" />
            <span>
              Try sample data<small>Oncology · 16 synthetic participants · 4 columns</small>
            </span>
            <ArrowRight size={18} aria-hidden="true" />
          </button>
          {!replay && (
            <button
              className="sample-data"
              disabled={loading}
              onClick={() => savedPicker.current?.click()}
            >
              <FileJson size={20} aria-hidden="true" />
              <span>
                Replay analysis<small>Open Analysis JSON and check the original table</small>
              </span>
              <ArrowRight size={18} aria-hidden="true" />
            </button>
          )}
          <small>
            Solvio keeps this analysis out of chat history. Closing this window clears the table.
            Use downloads to keep your results.
          </small>
        </>
      ) : (
        <ReviewTable
          replay={replay}
          clearReplay={() => setReplay(undefined)}
          sample={sample}
          table={table}
          reset={() => setTable(undefined)}
        />
      )}
    </div>
  )
}

function ReviewTable({
  table,
  reset,
  sample,
  replay,
  clearReplay,
}: {
  replay?: Replay
  clearReplay: () => void
  sample: boolean
  table: Dataset
  reset: () => void
}) {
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
  const [result, setResult] = useState<Result>()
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
      setResult(
        paired && y
          ? correlate(table, selected.index, y.index, rule, unit, yUnit)
          : grouping
            ? compare(table, selected.index, grouping.index, rule, unit, followup)
            : analyze(table, selected.index, method, rule, unit),
      )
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
        <button className="link" onClick={reset}>
          Change file
        </button>
      </div>
      {result ? (
        <AnalysisResults
          table={table}
          analysis={result}
          verification={replay && checkReport(result, replay)}
          savedFigure={replay?.figure}
          back={() => {
            clearReplay()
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
                clearReplay()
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
