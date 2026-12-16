import { useMemo, useState } from 'react'
import { Download, ExternalLink } from 'lucide-react'
import type { Turn } from './api'
import { chatMarkdown } from './api'
import {
  type PaperRequest,
  linkRows,
  linksCsv,
  initialPapers,
  abstractLimit,
  previewLimit,
  paperStatus,
} from './projectLinks'
import { useEvidenceDownload } from './useEvidenceDownload'
import './funding.css'

export function ProjectPublications({
  turn,
  report,
  busy,
  inspect,
}: {
  turn: Turn
  report?: (request: PaperRequest) => void
  busy: boolean
  inspect: (i: number) => void
}) {
  const link = turn.plan.projectLink!
  const projects = link.projects!
  const [selection, select] = useState(() => initialPapers(turn.searches))
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')
  const [limit, show] = useState(15)
  const [question, ask] = useState('')
  const { save, exporting, error } = useEvidenceDownload(turn)
  const rows = useMemo(() => linkRows(turn.searches), [turn.searches])
  const matches = rows.filter(
    (r) =>
      r.pmid.includes(query.trim()) &&
      (!filter ||
        (filter === 'shared'
          ? r.cores.length > 1
          : filter === 'selected'
            ? selection.includes(r.pmid)
            : r.cores.includes(filter))),
  )
  const selected = link.pmids
  const title = selected ? 'Evidence by project' : 'Linked publications'
  const count = selected
    ? turn.sources.length + ' of ' + selected.length + ' selected abstracts retained'
    : rows.length.toLocaleString() + ' distinct IDs'
  const shared = rows.filter((r) => r.cores.length > 1).length
  const eligible = !!report && !busy
  const outside = selection.length - matches.filter((r) => selection.includes(r.pmid)).length
  return (
    <section className="project-publications" aria-label={title}>
      <header>
        <div>
          <strong>{title}</strong>
          <small>{count}</small>
        </div>
        {selected ? (
          turn.sources.length > 0 && (
            <button
              className="subtle"
              disabled={exporting}
              onClick={() =>
                save(
                  'solvio-project-report.md',
                  chatMarkdown('Project publication report', [turn]),
                  'text/markdown',
                )
              }
            >
              <Download size={15} />
              Report
            </button>
          )
        ) : (
          <button
            className="subtle"
            disabled={exporting}
            onClick={() => save('solvio-project-links.csv', linksCsv(turn.searches), 'text/csv')}
          >
            <Download size={15} />
            All links (CSV)
          </button>
        )}
      </header>
      {error && <p role="alert">{error}</p>}
      {projects.map((p, i) => {
        const trace = selected ? undefined : turn.searches[i]
        const kept = p.linked ?? trace?.kept ?? 0
        const checked = p.checked ?? trace?.checked ?? 0
        const total = p.reported ?? trace?.count ?? 0
        return (
          <div key={p.coreProject} className="project-row">
            <strong>{p.coreProject}</strong>
            <small>
              {kept} distinct IDs · {checked} of {total} links checked
              {checked < total ? ' · Partial' : ''}
            </small>
            {p.pmids && (
              <div>
                {!p.pmids.length && 'No papers selected'}
                {p.pmids.map((id) => {
                  const n = turn.sources.findIndex((r) => r.key === 'PMID ' + id)
                  return n >= 0 ? (
                    <button key={id} className="link" onClick={() => inspect(n)}>
                      [{n + 1}] PMID {id}
                    </button>
                  ) : (
                    <span key={id}>
                      PMID {id} · {paperStatus(turn, id)}
                    </span>
                  )
                })}
              </div>
            )}
          </div>
        )
      })}
      {selected ? (
        <p>
          Shared papers keep the same citation number. A project link alone cannot establish which
          award funded a finding.
        </p>
      ) : (
        rows.length > 0 && (
          <>
            <p>
              The starting selection alternates between projects, highest PMID first. Shared IDs
              count once. Check relevance before approving the search.
            </p>
            <div className="link-filters">
              <select
                aria-label="Filter project links"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value)
                  show(15)
                }}
              >
                <option value="">All projects</option>
                {projects.length > 1 && <option value="shared">Shared ({shared})</option>}
                <option value="selected">Selected ({selection.length})</option>
                {projects.map((p) => (
                  <option key={p.coreProject}>{p.coreProject}</option>
                ))}
              </select>
              <input
                type="search"
                aria-label="Filter by PMID"
                placeholder="Filter by PMID"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  show(15)
                }}
              />
              <button className="link" disabled={!eligible} onClick={() => select([])}>
                Clear all
              </button>
              <button
                className="link"
                disabled={!eligible}
                onClick={() => select(initialPapers(turn.searches))}
              >
                Reset
              </button>
            </div>
            {report && matches.length > 0 && (
              <section className="title-preview">
                <div>
                  <strong>Screen linked papers</strong>
                  <small>
                    {matches.length > previewLimit
                      ? 'Narrow the filter to 2,000 IDs or fewer. Try a single project or shared papers.'
                      : 'Preview all ' +
                        matches.length.toLocaleString() +
                        ' matching IDs in PubMed without a model call. Checkboxes below apply only to the quick report.'}
                  </small>
                </div>
                <button
                  className="subtle"
                  disabled={!eligible || matches.length > previewLimit}
                  onClick={() =>
                    report({
                      preview: true,
                      pmids: matches.map((r) => r.pmid),
                      question:
                        'Preview titles and publication years for ' +
                        matches.length.toLocaleString() +
                        ' linked PubMed IDs.',
                    })
                  }
                >
                  Preview titles &amp; years
                </button>
              </section>
            )}
            {report && (filter || query.trim()) && (
              <div className="grant-picker">
                <span role="status">
                  {matches.length} matching · {outside} selected outside filter
                </span>
                {matches.length > 0 && filter !== 'selected' && (
                  <button
                    className="link"
                    disabled={!eligible}
                    onClick={() => select(matches.slice(0, abstractLimit).map((r) => r.pmid))}
                  >
                    Replace selection with{' '}
                    {matches.length > abstractLimit
                      ? 'first ' + abstractLimit + ' matches'
                      : 'all matches'}
                  </button>
                )}
              </div>
            )}
            <div className="publication-links">
              {matches.slice(0, limit).map((r) => {
                const checked = selection.includes(r.pmid)
                return (
                  <div key={r.pmid}>
                    <label className="grant-check">
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={!eligible || (!checked && selection.length >= abstractLimit)}
                        onChange={() =>
                          select(
                            checked
                              ? selection.filter((id) => id !== r.pmid)
                              : [...selection, r.pmid],
                          )
                        }
                      />
                      PMID {r.pmid}
                    </label>
                    <small>{r.cores.join(' · ')}</small>
                    <a
                      className="link"
                      href={'https://pubmed.ncbi.nlm.nih.gov/' + r.pmid + '/'}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={'Open PMID ' + r.pmid + ' in PubMed'}
                    >
                      PubMed <ExternalLink size={13} />
                    </a>
                  </div>
                )
              })}
              {!matches.length && <p>No matching IDs.</p>}
              {matches.length > limit && (
                <button className="link" onClick={() => show(limit + 30)}>
                  Show more of {matches.length}
                </button>
              )}
            </div>
            {report && (
              <>
                <input
                  className="project-focus"
                  type="text"
                  maxLength={500}
                  placeholder="Optional focus, e.g. compare primary outcomes and follow-up"
                  aria-label="Report focus"
                  value={question}
                  onChange={(e) => ask(e.target.value)}
                />
                <footer>
                  <span role="status">
                    {selection.length} of {abstractLimit} papers selected
                  </span>
                  <button
                    className="primary"
                    disabled={!eligible || !selection.length}
                    onClick={() =>
                      report({
                        pmids: selection,
                        question:
                          question.trim() ||
                          'Summarize the selected publications by core project. Compare outcomes, shared evidence and limitations with citations.',
                      })
                    }
                  >
                    Review abstract search
                  </button>
                </footer>
              </>
            )}
          </>
        )
      )}
    </section>
  )
}
