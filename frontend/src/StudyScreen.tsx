import { useState } from 'react'
import { ClipboardCheck, Download } from 'lucide-react'
import { download, type Source } from './api'
import type { ReviewChoice } from './followup'
import { screeningCsv, screeningProgress, type Screening } from './reviewTable'

type Records = { screen: Screening; sources: Source[] }

export function StudyScreen({
  screen,
  sources,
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
        to extraction. Criteria and decisions stay in this chat.
      </p>
      <label>
        Screening criteria <small>(optional)</small>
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
                <optgroup label="Exclude because of">
                  {screen.exclusions.map((reason) => (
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
          {ready && !included ? 'Save exclusions and stop' : 'Extract selected studies'}
        </button>
      </div>
    </section>
  )
}

export function ScreeningLog({ screen, sources }: Records) {
  const { included } = screeningProgress(screen, screen.choices || {})
  return (
    <details className="review-sample">
      <summary>
        Study screening · {included} included · {screen.eligible.length - included} excluded ·{' '}
        {Object.keys(screen.blocked).length} ineligible
      </summary>
      {screen.criteria && <p className="screen-criteria">{screen.criteria}</p>}
      {sources.map((s, i) => (
        <div className="sample-row" key={i}>
          <span>
            <b>[{i + 1}]</b> {s.title}
          </span>
          <span>
            {screen.blocked[i + 1] ||
              (screen.choices?.[i + 1] === 'Include'
                ? 'Included'
                : 'Excluded · ' + screen.choices?.[i + 1])}
          </span>
        </div>
      ))}
      <button
        className="subtle"
        onClick={() => download('solvio-screening.csv', screeningCsv(screen, sources), 'text/csv')}
      >
        <Download size={15} /> Screening log CSV
      </button>
    </details>
  )
}
