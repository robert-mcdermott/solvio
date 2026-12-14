import { ShareScreening } from './IndependentScreening'
import { useState } from 'react'
import { ClipboardCheck, Download } from 'lucide-react'
import { download, type Source } from './api'
import type { ReviewChoice } from './followup'
import {
  decisionLabelForPaper,
  screeningCsv,
  screeningProgress,
  suggestionLabel,
  type Suggestions,
  type Screening,
} from './reviewTable'

type Records = { screen: Screening; sources: Source[]; suggestions?: Suggestions }

function Suggestion({ value }: { value: Suggestions[string] }) {
  return (
    <div className="screen-suggestion">
      <strong>AI suggestion · {suggestionLabel(value.label)}</strong>
      {value.quote ? (
        <blockquote>{value.quote}</blockquote>
      ) : (
        <small>Check the abstract for missing context.</small>
      )}
    </div>
  )
}

export function StudyScreen({
  screen,
  sources,
  suggestions,
  expires,
  decide,
  deciding,
}: Records & {
  expires?: string
  decide: (action: ReviewChoice) => void
  deciding: boolean
}) {
  const [criteria, setCriteria] = useState('')
  const [choices, setChoices] = useState<Record<string, string>>({})
  const { included, remaining, ready } = screeningProgress(screen, choices)
  const canDefer = screen.exclusions.includes('Defer')
  const deferred = Object.values(choices).includes('Defer')
  return (
    <section className="search-review screening" aria-label="Screen studies">
      <div className="sample-head">
        <ClipboardCheck size={19} />
        <h3>Screen studies</h3>
        <span role="status">
          {included} included (max {screen.limit}) · {remaining} undecided
        </span>
      </div>
      <p>
        Check the abstracts and choose a reason for each exclusion. Only included abstracts advance
        to extraction. {canDefer && 'Defer a paper to revisit it later without excluding it. '}Your
        screening notes and decisions are saved when you submit.
      </p>
      {suggestions && (
        <p className="screen-disclosure">
          {Object.keys(suggestions).length
            ? 'AI suggestions use the review question and retrieved excerpts. Check each highlighted passage and decide independently.'
            : 'AI suggestions were unavailable or could not be verified. Review the abstracts manually.'}
        </p>
      )}
      <label>
        Screening criteria <small>(optional notes, kept out of model prompts)</small>
        <textarea
          maxLength={500}
          rows={2}
          disabled={deciding}
          value={criteria}
          onChange={(e) => setCriteria(e.target.value)}
          placeholder="Which population, outcome and follow-up period qualify?"
        />
      </label>
      {sources.map((s, i) => {
        const n = i + 1
        return (
          <div key={n} className="screen-row">
            <div>
              <details>
                <summary>
                  <b>[{n}]</b> {s.title}
                </summary>
                <small>{[s.authors, s.detail].filter(Boolean).join(' · ')}</small>
                <p>{s.excerpt || 'No abstract available.'}</p>
                {s.url && (
                  <a target="_blank" rel="noreferrer" href={s.url}>
                    Open publication
                  </a>
                )}
              </details>
              {suggestions?.[n] && <Suggestion value={suggestions[n]} />}
            </div>
            {screen.blocked[n] ? (
              <small>Ineligible · {screen.blocked[n]}</small>
            ) : (
              <select
                aria-label={'Decision for record ' + n}
                disabled={deciding}
                value={choices[n] || ''}
                onChange={(e) => setChoices({ ...choices, [n]: e.target.value })}
              >
                <option value="">Undecided</option>
                <option
                  disabled={included >= screen.limit && choices[n] !== 'Include'}
                  value="Include"
                >
                  Include
                </option>
                {canDefer && <option value="Defer">Defer for later</option>}
                <optgroup label="Exclude because of">
                  {screen.exclusions
                    .filter((reason) => reason !== 'Defer')
                    .map((reason) => (
                      <option key={reason} value={reason}>
                        Exclude · {reason}
                      </option>
                    ))}
                </optgroup>
              </select>
            )}
          </div>
        )
      })}
      <p>
        {ready && !included
          ? 'No studies will advance. Saving ends this review without a model call.'
          : 'Extraction, comparison and citation checks may use up to three additional model calls.'}{' '}
        Leaving the chat discards unsaved decisions.
      </p>
      <div className="decision-row">
        {expires && <small>Expires {new Date(expires).toLocaleString()}</small>}
        <button className="subtle" disabled={deciding} onClick={() => decide('cancel')}>
          Discard decisions and stop
        </button>
        <button
          className="primary"
          disabled={!ready || deciding}
          onClick={() => decide({ decision: 'select', choices, criteria })}
        >
          {ready && !included
            ? deferred
              ? 'Save decisions and stop'
              : 'Save exclusions and stop'
            : 'Save decisions and synthesize'}
        </button>
      </div>
    </section>
  )
}

export function ScreeningLog({
  screen,
  sources,
  suggestions,
  share,
}: Records & { share?: { project: string; run: string } }) {
  const { included } = screeningProgress(screen, screen.choices || {})
  const deferred = Object.values(screen.choices || {}).filter((c) => c === 'Defer').length
  return (
    <details className="review-sample">
      <summary>
        Study screening · {included} included · {screen.eligible.length - included - deferred}{' '}
        excluded · {deferred ? deferred + ' deferred · ' : ''}
        {Object.keys(screen.blocked).length} ineligible
      </summary>
      {suggestions && !Object.keys(suggestions).length && (
        <p>AI suggestions were unavailable. Decisions were recorded manually.</p>
      )}
      {screen.criteria && <p className="screen-criteria">{screen.criteria}</p>}
      {sources.map((s, i) => (
        <div className="sample-row" key={i}>
          <span>
            <b>[{i + 1}]</b> {s.title}
            {suggestions?.[i + 1] && (
              <small> · AI suggested {suggestionLabel(suggestions[i + 1].label)}</small>
            )}
          </span>
          <span>
            {screen.blocked[i + 1] || decisionLabelForPaper(screen.choices?.[i + 1] || '')}
          </span>
        </div>
      ))}
      <button
        className="subtle"
        onClick={() =>
          download('solvio-screening.csv', screeningCsv(screen, sources, suggestions), 'text/csv')
        }
      >
        <Download size={15} /> Screening log CSV
      </button>
      {share && <ShareScreening {...share} />}
    </details>
  )
}
