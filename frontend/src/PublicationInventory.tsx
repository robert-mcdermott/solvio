import { InventoryCheck } from './ReferenceCheck'
import { useMemo, useState } from 'react'
import { linkedCores } from './projectLinks'
import { Download, ExternalLink } from 'lucide-react'
import { screenLabel, type Bibliography, type PublicationGroup, type Turn } from './api'
import { decisionLabelForPaper } from './reviewTable'
import { useEvidenceDownload } from './useEvidenceDownload'
import { alertLabels } from './publications'
import {
  filterPublications,
  groupLabels,
  auditCsv,
  reviewGroups,
  publicationUrl,
  pubmedQueryUrl,
  type PublicationSubset,
  type ReviewSelection,
  type Decisions,
  type DecisionFilter,
} from './publicationInventoryData'
import './timeline.css'
import './publicationInventory.css'

const pageSize = 15

export function PublicationInventory({
  turn,
  bibliography: data,
  inventoryTurns = [],
  review,
  decisions = {},
  jump,
  busy,
}: {
  review?: (request: ReviewSelection) => void
  decisions?: Decisions
  jump: (id: string) => void
  busy: boolean
  turn: Turn
  inventoryTurns?: Turn[]
  bibliography: Bibliography
}) {
  const [choosing, setChoosing] = useState(false)
  const [pmids, select] = useState<string[]>([])
  const [year, setYear] = useState('')
  const [subset, setSubset] = useState<PublicationSubset>('retained')
  const [query, setQuery] = useState('')
  const [decision, setDecision] = useState<DecisionFilter>('')
  const [limit, setLimit] = useState(pageSize)
  const { save, exporting, error } = useEvidenceDownload(turn)
  const search = turn.searches[0]
  const screen = turn.plan.bibliography?.screen
  const funding = turn.plan.fundingLinks
  const projects = useMemo(() => linkedCores(funding?.projects), [funding])
  const [core, setCore] = useState('')
  const rows = filterPublications(data, year, subset, query, decisions, decision).filter((r) => {
    const names = projects.get(r.pmid) ?? []
    return !core || (core === 'shared' ? names.length > 1 : names.includes(core))
  })
  const count = Object.keys(decisions).length
  const included = Object.values(decisions).filter((d) => d.decision === 'Include').length
  const deferred = Object.values(decisions).filter((d) => d.decision === 'Defer').length
  const years = Object.entries(data.years ?? {})
  const max = Math.max(1, ...years.map(([, n]) => n))
  const options: [PublicationSubset, string, number][] = [
    ['retained', 'Retained', search.kept],
    ['missing', 'No abstract', data.withoutAbstract ?? 0],
    ['flagged', 'Alerts', data.flagged ?? 0],
    ['excluded', 'Excluded', data.rows.length - search.kept],
  ]
  const source = funding ? (
    <button className="link" onClick={() => jump(funding.turn)}>
      Back to linked publications
    </button>
  ) : (
    <a href={pubmedQueryUrl(search.query)} className="link" target="_blank" rel="noreferrer">
      Open query in PubMed <ExternalLink aria-hidden="true" size={14} />
    </a>
  )
  const check = <InventoryCheck turn={turn} turns={inventoryTurns} />
  if (!data.rows.length)
    return (
      <>
        {source}
        {check}
      </>
    )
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
              auditCsv(data, search.query, search.time, screen, decisions, projects),
              'text/csv',
            )
          }
        >
          <Download aria-hidden="true" /> All {data.rows.length.toLocaleString()} records (CSV)
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      {funding && (
        <>
          <p>
            Filter titles below by project, year or keyword. The chart and CSV cover the full
            preview. Choose <strong>Review abstracts</strong> for optional AI screening.
          </p>
          <div
            className="publication-subsets"
            role="group"
            aria-label="Filter publications by core project"
          >
            {[
              '',
              ...(funding.projects.length > 1 ? ['shared'] : []),
              ...funding.projects.map((p) => p.coreProject),
            ].map((key) => (
              <button
                key={key}
                aria-pressed={key === core}
                onClick={() => {
                  setCore(key)
                  setLimit(pageSize)
                }}
              >
                {key === 'shared' ? 'Shared only' : key || 'All projects'}
              </button>
            ))}
          </div>
        </>
      )}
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
      {check}
      <div className="publication-subsets" role="group" aria-label="Filter by metadata screen">
        {options.map(([id, label, n]) => (
          <button
            key={id}
            disabled={!n}
            aria-pressed={subset === id}
            onClick={() => {
              setSubset(id)
              if (id !== 'retained') setDecision('')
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
        {(year || query || decision || core || subset !== 'retained') && (
          <button
            className="link"
            onClick={() => {
              setYear('')
              setQuery('')
              setCore('')
              setDecision('')
              setLimit(pageSize)
              setSubset('retained')
            }}
          >
            Clear filters
          </button>
        )}
        {source}
      </div>
      {(review || !!count) && (
        <div className="inventory-action">
          {review && (
            <button
              className="subtle"
              disabled={busy}
              aria-expanded={choosing}
              onClick={() => setChoosing(!choosing)}
            >
              {choosing ? 'Close selection' : 'Review abstracts'}
            </button>
          )}
          {!!count && (
            <>
              <select
                aria-label="Filter by latest screening decision"
                value={decision}
                onChange={(e) => {
                  setDecision(e.target.value as DecisionFilter)
                  if (e.target.value && ['excluded', 'flagged', 'missing'].includes(subset))
                    setSubset('retained')
                  setLimit(pageSize)
                }}
              >
                <option value="">All decisions</option>
                <option>Unreviewed</option>
                <option>Deferred</option>
                <option>Included</option>
                <option value="Excluded">Excluded by reviewer</option>
              </select>
              <small>
                Latest decisions · {included} included · {count - included - deferred} excluded
                {deferred ? ' · ' + deferred + ' deferred' : ''}
              </small>
            </>
          )}
        </div>
      )}
      {review && included > 0 && (
        <CombineReviews
          turn={turn.id}
          decisions={decisions}
          data={data}
          busy={busy}
          submit={review}
        />
      )}
      {review && (
        <ReviewPicker
          active={choosing}
          busy={busy}
          turn={turn}
          pmids={pmids}
          select={select}
          review={review}
        />
      )}
      {rows.length > 0 && (
        <ul>
          {rows.slice(0, limit).map((r) => (
            <li key={r.pmid}>
              {choosing && review && !r.excluded && r.abstract && !r.alerts.length && (
                <input
                  className="inventory-check"
                  type="checkbox"
                  aria-label={'Select PMID ' + r.pmid}
                  disabled={busy || (pmids.length >= 10 && !pmids.includes(r.pmid))}
                  checked={pmids.includes(r.pmid)}
                  onChange={(e) =>
                    select(
                      e.target.checked ? [...pmids, r.pmid] : pmids.filter((id) => id !== r.pmid),
                    )
                  }
                />
              )}
              <small>
                {[
                  r.year ?? 'Undated',
                  r.journal,
                  'PMID ' + r.pmid,
                  ...(projects.get(r.pmid) ?? []),
                  r.abstract ? '' : 'No abstract',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
              <a href={publicationUrl(r.pmid)} target="_blank" rel="noreferrer">
                {r.title || 'Untitled record'}
              </a>
              {decisions[r.pmid] && (
                <button
                  className="link"
                  title={decisions[r.pmid].question}
                  onClick={() => jump(decisions[r.pmid].review)}
                >
                  {decisionLabelForPaper(decisions[r.pmid].decision)} · Open review
                </button>
              )}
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

export function CombineReviews({
  turn,
  decisions,
  data,
  busy,
  submit,
}: {
  turn: string
  decisions: Decisions
  data: { rows: { pmid: string; title: string }[] }
  busy: boolean
  submit: (selection: ReviewSelection) => void
}) {
  const [question, setQuestion] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [template, setTemplate] = useState<ReviewSelection['template']>('general')
  const groups = reviewGroups(decisions, template)
  const papers = [...groups].flatMap(([review, group]) =>
    group.pmids
      .filter((uid) => picked.includes(review + '/' + uid))
      .map((pmid) => ({ review, pmid })),
  )
  const count = new Set(papers.map((p) => p.review)).size
  const titles = new Map(data.rows.map((row) => [row.pmid, row.title]))
  return (
    <details className="inventory-select combined-review">
      <summary>Combine completed reviews</summary>
      <p>
        Choose up to 15 included papers from at least two reviews using the same template. Only the
        latest decision for each PMID counts. Check that the review questions are compatible.
      </p>
      <div className="inventory-action">
        <select
          aria-label="Combine reviews by template"
          disabled={busy}
          value={template}
          onChange={(e) => {
            setTemplate(e.target.value === 'general' ? 'general' : 'outcomes')
            setPicked([])
          }}
        >
          <option value="general">General study review</option>
          <option value="outcomes">Outcomes &amp; follow-up</option>
        </select>
        <button className="link" disabled={busy || !picked.length} onClick={() => setPicked([])}>
          Clear selection
        </button>
      </div>
      {groups.size < 2 && (
        <p>
          Complete another review with this template and at least one included paper with selected
          passages.
        </p>
      )}
      {[...groups].map(([review, group], index) => (
        <fieldset key={review} disabled={busy}>
          <legend>
            Review {index + 1} · {group.question}
          </legend>
          {group.pmids.map((uid) => {
            const key = review + '/' + uid
            const selected = picked.includes(key)
            return (
              <label key={uid}>
                <input
                  type="checkbox"
                  disabled={!selected && papers.length >= 15}
                  checked={selected}
                  onChange={() =>
                    setPicked(selected ? picked.filter((k) => k !== key) : [...picked, key])
                  }
                />
                <span>
                  {titles.get(uid)} <small>PMID {uid}</small>
                </span>
              </label>
            )
          })}
        </fieldset>
      ))}
      <label>
        Comparison question
        <textarea
          rows={2}
          maxLength={1000}
          disabled={busy}
          placeholder="Which outcomes can be compared across these cohorts? Flag overlapping populations."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
      </label>
      <p>
        The answer model receives your question, saved excerpts, selected passages and any linked
        core project numbers. The citation reviewer can check up to eight claims. Two model calls
        may incur charges. No new PubMed lookup.
      </p>
      <div className="inventory-action">
        <strong role="status">
          {papers.length} of 15 papers · {count} reviews
        </strong>
        <button
          className="primary"
          disabled={busy || count < 2 || !question.trim()}
          onClick={() =>
            submit({
              turn,
              question: question.trim(),
              combined: papers,
              pmids: [],
              assist: false,
              template,
            })
          }
        >
          Synthesize selected papers
        </button>
      </div>
    </details>
  )
}

export function ReviewPicker({
  active,
  busy,
  turn,
  pmids,
  select,
  review,
}: {
  active: boolean
  busy: boolean
  turn: Turn
  pmids: string[]
  select: (ids: string[]) => void
  review: (request: ReviewSelection) => void
}) {
  const [question, setQuestion] = useState(
    turn.plan.topicScreen && turn.question.length <= 1000 ? turn.question : '',
  )
  const [assist, setAssist] = useState(false)
  const [template, setTemplate] = useState<ReviewSelection['template']>('general')
  if (!active) return null
  return (
    <div className="inventory-select">
      <label>
        Review question
        <textarea
          rows={2}
          maxLength={1000}
          disabled={busy}
          placeholder="Which studies report treatment outcomes in adults with melanoma?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
      </label>
      <div className="inventory-action">
        <label>
          <input
            type="checkbox"
            disabled={busy}
            checked={assist}
            onChange={(e) => setAssist(e.target.checked)}
          />{' '}
          Suggest decisions with AI
        </label>
        <select
          aria-label="Extraction template"
          disabled={busy}
          value={template}
          onChange={(e) => setTemplate(e.target.value === 'outcomes' ? 'outcomes' : 'general')}
        >
          <option value="general">General study review</option>
          <option value="outcomes">Outcomes &amp; follow-up</option>
        </select>
      </div>
      <small>
        Choose up to 10 abstracts without publication alerts across filters. You can include up to
        five in the synthesis and defer others for later review.
      </small>
      {!!pmids.length && (
        <div className="inventory-picked">
          {pmids.map((id) => (
            <button
              key={id}
              disabled={busy}
              aria-label={'Remove PMID ' + id}
              onClick={() => select(pmids.filter((p) => p !== id))}
            >
              {id} ×
            </button>
          ))}
        </div>
      )}
      <div className="inventory-action">
        <strong>{pmids.length} of 10 selected</strong>
        {!!pmids.length && (
          <button className="link" disabled={busy} onClick={() => select([])}>
            Clear selection
          </button>
        )}
        <button
          className="primary"
          disabled={busy || !pmids.length || !question.trim()}
          onClick={() =>
            review({ turn: turn.id, pmids, assist, template, question: question.trim() })
          }
        >
          Review selection in chat
        </button>
      </div>
    </div>
  )
}
