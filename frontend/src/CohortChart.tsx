import { useState } from 'react'
import { download } from './api'
import { cellText, cohortCsv, fmt, rowName, smd, visitCounts, type CohortFigure } from './cohort'
import './cohort.css'

export function CohortChart({
  data: f,
  index,
  select,
}: {
  data: CohortFigure
  index: number
  select: (index: number) => void
}) {
  const { groups: g, total } = f
  const { rows, complete, none, trailing, afterGap, measurements } = visitCounts(f)
  const [filter, setFilter] = useState<number>()
  const patterns = f.patterns.filter((p) => filter === undefined || p.mask[filter] === '0')
  const scale = Math.max(1, ...f.balance.map((r) => Math.abs(smd(r) ?? 0)))
  return (
    <div className="cohort-chart">
      <div className="cohort-meta">
        <strong>{total.toLocaleString()} participants</strong>
        <span>
          {f.missing === 'common' ? 'Blanks, NA, N/A and NULL' : 'Blanks only'} counted as missing
        </span>
      </div>
      {!!rows.length && (
        <section>
          <h4>Visit coverage</h4>
          <p>
            <strong>
              {measurements.recorded.toLocaleString()} of {measurements.total.toLocaleString()}
            </strong>{' '}
            measurements recorded across {rows.length} {rows.length === 1 ? 'visit' : 'visits'}.
            Each participant counts once below.
          </p>
          <div className="coverage-totals">
            {[
              [complete, 'All measurements recorded'],
              [trailing, 'Missing only at end'],
              [afterGap, 'Recorded after a gap'],
              [none, 'None recorded'],
            ].map(([n, label]) => (
              <div key={label}>
                <b>{n}</b>
                {label}
              </div>
            ))}
          </div>
          <div className="coverage-key">
            <span>Recorded</span>
            <span>Missing</span>
          </div>
          {rows.map((v, i) => (
            <button
              type="button"
              className="coverage-row"
              key={i}
              onClick={() => select(i)}
              aria-pressed={index === i}
            >
              <strong>{v.label}</strong>
              <span className="coverage-track">
                <span style={{ width: (100 * v.observed) / total + '%' }} />
              </span>
              <span>
                {v.missing}/{total} missing · {fmt((100 * v.missing) / total)}%
              </span>
            </button>
          ))}
          <details className="coverage-patterns">
            <summary>Measurement patterns · {f.patterns.length}</summary>
            <label>
              Filter by missing measurement at{' '}
              <select
                value={filter ?? ''}
                onChange={(e) =>
                  setFilter(e.target.value === '' ? undefined : Number(e.target.value))
                }
              >
                <option value="">All patterns</option>
                {f.visits.map((v, i) => (
                  <option key={i} value={i}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <div className="cohort-scroll">
              <table>
                <thead>
                  <tr>
                    {f.visits.map((v, i) => (
                      <th key={i}>{v}</th>
                    ))}
                    <th>Participants</th>
                  </tr>
                </thead>
                <tbody>
                  {patterns.map((p) => (
                    <tr key={p.mask}>
                      {[...p.mask].map((v, i) => (
                        <td key={i} data-present={v}>
                          {v === '1' ? 'Recorded' : 'Missing'}
                        </td>
                      ))}
                      <td>
                        {p.count} ({fmt((100 * p.count) / total)}%)
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <small>
              {patterns.reduce((n, p) => n + p.count, 0)} of {total} participants shown. Percentages
              use the full cohort. Visit order follows your selection.
            </small>
          </details>
          <small>
            A measurement after any missing visit counts as recorded after a gap. Missing
            measurements alone cannot establish dropout.
          </small>
        </section>
      )}
      {g && (
        <section>
          <h4>Table 1 · Baseline characteristics</h4>
          <p>
            Grouped by {g.by}
            {g.split === 'availability' ? ' availability' : ''}. Select a characteristic to inspect
            the comparison.
          </p>
          <div className="cohort-scroll">
            <table>
              <thead>
                <tr>
                  <th>Characteristic</th>
                  {g.names.map((label, i) => (
                    <th key={i}>
                      {label}
                      <small>n = {g.sizes[i]}</small>
                    </th>
                  ))}
                  <th>SMD</th>
                </tr>
              </thead>
              <tbody>
                {f.balance.map((r, i) => {
                  const value = smd(r),
                    position = f.visits.length + i
                  return (
                    <tr key={i} data-current={position === index}>
                      <th scope="row">
                        <button
                          type="button"
                          className="link"
                          aria-pressed={index === position}
                          onClick={() => select(position)}
                        >
                          {rowName(r)}
                        </button>
                      </th>
                      {[r.a, r.b].map((c, j) => (
                        <td key={j}>
                          {cellText(c, r.level === null)}
                          <small>{g.sizes[j] - c.n} missing</small>
                        </td>
                      ))}
                      <td>
                        {fmt(value)}
                        <div className="smd-scale" aria-hidden="true">
                          {value !== null && (
                            <i style={{ left: 50 + (45 * value) / scale + '%' }} />
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <small>
            Mean (sample SD) or count (% of available values). Standardized mean difference (SMD)
            uses {g.names[1]} minus {g.names[0]}. The center line marks zero. A dash means
            unavailable.
          </small>
          <details>
            <summary>Methods and interpretation</summary>
            <p>
              Each row is one participant. Each variable uses its own observed denominator. No
              imputation or adjustment. For continuous values, divide the mean difference by the
              square root of the average sample variance. For each category, use the difference in
              proportions and the average of the two p(1 − p) variances. A zero denominator or
              unavailable variance gives no SMD.
            </p>
            <p>
              Small groups can give unstable differences. Review the group sizes before interpreting
              them. These comparisons cannot determine why scores are missing.
            </p>
          </details>
        </section>
      )}
      <button
        className="subtle"
        type="button"
        onClick={() => download('solvio-cohort.csv', cohortCsv(f), 'text/csv')}
      >
        Download summary CSV
      </button>
    </div>
  )
}
