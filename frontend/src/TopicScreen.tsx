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

const signalLabels = {
  higher: 'Higher endpoint value',
  lower: 'Lower endpoint value',
  null: 'Null finding',
  mixed: 'Mixed findings',
  difference: 'Reported difference',
  unclear: 'Unclear result',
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
  const [scope, setScope] = useState('all')
  const screens = turn.searches.flatMap((s) => (s.abstractScreen ? [s.abstractScreen] : []))
  const repairs = screens.flatMap(s => s.recovery ? [s.recovery] : [])
  const unique = new Map<string, TopicCandidate & { broader: boolean; focus?: string }>()
  for (const search of turn.searches) {
    for (const row of search.topicScreen ?? []) {
      if (!unique.has(row.pmid) || (row.screen && !unique.get(row.pmid)?.screen))
        unique.set(row.pmid, { ...row, focus: search.focus, broader: !!search.expandedWithout })
    }
  }
  const rows = Array.from(unique.values())
  if (!rows.length) return null
  const labelled = rows.filter((r) => r.sectionResult && !r.screen).length
  const additional = rows.filter((r) => !r.flagged && !r.citation && r.screen?.fit === 'direct')
  const shown = rows.filter(
    (r) =>
      (scope === 'all' ||
        (scope === 'direct' && r.screen?.fit === 'direct') ||
        (scope === 'additional' && additional.includes(r)) ||
        (scope === 'mixed' && ['null', 'mixed'].includes(r.screen?.signal ?? '')) ||
        (scope === 'other' && !r.citation && r.screen) ||
        (scope === 'labelled' && r.sectionResult && !r.screen) ||
        (scope === 'higher' && r.screen?.signal === 'higher') ||
        (scope === 'lower' && r.screen?.signal === 'lower')) &&
      (!unreviewed || !decisions[r.pmid]) &&
      [
        r.pmid,
        r.title,
        r.year,
        r.type,
        r.screen?.result,
        r.screen?.method,
        r.screen?.limit,
        r.sectionResult,
      ]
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
        <small>
          {screens.length > 0 && rows.filter((r) => r.screen).length + ' screened · '}
          {retained} retained in chat
          {additional.length > 0 && ' · ' + additional.length + ' more possible matches'}
        </small>
        <ChevronDown size={16} />
      </summary>
      <div className="pubmed-inventory">
        <p>
          Solvio checked up to 48 records per query. Papers with the search words together appear
          first within each search. Some searches include alternate names or spellings.
          Word matches can miss synonyms or pick up unrelated findings.
          Only numbered papers were selected for the answer.
        </p>
        {screens.length > 0 && (
          <>
            <p>
              {screens.reduce((n, s) => n + s.batches, 0)} screening batches ·{' '}
              {rows.filter((r) => r.screen?.fit === 'direct').length} possible direct matches ·{' '}
              {screens.reduce((n, s) => n + s.promoted, 0)} selections from outside the initial
              shortlists. The model selected passages for review. A null finding does not establish
              equivalence. Check endpoints and reference groups before comparing directions.
            </p>
            {repairs.length > 0 && (
              <p>
                Solvio recovered {repairs.reduce((n, r) => n + r.recovered, 0)} of{' '}
                {repairs.reduce((n, r) => n + r.requested, 0)} missing assessments in a
                second pass. Each paper counts once per search.
              </p>
            )}
            {screens.some((s) => s.expansion) && (
              <p>
                Solvio screened beyond the first 24 papers because the initial results had few
                direct matches or showed little variation.
              </p>
            )}
            <select
              className="screen-filter"
              aria-label="Filter screening results"
              value={scope}
              onChange={(e) => setScope(e.target.value)}
            >
              <option value="all">All ranked papers</option>
              <option value="direct">Possible direct matches</option>
              {additional.length > 0 && (
                <option value="additional">Possible direct matches outside the answer ({additional.length})</option>
              )}
              <option value="mixed">Possible null or mixed findings</option>
              <option value="higher">Higher endpoint values</option>
              <option value="lower">Lower endpoint values</option>
              {labelled > 0 && (
                <option value="labelled">Labelled results without model review ({labelled})</option>
              )}
              <option value="other">Screened outside the answer</option>
            </select>
          </>
        )}
        <input
          type="search"
          aria-label="Filter ranked papers"
          placeholder={
            screens.length
              ? 'Find a title, PMID or passage'
              : 'Filter by title, PMID, year or publication type'
          }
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
                {!!r.matchedVariants?.length && ' · Matched via ' + r.matchedVariants.join(', ')}
                {r.repeat && ' · Previously retained'}
                {!!r.missing.length && ' · Incomplete terms — ' + r.missing.join(', ')}
              </small>
              {r.sectionResult && !r.screen && !r.flagged && (
                <details className="screen-notes">
                  <summary>Results section · No model assessment</summary>
                  <p>“{r.sectionResult}”</p>
                </details>
              )}
              {r.screen && !r.flagged && (
                <details className="screen-notes">
                  <summary>
                    Provisional · {r.screen.fit} · {signalLabels[r.screen.signal]}
                  </summary>
                  {r.screen.method && (
                    <p>
                      <strong>Methods or population</strong> “{r.screen.method}”
                    </p>
                  )}
                  {r.screen.result && (
                    <p>
                      <strong>Result</strong> “{r.screen.result}”
                    </p>
                  )}
                  {r.screen.limit && (
                    <p>
                      <strong>Limitation</strong> “{r.screen.limit}”
                    </p>
                  )}
                  {!r.screen.result && <p>No result passage selected.</p>}
                </details>
              )}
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
