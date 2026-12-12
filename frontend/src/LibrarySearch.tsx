import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Check, Search, Sparkles, X } from 'lucide-react'
import { callLabel, type CallUsage } from './usage'
import { api } from './api'
import type { Paper, ResearchModel } from './api'
import { Modal } from './Dialogs'
import { indexPapers, rankPapers, searchTerms } from './search'
import { providerNames } from './ResearchOptions'

export type SearchRoute = { project: string; model: ResearchModel; reasoning: string }

function Suggestions({
  query,
  route,
  initial,
  apply,
  close,
}: {
  query: string
  route: SearchRoute
  initial: string[]
  apply: (terms: string[]) => void
  close: () => void
}) {
  const [result, setResult] = useState<string[]>()
  const [usage, setUsage] = useState<CallUsage>()
  const [selected, setSelected] = useState(initial)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const model = route.model
  async function submit() {
    setPending(true)
    setError('')
    try {
      const data = await api<{ terms: string[]; usage?: CallUsage[] }>(
        'projects/' + route.project + '/terms',
        'POST',
        {
          query,
          provider: model.provider,
          model: model.model,
          route: model.id,
          reasoning: route.reasoning,
        },
      )
      setUsage(data.usage?.[0])
      setResult(data.terms)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setPending(false)
    }
  }
  return (
    <Modal title="Related search terms" close={close}>
      {!result ? (
        <div className="term-dialog">
          <p>
            Send this search to{' '}
            <b>
              {providerNames[model.provider]} / {model.model}
            </b>{' '}
            for synonyms and spelling variants. Your library, notes and chat history stay out of
            this request.
          </p>
          <blockquote>{query}</blockquote>
          <p>
            {model.cloud ? 'Cloud inference. ' : ''}Use public information only. You can review each
            suggestion before adding it.
          </p>
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
          <button className="primary" disabled={pending} onClick={submit}>
            <Sparkles size={16} />
            {pending ? 'Finding terms…' : 'Send search to model'}
          </button>
        </div>
      ) : (
        <>
          <p>
            {result.length
              ? 'Choose terms to include in ranked search. Check for ambiguous abbreviations and differences in meaning.'
              : 'The model returned no additional terms.'}
          </p>
          {usage && <p className="fine">{callLabel(usage)}</p>}
          <div className="term-options">
            {Array.from(new Set([...initial, ...result])).map((term) => (
              <button
                key={term}
                aria-pressed={selected.includes(term)}
                onClick={() => {
                  setSelected(
                    selected.includes(term)
                      ? selected.filter((t) => t !== term)
                      : [...selected, term],
                  )
                }}
              >
                {selected.includes(term) && <Check size={15} />}
                {term}
              </button>
            ))}
          </div>
          <button
            className="primary"
            disabled={selected.length > 5}
            onClick={() => apply(selected)}
          >
            {selected.length > 5
              ? 'Select up to five terms'
              : selected.length
                ? 'Include selected terms'
                : 'Continue without suggestions'}
          </button>
        </>
      )}
    </Modal>
  )
}

