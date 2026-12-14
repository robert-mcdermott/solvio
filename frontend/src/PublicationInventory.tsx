import { useState } from 'react'
import { Download, ExternalLink } from 'lucide-react'
import { screenLabel, type Bibliography, type PublicationGroup, type Turn } from './api'
import { useEvidenceDownload } from './useEvidenceDownload'
import { alertLabels } from './publications'
import {
  filterPublications,
  groupLabels,
  auditCsv,
  publicationUrl,
  pubmedQueryUrl,
  type PublicationSubset,
} from './publicationInventoryData'
import './timeline.css'
import './publicationInventory.css'

const pageSize = 15

export function PublicationInventory({
  turn,
  bibliography: data,
}: {
  turn: Turn
  bibliography: Bibliography
}) {
  const [year, setYear] = useState('')
  const [subset, setSubset] = useState<PublicationSubset>('retained')
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(pageSize)
  const { save, exporting, error } = useEvidenceDownload(turn)
  const search = turn.searches[0]
  const screen = turn.plan.bibliography?.screen
  const rows = filterPublications(data, year, subset, query)
  const years = Object.entries(data.years ?? {})
  const max = Math.max(1, ...years.map(([, n]) => n))
  const options: [PublicationSubset, string, number][] = [
    ['retained', 'Retained', search.kept],
    ['missing', 'No abstract', data.withoutAbstract ?? 0],
    ['flagged', 'Alerts', data.flagged ?? 0],
    ['excluded', 'Excluded', data.rows.length - search.kept],
  ]
  const source = (
    <a href={pubmedQueryUrl(search.query)} className="link" target="_blank" rel="noreferrer">
      Open query in PubMed <ExternalLink aria-hidden="true" size={14} />
    </a>
  )
  if (!data.rows.length) return source
  return (
    <section className="timeline pubmed-inventory" aria-label="PubMed inventory">
      <header>
        <strong>Retained publications by year</strong>
        <button
          className="subtle"
          disabled={exporting}
          onClick={() =>
            save(
              'solvio-pubmed-audit.csv',
              auditCsv(data, search.query, search.time, screen),
              'text/csv',
            )
          }
        >
          <Download aria-hidden="true" /> All {data.rows.length.toLocaleString()} records (CSV)
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {years.length > 0 && (
        <div className="year-chart" role="group" aria-label="Filter retained publications by year">
          {years.map(([y, n]) => (
            <button
              key={y}
              aria-pressed={year === y}
              disabled={!n}
              onClick={() => {
                setYear(year === y ? '' : y)
                setSubset('retained')
                setLimit(pageSize)
              }}
            >
              {y}
              <span className="year-track" aria-hidden="true">
                <span style={{ width: (100 * n) / max + '%' }} />
              </span>
              <b>{n.toLocaleString()}</b>
            </button>
          ))}
        </div>
      )}
      <div className="publication-subsets" role="group" aria-label="Filter by metadata screen">
        {options.map(([id, label, n]) => (
          <button
            key={id}
            disabled={!n}
            aria-pressed={subset === id}
            onClick={() => {
              setSubset(id)
              setYear('')
              setLimit(pageSize)
            }}
          >
            {label} · {n.toLocaleString()}
          </button>
        ))}
      </div>
      {screen && data.groups && (
        <div className="publication-triage">
          <strong>Title and abstract screening</strong>
          <p>{screenLabel(screen)}</p>
          <small>
            Missing abstracts and conflicting matches need manual review. Phrase matches only guide
            reading order.
          </small>
          <div className="publication-subsets" role="group" aria-label="Filter by phrase screening">
            {(Object.keys(groupLabels) as PublicationGroup[]).map((group) => (
              <button
                key={group}
                disabled={!data.groups?.[group]}
                aria-pressed={subset === group}
                onClick={() => {
                  setSubset(subset === group ? 'retained' : group)
                  setYear('')
                  setLimit(pageSize)
                }}
              >
                {groupLabels[group]} · {data.groups?.[group] ?? 0}
              </button>
            ))}
          </div>
        </div>
      )}
      <input
        aria-label="Search publications"
        type="search"
        value={query}
        placeholder="Filter by title, journal, PMID or DOI"
        onChange={(e) => {
          setQuery(e.target.value)
          setLimit(pageSize)
        }}
      />
      <div className="publication-match">
        <small role="status">
          {rows.length.toLocaleString()} {rows.length === 1 ? 'record' : 'records'}
          {year ? ' · ' + year : ''}
        </small>
        {(year || query || subset !== 'retained') && (
          <button
            className="link"
            onClick={() => {
              setYear('')
              setQuery('')
              setLimit(pageSize)
              setSubset('retained')
            }}
          >
            Clear filters
          </button>
        )}
        {source}
      </div>
      {rows.length > 0 && (
        <ul>
          {rows.slice(0, limit).map((r) => (
            <li key={r.pmid}>
              <small>
                {[r.year ?? 'Undated', r.journal, 'PMID ' + r.pmid, r.abstract ? '' : 'No abstract']
                  .filter(Boolean)
                  .join(' · ')}
              </small>
              <a href={publicationUrl(r.pmid)} target="_blank" rel="noreferrer">
                {r.title || 'Untitled record'}
              </a>
              {r.triage && (
                <small className="publication-decision">
                  {groupLabels[r.triage.group]}
                  {!!r.triage.priority.length &&
                    (r.triage.group === 'review' ? ' · Prioritize “' : ' · “') +
                      r.triage.priority.join('”, “') +
                      '”'}
                  {!!r.triage.flag.length &&
                    (r.triage.group === 'review' ? ' · Flag “' : ' · “') +
                      r.triage.flag.join('”, “') +
                      '”'}
                </small>
              )}
              {r.excluded && <strong>{r.exclusion || 'Excluded by publication status'}</strong>}
              {r.alerts.map((a) => (
                <span key={a.kind + '-' + (a.pmid ?? '')} className="publication-flag">
                  {alertLabels[a.kind]}{' '}
                  {a.pmid && (
                    <a href={publicationUrl(a.pmid)} target="_blank" rel="noreferrer">
                      PMID {a.pmid}
                    </a>
                  )}
                </span>
              ))}
            </li>
          ))}
        </ul>
      )}
      {rows.length > limit && (
        <button className="subtle" onClick={() => setLimit(limit + pageSize)}>
          Show {Math.min(rows.length - limit, pageSize)} more
        </button>
      )}
    </section>
  )
}
