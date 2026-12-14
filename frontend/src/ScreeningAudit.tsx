import { useState, type Ref } from 'react'
import { publicationUrl } from './publicationInventoryData'
import { resolutions, type Metric } from './screeningCounts'
import { projectRows, chatRows, type Trace } from './screeningTrace'
import type { ReviewTable } from './reviewTable'

export function ScreeningAudit({
  panelRef,
  metric,
  trace,
  table,
  close,
}: {
  panelRef: Ref<HTMLElement>
  metric: Metric
  trace: Trace
  table?: ReviewTable
  close: () => void
}) {
  const [category, filter] = useState('')
  const [query, search] = useState('')
  const needle = query.trim().toLowerCase()
  const matches = (pmid: string, title: string) =>
    ('pmid ' + pmid + ' ' + title).toLowerCase().includes(needle)
  const project = 'audit' in trace ? projectRows(trace, metric.id, category) : []
  const chat = 'pmids' in trace ? chatRows(trace, metric.id, table) : []
  const papers = project.filter((p) => p.entries.some((e) => matches(p.pmid, e.title)))
  const sources = chat.filter((p) => matches(p.pmid, p.title))
  const count = metric.details.find(([name]) => name === category)?.[1] ?? metric.count
  const shown = papers.length + sources.length
  return (
    <section
      ref={panelRef}
      tabIndex={-1}
      className="screen-audit"
      aria-label={metric.label + ' records'}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !query) {
          event.stopPropagation()
          close()
        }
      }}
    >
      <div className="sample-head">
        <strong>{metric.label}</strong>
        <span role="status">
          {shown} of {count}{' '}
          {count === 1 ? (metric.unit === 'entries' ? 'entry' : 'PMID') : metric.unit}
        </span>
        <button className="link" type="button" onClick={close}>
          Close records
        </button>
      </div>
      {metric.id === 'repeated' && (
        <p>
          Each row is an additional occurrence after the first screening of that PMID in this
          preview.
        </p>
      )}
      {project.length + chat.length !== count ? (
        <p role="alert">
          These records do not match the saved count. Reopen the screening to check the latest
          decisions.
        </p>
      ) : (
        <>
          <div className="audit-controls">
            {metric.details.length > 0 && (
              <select
                aria-label="Filter by category"
                value={category}
                onChange={(e) => filter(e.target.value)}
              >
                <option value="">All categories</option>
                {metric.details.map(([name, n]) => (
                  <option key={name} value={name}>
                    {name} · {n}
                  </option>
                ))}
              </select>
            )}
            <input
              type="search"
              aria-label="Find a PMID or title"
              placeholder="Find a PMID or title"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </div>
          {!shown && (
            <p>{query ? 'No records match this search.' : 'No records in this branch.'}</p>
          )}
          <div className="audit-list" key={category + ':' + query}>
            {'audit' in trace
              ? papers.map(({ pmid, entries, status, reason }) => (
                  <article key={pmid + '-' + entries[0].round}>
                    <div className="audit-title">
                      <a
                        className="link"
                        href={publicationUrl(pmid)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        PMID {pmid}
                      </a>
                      <strong>
                        {status}
                        {reason && ' · ' + reason}
                      </strong>
                    </div>
                    {entries.map((e, i) => {
                      const round = trace.audit.rounds[e.round - 1]
                      return (
                        <div key={e.round}>
                          {(!i || e.title !== entries[i - 1].title) && <div>{e.title}</div>}
                          <div className="audit-meta" title={round.id + ' · ' + round.finalized}>
                            Screening {e.round} · {round.id.slice(0, 8)} ·{' '}
                            {new Date(round.finalized).toLocaleDateString()}
                            {e.repeat ? ' · Repeat' : ''} ·{' '}
                            {e.choice === 'Include' ? 'Included' : 'Excluded · ' + e.choice}
                            {e.resolution
                              ? ' · Resolved · ' + resolutions[e.resolution]
                              : ' · Agreement'}
                          </div>
                        </div>
                      )
                    })}
                  </article>
                ))
              : sources.map(({ index, pmid, title, covered }) => (
                  <article key={pmid}>
                    <button type="button" className="link" onClick={() => trace.inspect(index)}>
                      [{index + 1}] PMID {pmid}
                    </button>
                    {covered !== undefined && (
                      <span className="audit-meta">
                        {covered ? ' · Passage selected' : ' · No passage selected'}
                      </span>
                    )}
                    <div>{title}</div>
                  </article>
                ))}
          </div>
        </>
      )}
    </section>
  )
}
