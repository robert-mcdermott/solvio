import { useMemo, useRef, useState } from 'react'
import { ArrowRight, Check, FileSpreadsheet, MonitorCheck, Table2, Upload } from 'lucide-react'
import { download } from './api'
import { readDataset, sampleTable, type Dataset } from './dataset'
import { analyze, profile, type Analysis, type Method, type MissingRule } from './descriptive'
import { compare, groupProblem, type Comparison } from './comparison'
import { AnalysisResults } from './AnalysisResults'
import './analysis.css'

export function DataAnalysis() {
  const picker = useRef<HTMLInputElement>(null)
  const [table, setTable] = useState<Dataset>()
  const [sample, setSample] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function open(file: File, example = false) {
    setSample(example)
    setError('')
    setLoading(true)
    setTable(undefined)
    try {
      setTable(await readDataset(file))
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
      <div className="analysis-local">
        <MonitorCheck size={17} aria-hidden="true" /> In this browser only · No model calls
      </div>
      {!table ? (
        <>
          <p>
            Explore a public, non-sensitive table. Review missing values, then summarize a
            measurement, compare groups or count categories.
          </p>
          <div className="analysis-picker">
            <FileSpreadsheet size={38} aria-hidden="true" />
            <h3>Start with a CSV or TSV</h3>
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
            onClick={() => open(new File([sampleTable], 'synthetic-visits.csv'), true)}
          >
            <Table2 size={20} aria-hidden="true" />
            <span>
              Try sample data<small>16 synthetic survey visits · 4 columns</small>
            </span>
            <ArrowRight size={18} aria-hidden="true" />
          </button>
          <small>
            Solvio keeps this analysis out of chat history. Closing this window clears the table.
            Use downloads to keep your results.
          </small>
        </>
      ) : (
        <ReviewTable sample={sample} table={table} reset={() => setTable(undefined)} />
      )}
    </div>
  )
}

function ReviewTable({
  table,
  reset,
  sample,
}: {
  sample: boolean
  table: Dataset
  reset: () => void
}) {
  const [rule, setRule] = useState<MissingRule>('blank')
  const [index, setIndex] = useState<number>()
  const [override, setOverride] = useState<Method>()
  const [unit, setUnit] = useState('')
  const [by, setBy] = useState<number>()
  const [result, setResult] = useState<Analysis | Comparison>()
  const [error, setError] = useState('')
  const columns = useMemo(() => profile(table, rule), [table, rule])
  const selected = index === undefined ? undefined : columns[index]
  const method =
    override ?? (selected?.invalid || selected?.leadingZero ? 'categorical' : 'numeric')
  const grouping = method === 'numeric' && by !== undefined ? columns[by] : undefined
  const observed = table.rows.length - (selected?.missing ?? 0)
  const problem = !selected
    ? ''
    : !observed
      ? 'This column has no observed values.'
      : method === 'numeric' && selected.invalid
        ? 'Check the numeric format in data ' +
          (selected.invalid === 1 ? 'row ' : 'rows ') +
          selected.invalidRows.join(', ') +
          (selected.invalid > 5 ? ' and others.' : '.') +
          ' Review missing markers or count categories.'
        : method === 'categorical' && selected.distinct > 30
          ? 'Choose a column with at most 30 categories.'
          : grouping
            ? groupProblem(grouping.distinct)
            : ''

  function run() {
    if (!selected || problem) return
    try {
      setResult(
        grouping
          ? compare(table, selected.index, grouping.index, rule, unit)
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
        <AnalysisResults table={table} analysis={result} back={() => setResult(undefined)} />
      ) : (
        <>
          <div className="data-review-heading">
            <h3>Choose a column</h3>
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
                    setIndex(column.index)
                    setBy(undefined)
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
              <label>
                Summarize as
                <select value={method} onChange={(e) => setOverride(e.target.value as Method)}>
                  <option value="numeric">Numeric measurement</option>
                  <option value="categorical">Category counts</option>
                </select>
              </label>
              {method === 'numeric' && (
                <label>
                  Unit (optional)
                  <input
                    maxLength={40}
                    value={unit}
                    placeholder="e.g. months"
                    onChange={(e) => setUnit(e.target.value)}
                  />
                </label>
              )}
              {method === 'numeric' && columns.length > 1 && (
                <label>
                  Group by
                  <select
                    value={by ?? ''}
                    onChange={(e) => {
                      if (e.target.value !== '') setOverride('numeric')
                      setBy(e.target.value === '' ? undefined : Number(e.target.value))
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
            </div>
          )}
          {problem || error ? (
            <p role="alert" className="notice">
              {problem || error}
            </p>
          ) : (
            selected && (
              <p role="status">
                <b>{selected.name}</b> · {observed.toLocaleString()} observed,{' '}
                {selected.missing.toLocaleString()} missing.{' '}
                {grouping
                  ? grouping.distinct +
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
              </p>
            )
          )}
          <div className="analysis-actions">
            {sample ? (
              <button
                className="link"
                onClick={() => download('synthetic-visits.csv', sampleTable, 'text/csv')}
              >
                Download sample
              </button>
            ) : (
              <small>Review your choices before calculating.</small>
            )}
            <button className="primary" disabled={!selected || !!problem} onClick={run}>
              {grouping ? 'Compare groups' : 'Run summary'}
              <ArrowRight aria-hidden="true" />
            </button>
          </div>
        </>
      )}
    </>
  )
}
