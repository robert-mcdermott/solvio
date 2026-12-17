import { useState } from 'react'
import { ChevronDown, ListFilter } from 'lucide-react'
import type { TopicCandidate, Turn } from './api'
import { CombineReviews, ReviewPicker } from './PublicationInventory'
import { publicationUrl, type Decisions, type ReviewSelection } from './publicationInventoryData'

const labels = {
  title: 'All topic words in title',
  sentence: 'All topic words in one sentence',
  distributed: 'Words spread across title and abstract',
  partial: 'Partial word match',
}

export function TopicScreen({
  turn,
  decisions = {},
  review,
  busy,
  jump,
}: {
  turn: Turn
  decisions?: Decisions
  review?: (request: ReviewSelection) => void
  busy: boolean
  jump: (id: string) => void
}) {
  const [query, filter] = useState('')
  const [picked, select] = useState<string[]>([])
  const [unreviewed, setUnreviewed] = useState(false)
  const unique = new Map<string, TopicCandidate & { broader: boolean; focus?: string }>()
  for (const search of turn.searches) {
    for (const row of search.topicScreen ?? []) {
      if (!unique.has(row.pmid))
        unique.set(row.pmid, { ...row, focus: search.focus, broader: !!search.expandedWithout })
    }
  }
  const rows = Array.from(unique.values())
  if (!rows.length) return null
  const shown = rows.filter(
    (r) =>
      (!unreviewed || !decisions[r.pmid]) &&
      [r.pmid, r.title, r.year, r.type]
        .join(' ')
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  )
  const next = shown.filter((r) => !r.flagged && !decisions[r.pmid]).slice(0, 10)
  const retained = rows.filter((r) => r.citation).length
  return (
    <details className="timeline">
      <summary>
        <ListFilter size={18} />
        <span>
          Explore {rows.length} ranked {rows.length === 1 ? 'abstract' : 'abstracts'}
        </span>
        <small>{retained} retained in chat</small>
        <ChevronDown size={16} />
      </summary>
      <div className="pubmed-inventory">
        <p>
          Solvio checked up to 48 records per query. Papers with the search words together appear
          first within each search. Word matching can miss synonyms or pick up unrelated findings.
          Only numbered papers were selected for the answer.
        </p>
        <input
          type="search"
          aria-label="Filter ranked papers"
          placeholder="Filter by title, PMID, year or publication type"
          value={query}
          onChange={(e) => filter(e.target.value)}
        />
        <div className="inventory-action">
          <span>
            {shown.length} of {rows.length} papers
          </span>
          {!!Object.keys(decisions).length && (
            <label>
              <input
                type="checkbox"
                checked={unreviewed}
                onChange={(e) => setUnreviewed(e.target.checked)}
              />{' '}
              Unreviewed only
            </label>
          )}
          {review && !!next.length && !picked.length && (
            <button
              className="link"
              disabled={busy}
              onClick={() => select(next.map((r) => r.pmid))}
            >
              Select top {next.length} unreviewed
            </button>
          )}
        </div>
        <ul aria-label="Ranked papers">
          {shown.map((r) => (
            <li key={r.pmid}>
              {review && !r.flagged && (
                <input
                  className="inventory-check"
                  aria-label={'Select PMID ' + r.pmid}
                  type="checkbox"
                  checked={picked.includes(r.pmid)}
                  disabled={busy || (picked.length >= 10 && !picked.includes(r.pmid))}
                  onChange={(e) =>
                    select(
                      e.target.checked ? [...picked, r.pmid] : picked.filter((id) => id !== r.pmid),
                    )
                  }
                />
              )}
              <a href={publicationUrl(r.pmid)} target="_blank" rel="noreferrer">
                {r.citation && '[' + r.citation + '] '}
                {r.title}
              </a>
              <small>
                {[r.year, r.type, 'PMID ' + r.pmid, r.broader && 'Broader query']
                  .filter(Boolean)
                  .join(' · ')}
                <br />
                {r.focus && r.focus + ' · '}
                {labels[r.match]}
                {r.repeat && ' · Previously retained'}
                {!!r.missing.length && ' · Incomplete terms — ' + r.missing.join(', ')}
              </small>
              {r.flagged && <strong>Publication alert · Check original record</strong>}
              {decisions[r.pmid] && (
                <button
                  className="link publication-decision"
                  onClick={() => jump(decisions[r.pmid].review)}
                >
                  Saved decision · {decisions[r.pmid].decision}
                </button>
              )}
            </li>
          ))}
        </ul>
        {review && (
          <ReviewPicker
            active={!!picked.length}
            busy={busy}
            turn={turn}
            pmids={picked}
            select={select}
            review={review}
          />
        )}
        {review && Object.values(decisions).some((d) => d.template) && (
          <CombineReviews
            turn={turn.id}
            decisions={decisions}
            data={{ rows }}
            busy={busy}
            submit={review}
          />
        )}
      </div>
    </details>
  )
}
