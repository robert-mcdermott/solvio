import { useState } from 'react'
import { ChevronLeft, ChevronRight, Download, Settings2 } from 'lucide-react'
import { download } from './api'
import type { Dataset } from './dataset'
import { summaryCsv, type Analysis } from './descriptive'

type Group = Analysis['groups'][number]

function label(group: Group) {
  if (group.kind === 'missing') return 'Missing'
  if (group.kind === 'category') return '“' + group.value + '”'
  if (group.lower === group.upper) return String(group.lower)
  return '[' + group.lower + ', ' + group.upper + (group.inclusive ? ']' : ')')
}

function format(value: number | null) {
  if (value === null) return 'N/A'
  return String(Number(value.toPrecision(6)))
}

const pageSize = 8

export function AnalysisResults({
  table,
  analysis,
  back,
}: {
  table: Dataset
  analysis: Analysis
  back: () => void
}) {
  const [active, setActive] = useState<Group>()
  const [page, setPage] = useState(0)
  const { report, groups } = analysis
  const { column, statistics: stats, observed, missing } = report
  const max = Math.max(...groups.map((g) => g.rows.length))
  const metrics =
    stats &&
    ([
      ['Mean', stats.mean],
      ['Median', stats.median],
      ['Sample SD', stats.sampleSD],
      ['Minimum', stats.min],
      ['Q1', stats.q1],
      ['Q3', stats.q3],
      ['Maximum', stats.max],
    ] as const)

  return (
    <>
      <div className="data-review-heading" tabIndex={-1} ref={focusHeading}>
        <h3>
          {column.name}
          {column.unit && ' (' + column.unit + ')'}
        </h3>
        <button className="link" onClick={back}>
          <Settings2 size={15} aria-hidden="true" />
          Edit analysis
        </button>
      </div>
      <div className="analysis-counts">
        {observed.toLocaleString()} observed · {missing.toLocaleString()} missing (
        {((100 * missing) / table.rows.length).toFixed(1)}%)
      </div>
      {metrics && (
        <dl className="summary-stats">
          {metrics.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd title={value === null ? 'Requires at least two observations' : String(value)}>
                {format(value)}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <h3>{stats ? 'Value distribution' : 'Category counts'}</h3>
      <p className="chart-instructions">
        Select a bar to inspect its data rows.{' '}
        {stats &&
          stats.min !== stats.max &&
          'Each interval includes its left edge. Only the last includes both edges.'}
      </p>
      <div className="analysis-chart" role="group" aria-label="Row counts">
        {groups.map((group, i) => (
          <button
            key={i}
            disabled={!group.rows.length}
            aria-pressed={active === group}
            onClick={() => {
              setActive(group === active ? undefined : group)
              setPage(0)
            }}
          >
            <span>{label(group)}</span>
            <span aria-hidden="true" className="analysis-track">
              <span
                className={group.kind === 'missing' ? 'missing' : ''}
                style={{ width: (100 * group.rows.length) / max + '%' }}
              />
            </span>
            <strong>{group.rows.length.toLocaleString()}</strong>
          </button>
        ))}
      </div>
      {active && (
        <section key={groups.indexOf(active)} className="analysis-rows" ref={scrollRows}>
          <div className="data-review-heading">
            <strong role="status">
              {label(active)} · {page * pageSize + 1}–
              {Math.min((page + 1) * pageSize, active.rows.length)} of {active.rows.length}{' '}
              {active.rows.length === 1 ? 'row' : 'rows'}
            </strong>
            <div>
              <button
                className="icon"
                title="Previous rows"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft />
              </button>
              <button
                className="icon"
                title="Next rows"
                disabled={(page + 1) * pageSize >= active.rows.length}
                onClick={() => setPage(page + 1)}
              >
                <ChevronRight />
              </button>
            </div>
          </div>
          <table aria-label="Selected data rows">
            <thead>
              <tr>
                <th scope="col">Data row</th>
                <th scope="col">{column.name}</th>
              </tr>
            </thead>
            <tbody>
              {active.rows.slice(page * pageSize, (page + 1) * pageSize).map((n) => (
                <tr key={n}>
                  <th scope="row">{n}</th>
                  <td>{table.rows[n - 1][column.position - 1] || <i>Blank</i>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      <details className="analysis-methods">
        <summary>Methods and reproducibility</summary>
        <p>
          Data rows start at 1 after the header. Cell edges are trimmed.{' '}
          {report.missingRule === 'blank'
            ? 'Only blank cells count as missing.'
            : 'Blanks, NA, N/A and NULL count as missing, ignoring case.'}{' '}
          No values are imputed.
        </p>
        {stats ? (
          <p>
            Statistics use observed values only. Quartiles use linear interpolation at (n − 1)p.
            Sample SD uses n − 1 and requires two observations. Numeric intervals use up to 12 equal
            widths based on Sturges’ rule. Summary values are displayed to six significant digits.
            Exports retain full numeric precision.
          </p>
        ) : (
          <p>
            Labels are case-sensitive. Groups are sorted by count and then first appearance. Missing
            rows are listed last.
          </p>
        )}
        <p>
          Method · {report.version}
          <br />
          Input SHA-256 · {table.sha256 ?? 'Unavailable in this browser context'}
        </p>
      </details>
      <small>
        Downloads include the column name and any category labels. Keep the original file to
        reproduce the summary.
      </small>
      <div className="analysis-actions">
        <button
          className="subtle"
          onClick={() =>
            download(
              'solvio-analysis.json',
              JSON.stringify(report, null, 2) + '\n',
              'application/json',
            )
          }
        >
          <Download aria-hidden="true" />
          Analysis JSON
        </button>
        <button
          className="primary"
          onClick={() => download('solvio-summary.csv', summaryCsv(analysis), 'text/csv')}
        >
          <Download aria-hidden="true" />
          Summary CSV
        </button>
      </div>
    </>
  )
}

function focusHeading(el: HTMLDivElement | null) {
  el?.focus({ preventScroll: true })
  el?.closest('dialog')?.scrollTo(0, 0)
}

function scrollRows(el: HTMLElement | null) {
  el?.scrollIntoView({ block: 'nearest' })
}
