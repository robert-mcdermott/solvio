import { ComparisonReport } from './ComparisonReport'
import { longitudinalReport } from './comparisonRecord'
import { useRef, useState } from 'react'
import { download } from './api'
import { fit } from './PlotTools'
import { comparisonNotes, type VisitCohort, plotTicks, rate } from './measurementComparison'
import {
  atVisit,
  coverageOf,
  difference,
  segments,
  value,
  visitComparisonSummary,
} from './visitComparison'
import './cohortComparison.css'

const blue = '#225c93',
  amber = '#a54912',
  ink = '#1c3847'
export function VisitComparisonPanel({
  rows,
  digest,
  draft,
}: {
  rows: VisitCohort[]
  digest: string
  draft?: (text: string) => void
}) {
  const { days, endpoint, target, tolerance } = coverageOf(rows[0]).schedule
  const unit = rows[0].spec.unit
  const [index, select] = useState(days.indexOf(target))
  const [ref, reference] = useState(0)
  const [retention, setRetention] = useState(false)
  const svg = useRef<SVGSVGElement>(null)
  const series = rows.map((row) => days.map((_, i) => atVisit(row, i)))
  const selected = series.map((s) => s[index])
  const base = selected[ref]
  const values = series
    .flatMap((s) => s.flatMap((v) => [v.available, v.complete]))
    .filter((n) => n !== null)
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values)
  const pad = (hi - lo) * 0.09 || 1
  const low = retention ? 0 : lo - pad,
    high = retention ? 100 : hi + pad
  const ticks = retention ? [0, 25, 50, 75, 100] : plotTicks(low, high)
  const columns = rows.length === 1 ? 1 : 2
  const width = 760 / columns
  const height = 121 + 200 * Math.ceil(rows.length / columns)
  const x = (k: number) => 65 + ((width - 93) * k) / (days.length - 1)
  const y = (n: number) => 152 - (112 * (n - low)) / (high - low)
  const summary = visitComparisonSummary(rows, ref, index, retention)
  const graphTitle =
    endpoint +
    ' · ' +
    (retention ? 'Baseline retention (%)' : 'Mean change from baseline (' + unit + ')')
  function saveSVG() {
    if (svg.current)
      download(
        'longitudinal-comparison.svg',
        new XMLSerializer().serializeToString(svg.current),
        'image/svg+xml',
      )
  }
  const detail = selected.map((v, i) => ({
    label: rows[i].label,
    ...v,
    retentionPercent: (100 * v.paired) / v.baseline,
    completePercent: (100 * v.completeCount) / v.baseline,
    retentionDifferencePoints: 100 * (v.paired / v.baseline - base.paired / base.baseline),
    completeDifferencePoints:
      100 * (v.completeCount / v.baseline - base.completeCount / base.baseline),
    availableMinusReference: difference(v.available, base.available),
    completeMinusReference: difference(v.complete, base.complete),
  }))
  return (
    <div className="visit-comparison">
      <h3>
        {endpoint} · {unit}
      </h3>
      <p>
        Available pairs include everyone with scores at baseline and the indicated visit. Complete
        cases have scores at all {days.length} visits. Windows extend ±{tolerance} days.
      </p>
      <div className="cohort-options">
        <div role="group" aria-label="Longitudinal measure">
          <button aria-pressed={!retention} onClick={() => setRetention(false)}>
            Mean change
          </button>
          <button aria-pressed={retention} onClick={() => setRetention(true)}>
            Retention
          </button>
        </div>
        <label>
          Follow-up
          <select value={index} onChange={(e) => select(Number(e.target.value))}>
            {days.map(
              (d, i) =>
                i > 0 && (
                  <option key={d} value={i}>
                    Day {d}
                  </option>
                ),
            )}
          </select>
        </label>
        {rows.length > 1 && (
          <label>
            Reference cohort
            <select value={ref} onChange={(e) => reference(Number(e.target.value))}>
              {rows.map((row, i) => (
                <option key={row.run} value={i}>
                  {row.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="cohort-figure">
        <svg
          ref={svg}
          width="780"
          height={height}
          viewBox={'0 0 780 ' + height}
          xmlns="http://www.w3.org/2000/svg"
          fontFamily="Arial, sans-serif"
          fontSize="12"
          fill={ink}
          role="img"
          aria-label={graphTitle}
        >
          <title>{graphTitle}</title>
          <desc>{summary}</desc>
          <rect width="780" height={height} fill="white" />
          <text x="20" y="28" fontWeight="bold" fontSize="17">
            {fit(graphTitle, 730, 17)}
          </text>
          <g fontSize="13" fontWeight="bold">
            <path d="M20 51h32" stroke={blue} strokeWidth="2.5" />
            <circle cx="36" cy="51" r="5" fill="white" stroke={blue} strokeWidth="2" />
            <text x="62" y="55" fill={blue}>
              {retention ? 'Scored at visit' : 'Available pairs'}
            </text>
            <path d="M218 51h32" stroke={amber} strokeWidth="2" strokeDasharray="5 3" />
            <path d="M234 46l5 5-5 5-5-5Z" fill={amber} />
            <text x="260" y="55" fill={amber}>
              Complete cases
            </text>
            <text x="756" y="55" textAnchor="end">
              Day {days[index]} selected · ±{tolerance} days
            </text>
          </g>
          {series.map((s, i) => {
            const row = rows[i],
              c = coverageOf(row)
            const a = s.map((v) => (retention ? (100 * v.paired) / v.baseline : v.available))
            const b = s.map((v) => (retention ? (100 * v.completeCount) / v.baseline : v.complete))
            return (
              <g
                key={row.run}
                transform={
                  'translate(' +
                  (10 + (i % columns) * width) +
                  ' ' +
                  (68 + 200 * Math.floor(i / columns)) +
                  ')'
                }
              >
                <rect
                  x="4"
                  width={width - 8}
                  height="191"
                  rx="10"
                  fill={i === ref ? '#f1f7fa' : '#f7f9fa'}
                />
                <text x="16" y="22" fontWeight="bold" fontSize="14">
                  {fit((i === ref && rows.length > 1 ? 'Ref · ' : '') + row.label, width - 182, 14)}
                </text>
                <text x={width - 16} y="22" textAnchor="end">
                  {c.complete}/{c.participants} complete
                </text>
                <rect x={x(index) - 12} y="32" width="24" height="128" rx="4" fill="#d9e8f3" />
                {ticks.map((t) => (
                  <g key={t}>
                    <line
                      x1="59"
                      x2={width - 22}
                      y1={y(t)}
                      y2={y(t)}
                      stroke={t === 0 ? '#849ba6' : '#dce5eb'}
                    />
                    <text textAnchor="end" x="54" y={y(t) + 4} fontSize="11">
                      {Number(t.toPrecision(3))}
                      {retention ? '%' : ''}
                    </text>
                  </g>
                ))}
                <path d={segments(a, x, y)} fill="none" stroke={blue} strokeWidth="2.4" />
                <path
                  d={segments(b, x, y)}
                  fill="none"
                  stroke={amber}
                  strokeWidth="2"
                  strokeDasharray="5 3"
                />
                {s.map((v, k) => {
                  const av = a[k],
                    cc = b[k]
                  return (
                    <g key={v.day}>
                      {av !== null && (
                        <circle
                          cx={x(k)}
                          cy={y(av)}
                          r="5.5"
                          stroke={blue}
                          strokeWidth="2"
                          fill="white"
                        />
                      )}
                      {cc !== null && (
                        <path
                          transform={'translate(' + x(k) + ' ' + y(cc) + ')'}
                          d="M0 -4.4L4.4 0 0 4.4 -4.4 0Z"
                          fill={amber}
                        />
                      )}
                      <text
                        x={x(k)}
                        y="177"
                        fontSize="11"
                        fontWeight={index === k ? 'bold' : 'normal'}
                        textAnchor="middle"
                      >
                        {v.day}
                      </text>
                      {k > 0 && (
                        <rect
                          x={x(k) - 14}
                          y="30"
                          width="28"
                          height="151"
                          fill="transparent"
                          cursor="pointer"
                          onClick={() => select(k)}
                        >
                          <title>
                            Day {v.day} · {v.paired} paired · {v.completeCount} complete
                          </title>
                        </rect>
                      )}
                    </g>
                  )
                })}
              </g>
            )
          })}
          <text x="20" y={height - 29}>
            Scheduled day · Visits are equally spaced.{' '}
            {retention
              ? 'Both rates use the number scored at baseline.'
              : 'Gaps indicate fewer than two participants.'}
          </text>
          <text x="20" y={height - 11}>
            Descriptive estimates · No imputation or between-group inference
          </text>
        </svg>
      </div>
      <small>
        Choose a day in the plot or use Follow-up to inspect counts and estimates.{' '}
        {retention &&
          'Rates use participants with a baseline score. Differences are in percentage points (pp).'}
      </small>
      <div className="cohort-table">
        <table>
          <caption aria-live="polite">
            Day {days[index]} ·{' '}
            {retention
              ? 'Retention among participants with baseline scores'
              : 'Mean change in ' + unit}
          </caption>
          <thead>
            <tr>
              <th>Cohort</th>
              <th>Pairs / baseline</th>
              <th>Available</th>
              <th>Complete n</th>
              <th>Complete</th>
              <th>Complete − available</th>
            </tr>
          </thead>
          <tbody>
            {selected.map((v, i) => (
              <tr key={rows[i].run}>
                <th scope="row">{rows[i].label}</th>
                <td>
                  {v.paired} / {v.baseline}
                </td>
                <td>{retention ? rate((100 * v.paired) / v.baseline) : value(v.available)}</td>
                <td>{v.completeCount}</td>
                <td>
                  {retention ? rate((100 * v.completeCount) / v.baseline) : value(v.complete)}
                </td>
                <td>
                  {retention
                    ? value((100 * (v.completeCount - v.paired)) / v.baseline) + ' pp'
                    : value(v.shift)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 1 && (
        <div className="cohort-table">
          <table>
            <caption>
              Day {days[index]} · Difference from {rows[ref].label} (
              {retention ? 'percentage points' : unit})
            </caption>
            <thead>
              <tr>
                <th>Cohort</th>
                <th>Available pairs</th>
                <th>Complete cases</th>
              </tr>
            </thead>
            <tbody>
              {detail.map(
                (v, i) =>
                  i !== ref && (
                    <tr key={rows[i].run}>
                      <th scope="row">{v.label}</th>
                      <td>
                        {retention
                          ? value(v.retentionDifferencePoints)
                          : value(v.availableMinusReference)}
                      </td>
                      <td>
                        {retention
                          ? value(v.completeDifferencePoints)
                          : value(v.completeMinusReference)}
                      </td>
                    </tr>
                  ),
              )}
            </tbody>
          </table>
        </div>
      )}
      {!retention &&
        detail
          .filter((v) => v.reversal)
          .map((v) => (
            <p key={v.label} className="notice">
              {v.label} changes direction when restricted to complete cases. Check who is missing
              before interpreting the difference.
            </p>
          ))}
      {!retention && selected.some((v) => v.complete === null) && (
        <p className="notice">
          A dash indicates fewer than two participants. The mean is unavailable.
        </p>
      )}
      {rows.every(r => r.verifiedVisits) && (
        <p>Visit counts and changes were independently checked against the paired and complete records when this comparison was saved.</p>
      )}
      <p>
        Complete cases can differ systematically from the wider cohort. This check cannot rule out
        bias from missing visits. Participant overlap is unknown.
      </p>
      <ComparisonReport
        report={longitudinalReport(rows, ref, index, digest)}
        chart={svg}
        notes={comparisonNotes(rows, true)}
      />
      <details>
        <summary>Source versions and checksums</summary>
        {rows.map((r) => (
          <p key={r.run}>
            {r.label} · {r.spec.title} v{r.spec.version} · input SHA-256{' '}
            <code>{r.spec.paired?.digest}</code>
          </p>
        ))}
        Snapshot SHA-256 <code>{digest}</code>
      </details>
      <footer>
        <div>
          {draft && (
            <button
              className="primary"
              onClick={() =>
                draft(summary + '\n\nHow might incomplete follow-up affect these estimates?')
              }
            >
              Draft sensitivity follow-up
            </button>
          )}
          <button className="subtle" onClick={saveSVG}>
            Save comparison SVG
          </button>
          <button
            className="subtle"
            onClick={() =>
              download(
                'visit-comparison.json',
                JSON.stringify(
                  {
                    digest,
                    rows,
                    reference: rows[ref].run,
                    day: days[index],
                    view: retention ? 'retention' : 'change',
                    detail,
                  },
                  null,
                  2,
                ),
                'application/json',
              )
            }
          >
            Visit comparison JSON
          </button>
        </div>
      </footer>
    </div>
  )
}
