import { useState } from 'react'
import { Download, Landmark } from 'lucide-react'
import { validCore } from './evidenceLinks'
import type { Award, Portfolio, Turn } from './api'
import { portfolioCsv } from './funding'
import { useEvidenceDownload } from './useEvidenceDownload'
import './funding.css'

const usd = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})
const step = 25

export function RecipientFunding({
  turn,
  portfolio,
  findPapers,
  busy,
}: {
  turn: Turn
  portfolio: Portfolio
  findPapers?: (award: Pick<Award, 'applicationId' | 'coreProject'>) => void
  busy: boolean
}) {
  const { save, error, exporting } = useEvidenceDownload(turn)
  const { years, rows } = portfolio
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(step)
  const term = query.trim().toLowerCase()
  const matches = term
    ? rows.filter((r) =>
        [r.title, r.number, r.core, r.pi, r.year, r.id].join(' ').toLowerCase().includes(term),
      )
    : rows
  return (
    <section className="recipient-funding funding" aria-label="NIH RePORTER recipient awards">
      <header>
        <Landmark aria-hidden="true" size={18} />
        <strong>{years.length ? 'Awards by fiscal year' : 'Active awards'}</strong>
        <button
          className="subtle"
          disabled={exporting}
          onClick={() => save('solvio-recipient-awards.csv', portfolioCsv(portfolio), 'text/csv')}
        >
          <Download aria-hidden="true" /> All records (CSV)
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {years.length > 0 && (
        <div className="funding-charts">
          {(['projects', 'amount'] as const).map((key) => {
            const max = Math.max(1, ...years.map((y) => Math.abs(y[key] ?? 0)))
            return (
              <figure key={key}>
                <figcaption>
                  {key === 'projects' ? 'Distinct core projects' : 'Award funding (USD)'}
                </figcaption>
                {years.map((y) => {
                  const value = y[key]
                  const label = !y.applications
                    ? 'No records'
                    : value === null
                      ? y.missing + ' missing'
                      : key === 'projects'
                        ? String(value)
                        : usd.format(value)
                  return (
                    <div className="funding-year" key={y.year}>
                      <span>FY {y.year}</span>
                      <span aria-hidden="true">
                        <i style={{ width: ((value ?? 0) / max) * 100 + '%' }} />
                      </span>
                      <b>{label}</b>
                    </div>
                  )
                })}
              </figure>
            )
          })}
        </div>
      )}
      <details open={!years.length}>
        <summary>Inspect {rows.length.toLocaleString()} award records</summary>
        <input
          type="search"
          aria-label="Filter recipient awards"
          placeholder="Project, investigator, year or ID"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
            setLimit(step)
          }}
        />
        <small role="status">
          {matches.length.toLocaleString()} matching records · Filter applies to the table only
        </small>
        {matches.length > 0 && (
          <div
            className="award-scroll"
            tabIndex={0}
            role="region"
            aria-label="Recipient award details"
          >
            <table>
              <thead>
                <tr>
                  <th>Project and contact PI</th>
                  <th>Project end</th>
                  <th>FY</th>
                  <th>Amount (USD)</th>
                </tr>
              </thead>
              <tbody>
                {matches.slice(0, limit).map((r) => (
                  <tr key={r.id}>
                    <th scope="row">
                      <a
                        className="link"
                        href={'https://reporter.nih.gov/project-details/' + r.id}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {r.title || r.core}
                      </a>
                      <small>
                        {r.number} · {r.pi || 'PI unavailable'}
                      </small>
                      {findPapers && validCore(r.core) && (
                        <button
                          className="link find-papers"
                          disabled={busy}
                          aria-label={'Find papers for ' + r.core + ' · Application ' + r.id}
                          onClick={() => findPapers({ applicationId: r.id, coreProject: r.core })}
                        >
                          Find papers · {r.core}
                        </button>
                      )}
                    </th>
                    <td>{r.end || 'Unknown'}</td>
                    <td>{r.year}</td>
                    <td>{r.amount === null ? 'Unreported' : usd.format(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {matches.length > limit && (
          <button className="subtle" onClick={() => setLimit(limit + step)}>
            Show more records
          </button>
        )}
      </details>
    </section>
  )
}
