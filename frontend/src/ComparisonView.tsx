import { useRef } from 'react'
import { PlotTools, fit, type FigureProps } from './PlotTools'
import { boxPlot, displayNumber } from './boxPlot'
import { followupStats, type BoxReport, type Comparison, type GroupReport } from './comparison'

export function BoxFigure({
  report,
  figure,
  onFigure,
}: { report: BoxReport; onFigure?: FigureProps['onFigure'] } & Pick<FigureProps, 'figure'>) {
  const mm = figure.width
  const mono = figure.palette === 'mono'
  const ref = useRef<SVGSVGElement>(null)
  const fig = boxPlot(report, mm)
  const ink = mono ? '#171717' : '#172e36'
  const stroke = mono ? '#363636' : '#08776f'
  const height = ((fig.height * 25.4) / 72).toFixed(2)
  const followup = report.version === 'solvio-followup-1'
  const compact = followup && mm === 85
  const heading = compact
    ? report.column.name + (report.column.unit ? ' (' + report.column.unit + ')' : '')
    : fig.title
  const subheading = compact
    ? 'By availability of ' + report.groupBy.name
    : followup
      ? 'Follow-up status · baseline n / group size'
      : 'Observed / total rows per group'
  const title = fit(heading, fig.width - 20, 11)
  const subtitle = fit(subheading, fig.width - 20, 8)
  const names = fig.rows.map((r, i) =>
    followup ? (i === 0 ? 'Recorded' : 'Missing') : fit(i + 1 + '  ' + r.name, fig.left - 15, 8),
  )
  return (
    <>
      <div className="box-proof" role="region" aria-label="Figure preview" tabIndex={0}>
        <svg
          ref={ref}
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          width={mm + 'mm'}
          height={height + 'mm'}
          viewBox={'0 0 ' + fig.width + ' ' + fig.height}
          fontFamily="Arial, Helvetica, sans-serif"
          fontSize="8"
          fill={ink}
        >
          <title>{fig.title}</title>
          <desc>{fig.description}</desc>
          <metadata>
            {JSON.stringify({
              version: report.version,
              sha256: report.input?.sha256,
              missingRule: report.missingRule,
              whiskers: 'min-max',
              quartiles: 'linear (n-1)p',
            })}
          </metadata>
          <rect width={fig.width} height={fig.height} fill="white" />
          <text x="10" y="16" fontWeight="bold" fontSize="11">
            {title}
          </text>
          <text x="10" y="29" fill={stroke}>
            {subtitle}
          </text>
          {fig.ticks.map((t) => (
            <g key={t.label}>
              <line
                x1={t.x}
                x2={t.x}
                y1="36"
                y2={fig.baseline}
                stroke={mono ? '#ddd' : '#d8e5e4'}
                strokeWidth="0.7"
              />
              <text x={t.x} y={fig.baseline + 12} textAnchor={t.anchor}>
                {t.label}
              </text>
            </g>
          ))}
          {fig.rows.map(({ y, marks: m, name, summary, observed, count }, i) => (
            <g key={i}>
              <title>{name + ' · ' + summary}</title>
              <text x="10" y={y - 2} fontWeight="bold">
                {names[i]}
              </text>
              <text x="10" y={y + 8}>
                {observed} / {count}
              </text>
              {m ? (
                <g stroke={stroke} strokeWidth="1">
                  <line x1={m.min} x2={m.max} y1={y} y2={y} />
                  <line x1={m.min} x2={m.min} y1={y - 4} y2={y + 4} />
                  <line x1={m.max} x2={m.max} y1={y - 4} y2={y + 4} />
                  <rect
                    x={m.q1}
                    y={y - 6}
                    width={Math.max(0, m.q3 - m.q1)}
                    height="12"
                    fill={mono ? '#ddd' : '#99ddd0'}
                  />
                  <line
                    x1={m.median}
                    x2={m.median}
                    y1={y - 7}
                    y2={y + 7}
                    stroke={ink}
                    strokeWidth="1.8"
                  />
                </g>
              ) : (
                <text x={fig.left + 5} y={y + 3} fontStyle="italic">
                  No observed values
                </text>
              )}
            </g>
          ))}
          <line
            x1={fig.left}
            x2={fig.right}
            y1={fig.baseline}
            y2={fig.baseline}
            stroke={ink}
            strokeWidth=".75"
          />
          <text x="10" y={fig.baseline + 28}>
            Box · Q1 to Q3 | Line · Median | Whiskers · Min to max
          </text>
        </svg>
      </div>
      {onFigure && (
        <PlotTools svgRef={ref} figure={figure} onFigure={onFigure} filename="solvio-box-plot" />
      )}
      {(title !== heading || subtitle !== subheading || names.some((n) => n.endsWith('…'))) && (
        <small>
          Some labels are shortened in the figure. Review the full labels below before sharing.
        </small>
      )}
    </>
  )
}

const metrics = [
  ['median', 'Median'],
  ['q1', 'Q1'],
  ['q3', 'Q3'],
  ['mean', 'Mean'],
  ['sampleSD', 'Sample SD'],
  ['min', 'Min'],
  ['max', 'Max'],
] as const

function FollowupCoverage({ report }: { report: GroupReport }) {
  const { withValue, withoutValue, difference, percent } = followupStats(report)
  return (
    <section className="followup-coverage" aria-label="Follow-up coverage">
      <div>
        <strong>
          {withoutValue.count} of {report.input.rows} missing follow-up ({displayNumber(percent)}%)
        </strong>
        <span>
          Mean baseline difference · {displayNumber(difference)} {report.column.unit} (missing minus
          recorded)
        </span>
      </div>
      <div className="followup-bar" aria-hidden="true">
        <i style={{ width: 100 - percent + '%' }} />
      </div>
      <div>
        <span>{withValue.count} recorded</span>
        <span>{withoutValue.count} missing</span>
      </div>
      <p>
        Each row counts once. The comparison uses available baseline measurements in each group.
        {difference === null &&
          ' A group has no baseline measurements, so the difference is unavailable.'}{' '}
        Missing scores alone cannot establish dropout or explain the reason for missingness.
      </p>
    </section>
  )
}

export function ComparisonView({
  comparison,
  figure,
  onFigure,
  active,
  inspect,
}: {
  comparison: Comparison
  active: number
  inspect: (group: Comparison['series'][number]) => void
} & FigureProps) {
  return (
    <>
      {comparison.report.version === 'solvio-followup-1' && (
        <FollowupCoverage report={comparison.report} />
      )}
      <BoxFigure report={comparison.report} figure={figure} onFigure={onFigure} />
      <h3>Group summaries</h3>
      <p className="chart-instructions">
        Select a group to inspect its rows. Counts include repeated visits.
      </p>
      <div className="comparison-table" tabIndex={0} role="region" aria-label="Group summaries">
        <table aria-label="Descriptive statistics by group">
          <thead>
            <tr>
              <th scope="col">Group</th>
              <th scope="col">Observed</th>
              <th scope="col">Missing</th>
              {metrics.map(([key, text]) => (
                <th key={key} scope="col">
                  {text}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {comparison.series.map((g, i) => (
              <tr key={i}>
                <th scope="row">
                  <button aria-pressed={active === i} onClick={() => inspect(g)}>
                    {i + 1} · {g.value === null ? <i>Missing label</i> : '“' + g.value + '”'}
                  </button>
                </th>
                <td>{g.observed}</td>
                <td>{g.missing}</td>
                {metrics.map(([key]) => {
                  const value = g.statistics?.[key] ?? null
                  return (
                    <td key={key} title={value === null ? undefined : String(value)}>
                      {displayNumber(value)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