export function LibrarySearch({
  papers,
  route,
  selected,
  choose,
  children,
}: {
  papers: Paper[]
  route?: SearchRoute
  selected: Paper[]
  choose: (items: Paper[]) => void
  children: (paper: Paper, tokens: Set<string>) => ReactNode
}) {
  const [query, setQuery] = useState('')
  const [strict, setStrict] = useState(false)
  const [filter, setFilter] = useState('')
  const [added, setAdded] = useState<string[]>([])
  const [suggest, setSuggest] = useState(false)
  const kinds = Array.from(new Set(papers.map((p) => p.source.kind))).sort()
  const activeFilter = kinds.includes(filter) ? filter : ''
  const search = useMemo(
    () => (strict ? indexPapers(papers) : rankPapers(papers)),
    [papers, strict],
  )
  const effective = [query, ...added].join(' ').trim()
  const words = useMemo(() => new Set(searchTerms(effective)), [effective])
  const matches = useMemo(
    () => search(effective).filter((p) => !activeFilter || p.source.kind === activeFilter),
    [effective, activeFilter, search],
  )
  return (
    <>
      <div className="paper-search">
        <div className="search">
          <Search size={17} />
          <input
            type="search"
            aria-label="Search project library"
            placeholder="Search by topic, author or DOI"
            maxLength={300}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setAdded([])
            }}
          />
        </div>
        {route && (
          <button
            className="subtle terms-button"
            title="Review your query before sending it for term suggestions"
            disabled={!query.trim()}
            onClick={() => setSuggest(true)}
          >
            <Sparkles size={15} />
            Related terms
          </button>
        )}
      </div>
      {suggest && route && (
        <Suggestions
          query={query.trim()}
          route={route}
          initial={added}
          close={() => setSuggest(false)}
          apply={(terms) => {
            setAdded(terms)
            setStrict(false)
            setSuggest(false)
          }}
        />
      )}
      {added.length > 0 && (
        <div className="term-options included">
          {added.map((t) => (
            <button
              key={t}
              title={'Remove ' + t}
              onClick={() => setAdded(added.filter((a) => a !== t))}
            >
              {t}
              <X size={14} />
            </button>
          ))}
        </div>
      )}
      <div className="rank-controls">
        <div className="rank-mode" role="group" aria-label="Match mode">
          <button
            aria-pressed={!strict}
            title="Rank records that share search terms"
            onClick={() => setStrict(false)}
          >
            Ranked
          </button>
          <button
            aria-pressed={strict}
            title="Require every term in each result"
            onClick={() => {
              setAdded([])
              setStrict(true)
            }}
          >
            All terms
          </button>
        </div>
        {kinds.length > 1 && (
          <select
            aria-label="Filter by source"
            value={activeFilter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="">All sources</option>
            {kinds.map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
        )}
        <small role="status">
          {matches.length} {matches.length === 1 ? 'record' : 'records'}
        </small>
      </div>
      {selected.length > 0 && (
        <div className="chosen-records" aria-label="Selected records">
          <div className="row">
            <b>Selected · {selected.length} of 5</b>
            <button onClick={() => choose([])}>Clear all</button>
          </div>
          {selected.map((item, i) => (
            <div className="row" key={item.id}>
              <span title={item.source.title}>
                {i + 1}. {item.source.title}
              </span>
              <button
                title={'Deselect ' + item.source.title}
                onClick={() => choose(selected.filter((p) => p !== item))}
              >
                <X size={14} />
              </button>
            </div>
          ))}
        </div>
      )}
      {!matches.length && (
        <p className="project-hint">
          {activeFilter
            ? 'No matches in this source. Try all sources.'
            : strict
              ? 'No records match all terms. Try ranked search.'
              : 'No matching records. Try a different term.'}
        </p>
      )}
      {matches.map((p) => children(p, words))}
    </>
  )
}

// Limit previews even when an excerpt contains a very long unbroken token.
export function Passage({
  text,
  tokens,
  full = false,
}: {
  text: string
  tokens: Set<string>
  full?: boolean
}) {
  if (!tokens.size || !text) return full ? text : null
  let position = 0
  let limit = text.length
  const parts: ReactNode[] = []
  for (const word of text.matchAll(/[\p{L}\p{M}\p{N}]+(?:[-‐‑–][\p{L}\p{M}\p{N}]+)*/gu)) {
    if (word.index >= limit) break
    if (!searchTerms(word[0]).some((t) => tokens.has(t))) continue
    if (!parts.length && !full) {
      position = Math.max(0, word.index - 64)
      if (position > 0) {
        const gap = text.indexOf(' ', position)
        if (gap >= 0 && gap < word.index) position = gap + 1
        parts.push('… ')
      }
      limit = Math.min(text.length, word.index + 135)
    }
    parts.push(
      text.slice(position, word.index),
      <mark key={word.index}>{word[0].slice(0, limit - word.index)}</mark>,
    )
    position = word.index + word[0].length
  }
  if (!parts.length) return full ? text : null
  parts.push(text.slice(position, limit))
  return full ? (
    <>{parts}</>
  ) : (
    <p className="match-text">
      {parts}
      {limit < text.length ? '…' : ''}
    </p>
  )
}
