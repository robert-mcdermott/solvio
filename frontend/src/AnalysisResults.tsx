import { tableFigure } from './chatFigures'
import { BringToChat } from './ChatResult'
import { tableSummary, isSample } from './resultSummary'
import { useState } from 'react'
import { ChevronLeft, ChevronRight, Download, Settings2 } from 'lucide-react'
import { download } from './api'
import type { FigureProps } from './PlotTools'
import { ScatterView } from './ScatterView'
import { correlationCsv } from './correlation'
import { analysisJson, type FigureSettings, type Result } from './replay'
import { displayNumber } from './boxPlot'
import type { Dataset } from './dataset'
import { groupLabel, comparisonCsv, type Comparison } from './comparison'
import { ComparisonView } from './ComparisonView'
import { summaryCsv, type Analysis } from './descriptive'

type Group = Analysis['groups'][number] | Comparison['series'][number]

function label(group: Group) {
  if (!('kind' in group)) return group.value === null ? 'Missing label' : '“' + group.value + '”'
  if (group.kind === 'missing') return 'Missing'
  if (group.kind === 'category') return '“' + group.value + '”'
  if (group.lower === group.upper) return String(group.lower)
  return '[' + group.lower + ', ' + group.upper + (group.inclusive ? ']' : ')')
}

const pageSize = 8

export function defaultFigure(): FigureSettings {
  return {
    width: window.matchMedia('(max-width: 580px)').matches ? 85 : 175,
    palette: 'teal',
  }
}

export function AnalysisResults({
  plan,
  table,
  analysis,
  back,
  backLabel = 'Edit analysis',
  verification,
  savedFigure,
  controls,
}: {
  plan?: import('./dataPlans').Plan
  controls?: FigureProps
  verification?: { matched: boolean; field?: string }
  savedFigure?: FigureSettings
  table: Dataset
  analysis: Result
  backLabel?: string
  back: () => void
}) {
  const [localFigure, setLocalFigure] = useState(savedFigure ?? defaultFigure)
  const { figure, onFigure: setFigure } = controls ?? {
    figure: localFigure,
    onFigure: setLocalFigure,
  }
  const [active, setActive] = useState<Group>()
  const [page, setPage] = useState(0)
  const { report } = analysis
  const { column, observed, missing } = report
  const paired = 'points' in analysis ? analysis : undefined
  const grouped = 'series' in analysis ? analysis : undefined
  const groups = 'groups' in analysis ? analysis.groups : []
  const stats = 'statistics' in report ? report.statistics : null
  const max = Math.max(1, ...groups.map((g) => g.rows.length))

  function inspect(group: Group) {
    setActive(group === active ? undefined : group)
    setPage(0)
  }
  const allGroups: Group[] = grouped?.series ?? groups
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
          {paired && 'X · '}
          {column.name}
          {column.unit && ' (' + column.unit + ')'}
          {paired &&
            '  /  Y · ' +
              paired.report.yColumn.name +
              (paired.report.yColumn.unit ? ' (' + paired.report.yColumn.unit + ')' : '')}
          {grouped && ' by ' + groupLabel(grouped.report)}
        </h3>
        <button className="link" onClick={back}>
          <Settings2 size={15} aria-hidden="true" />
          {backLabel}
        </button>
      </div>
      <BringToChat
        source={
          plan
            ? () => ({
                input: table.sha256,
                report: analysis.report,
                settings: { kind: 'table', plan },
              })
            : undefined
        }
        plot={
          paired || report.version === 'solvio-followup-1'
            ? () => tableFigure(analysis)!
            : undefined
        }
        build={() => tableSummary(analysis, isSample(table))}
      />
      {!paired && (
        <div className="analysis-counts">
          {report.version === 'solvio-followup-1' && 'Baseline · '}
          {observed.toLocaleString()} observed · {missing.toLocaleString()} missing (
          {((100 * missing) / table.rows.length).toFixed(1)}%)
        </div>
      )}
      {verification?.matched === true && (
        <div role="status" className="replay-status">
          Table fingerprint and recalculated results match the saved analysis.
        </div>
      )}
      {verification?.matched === false && (
        <p className="notice" role="alert">
          The table fingerprint matches. The first difference in the saved report is at{' '}
          <code>{verification.field}</code>. Solvio shows and exports only the recalculated results.
        </p>
      )}
      {paired ? (
        <ScatterView data={paired} table={table} figure={figure} onFigure={setFigure} />
      ) : grouped ? (
        <ComparisonView
          comparison={grouped}
          figure={figure}
          onFigure={setFigure}
          active={active ? allGroups.indexOf(active) : -1}
          inspect={inspect}
        />
      ) : (
        <>
          {metrics && (
            <dl className="summary-stats">
              {metrics.map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd title={value === null ? 'Requires at least two observations' : String(value)}>
                    {displayNumber(value)}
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
                onClick={() => inspect(group)}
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
        </>
      )}
      {active && (
        <section key={allGroups.indexOf(active)} className="analysis-rows" ref={scrollRows}>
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
                {grouped && <th scope="col">{grouped.report.groupBy.name}</th>}
                <th scope="col">{column.name}</th>
              </tr>
            </thead>
            <tbody>
              {active.rows.slice(page * pageSize, (page + 1) * pageSize).map((n) => (
                <tr key={n}>
                  <th scope="row">{n}</th>
                  {grouped && (
                    <td>
                      {table.rows[n - 1][grouped.report.groupBy.position - 1] || <i>Blank</i>}
                    </td>
                  )}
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
        {paired ? (
          <p>
            Both coefficients use the same complete pairs. Pearson r measures linear association.
            Spearman ρ measures monotonic association using average ranks for ties after excluding
            incomplete rows. Each row counts once. Repeated visits, outliers and missing data may
            affect the results. No causal or significance test is implied.
          </p>
        ) : stats || grouped ? (
          <p>
            Statistics use observed values only. Quartiles use linear interpolation at (n − 1)p.
            Sample SD uses n − 1 and requires two observations.{' '}
            {report.version === 'solvio-followup-1'
              ? 'Follow-up status uses the missing-value rule on the selected follow-up column. Rows missing baseline count toward coverage only. The mean difference subtracts the recorded group from the missing group. Whiskers span the observed range. This is a descriptive comparison.'
              : grouped
                ? 'Groups follow first appearance and preserve case. The missing-label group comes last. Whiskers span the full observed range. Each row counts once, even with repeated visits. No significance tests are performed.'
                : 'Numeric intervals use up to 12 equal widths based on Sturges’ rule.'}{' '}
            Summary values are displayed to six significant digits. Exports retain full numeric
            precision.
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
        {paired
          ? 'The SVG reveals individual observations. CSV and JSON contain summaries and axis labels.'
          : 'Downloads include the column name and any category labels.'}{' '}
        Keep the original file to reproduce the summary.
      </small>
      <div className="analysis-actions">
        <button
          className="subtle"
          onClick={() =>
            download(
              paired
                ? 'solvio-correlation.json'
                : grouped
                  ? 'solvio-grouped-summary.json'
                  : 'solvio-analysis.json',
              analysisJson(analysis, figure),
              'application/json',
            )
          }
        >
          <Download aria-hidden="true" />
          Analysis JSON
        </button>
        <button
          className="primary"
          onClick={() =>
            'points' in analysis
              ? download('solvio-correlation.csv', correlationCsv(analysis.report), 'text/csv')
              : 'series' in analysis
                ? download('solvio-grouped-summary.csv', comparisonCsv(analysis.report), 'text/csv')
                : download('solvio-summary.csv', summaryCsv(analysis), 'text/csv')
          }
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
