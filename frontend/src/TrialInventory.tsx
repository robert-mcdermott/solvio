import { useState } from 'react'
import { Download } from 'lucide-react'
import type { Registry, Turn } from './api'
import { useEvidenceDownload } from './useEvidenceDownload'
import { filterStudies, statusText, trialInventoryCsv, trialUrl } from './trialInventoryData'
import './trialInventory.css'

const pageSize = 20

export function TrialInventory({ turn, registry }: { turn: Turn; registry: Registry }) {
  const [status, setStatus] = useState('')
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(pageSize)
  const { save, error, exporting } = useEvidenceDownload(turn)
  const matches = filterStudies(registry, status, query)
  const { rows, statuses, role } = registry
  const search = turn.searches[0]
  return (
    <section className="trial-inventory" aria-label="ClinicalTrials.gov inventory">
      <header>
        <strong>Overall study status</strong>
        <button
          className="subtle"
          disabled={exporting}
          onClick={() =>
            save(
              'solvio-trial-registry.csv',
              trialInventoryCsv(registry, search.query, search.time),
              'text/csv',
            )
          }
        >
          <Download aria-hidden="true" /> All {rows.length.toLocaleString()} records (CSV)
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      <div role="group" aria-label="Filter by overall study status">
        {Object.entries(statuses).map(([key, n]) => (
          <button
            type="button"
            key={key}
            className="trial-bar"
            aria-pressed={key === status}
            onClick={() => {
              setStatus(key === status ? '' : key)
              setLimit(pageSize)
            }}
          >
            <span>{statusText(key)}</span>
            <span aria-hidden="true">
              <i style={{ width: (100 * n) / rows.length + '%' }} />
            </span>
            <b>{n.toLocaleString()}</b>
          </button>
        ))}
      </div>
      <input
        type="search"
        aria-label="Filter registry records"
        placeholder="Search by NCT ID, title, sponsor or site"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setLimit(pageSize)
        }}
      />
      <div className="trial-match">
        <small role="status">
          {matches.length.toLocaleString()} of {rows.length.toLocaleString()} studies
          {status ? ' · ' + statusText(status) : ''}
        </small>
        {(status || query) && (
          <button
            className="link"
            onClick={() => {
              setQuery('')
              setStatus('')
              setLimit(pageSize)
            }}
          >
            Clear filters
          </button>
        )}
      </div>
      <ul>
        {matches.slice(0, limit).map((r) => (
          <li key={r.id}>
            <small>
              {[
                r.id,
                statusText(r.status),
                r.phase.replaceAll('PHASE', 'Phase ').replaceAll('NA', 'N/A'),
                r.start && 'Start ' + r.start,
              ]
                .filter(Boolean)
                .join(' · ')}
            </small>
            <a href={trialUrl(r.id)} target="_blank" rel="noreferrer">
              {r.title}
            </a>
            <div>Lead sponsor · {r.lead}</div>
            {(role === 'site' || role === 'collaborator') && (
              <div>
                {role === 'site' ? 'Facility' : 'Collaborator'} · {r.match}
              </div>
            )}
          </li>
        ))}
      </ul>
      {matches.length > limit && (
        <button className="subtle" onClick={() => setLimit(limit + pageSize)}>
          Show {Math.min(pageSize, matches.length - limit)} more
        </button>
      )}
    </section>
  )
}
