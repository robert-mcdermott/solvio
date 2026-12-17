import { useState } from 'react'
import { BookOpen, ChevronDown } from 'lucide-react'
import type { Turn } from './api'

export function StudyMap({ turn, inspect }: { turn: Turn; inspect: (i: number) => void }) {
  const [filter, setFilter] = useState('all')
  const map = turn.plan.studyMap
  if (!map) return null
  const results = map.papers.filter((p) => p.sections.results)
  const matched = map.papers.filter((p) => !p.missing.length)
  const papers = filter === 'all' ? map.papers : filter === 'results' ? results : matched
  const citation = (n: number) => (
    <button
      key={n}
      className="cite"
      onClick={() => inspect(n - 1)}
      aria-label={'Inspect paper ' + n}
    >
      {n}
    </button>
  )
  return (
    <details className="timeline">
      <summary>
        <BookOpen size={17} />
        <span>Study comparison</span>
        <small>
          {map.papers.length} {map.papers.length === 1 ? 'paper' : 'papers'}
        </small>
        <ChevronDown size={16} />
      </summary>
      <div className="timeline-body">
        <strong>Initial search · {map.terms.join(' · ')}</strong>
        <p>
          Compare passages from labelled sections of the retained papers. Word matches can miss
          synonyms. Check the original for unlabelled results, study eligibility and uncertainty.
          Papers with publication alerts are omitted.
        </p>
        {!!map.missingAcronym?.length && (
          <p>
            Left out {map.missingAcronym.length} papers without the exact study label {map.acronym}.
          </p>
        )}
        {map.possibleOverlap.map((group) => (
          <p key={group.join('-')} className="notice">
            {group.map(citation)} Shared text or identifier. Check for overlapping participants
            before treating these papers as independent.
          </p>
        ))}
        <div className="inventory-action">
          <select
            aria-label="Filter study comparison"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="all">All papers ({map.papers.length})</option>
            <option value="matched">All topic words ({matched.length})</option>
            <option value="results">Labelled results ({results.length})</option>
          </select>
        </div>
        {!map.papers.length && (
          <p>
            No eligible excerpts for comparison. Check the search history and publication alerts.
          </p>
        )}
        {!!map.papers.length && papers.length === 0 && (
          <p>No excerpts match this filter. Choose All papers to inspect the sources.</p>
        )}
        {papers.map(({ number, missing, sections }) => {
          const source = turn.sources[number - 1]
          return (
            <article className="study-map-paper" key={number}>
              <strong>
                {citation(number)} {source.title}
              </strong>
              <small>
                {[
                  source.type,
                  missing.length
                    ? 'Incomplete terms · ' + missing.join(', ')
                    : 'All topic words present',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
              {Object.entries(sections).map(([name, text]) => (
                <p key={name}>
                  <b>{name[0].toUpperCase() + name.slice(1)}</b> · “{text}”
                </p>
              ))}
              {!sections.results && (
                <p>No labelled result selected. Open the citation to review the excerpt.</p>
              )}
            </article>
          )
        })}
      </div>
    </details>
  )
}
