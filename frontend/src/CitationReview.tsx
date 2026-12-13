import { Download } from 'lucide-react'
import { useState } from 'react'
import { ReviewerPicker } from './ResearchOptions'
import type { Turn, ResearchModel, Reviewer } from './api'
import { citationCsv, previousVerdict, reviewQuestions, verdictLabels } from './citations'
import { sourceLabel } from './publications'
import { useEvidenceDownload } from './useEvidenceDownload'

export type RecheckOptions = {
  models: ResearchModel[]
  submit: (reviewer: Reviewer) => void
}

function Recheck({ initial, models, submit }: RecheckOptions & { initial: Reviewer }) {
  const [choice, choose] = useState(initial)
  const valid = models.some(
    (m) =>
      m.id === choice.route &&
      m.version === choice.version &&
      (choice.reasoning === 'default' || m.levels.includes(choice.reasoning)),
  )
  return (
    <details className="recheck">
      <summary>Recheck citations</summary>
      <p>
        Keep this answer and its first review. Run one new check against the same saved excerpts.
        This counts as a new request and may incur a charge.
      </p>
      <ReviewerPicker
        models={models}
        choice={choice}
        change={(value) => choose(value ?? initial)}
      />
      <button className="subtle" disabled={!valid} onClick={() => submit(choice)}>
        Run citation check
      </button>
    </details>
  )
}

export function CitationReview({
  turn,
  inspect,
  recheck,
  original,
}: {
  turn: Turn
  recheck?: RecheckOptions
  original?: Turn
  inspect: (index: number) => void
}) {
  const { save, error, exporting } = useEvidenceDownload(turn, true)
  const conflicts = turn.review.filter((c) => c.verdict === 'conflict').length
  const flagged = turn.review.filter((c) => reviewQuestions(c).length > 0).length
  return (
    <details className="claim-review" open={original ? true : undefined}>
      <summary>
        Citation review · {turn.review.length} {turn.review.length === 1 ? 'citation' : 'citations'}
        {conflicts > 0 &&
          ' · ' + conflicts + ' potential ' + (conflicts === 1 ? 'conflict' : 'conflicts')}
        {flagged > 0 && <span> · {flagged} flagged for review</span>}
      </summary>
      <div className="claim-intro">
        <p className="fine">
          Check the model’s assessment against the original context. Web snippets and publication
          alerts require manual review.
        </p>
        {turn.searches.length > 0 && (
          <button
            className="subtle"
            disabled={exporting}
            onClick={() => save('solvio-citations.csv', citationCsv(turn), 'text/csv')}
          >
            <Download size={15} />
            Citation CSV
          </button>
        )}
      </div>
      {recheck && turn.reviewer && <Recheck initial={turn.reviewer} {...recheck} />}
      {error && <p role="alert">{error}</p>}
      {turn.review.map((row, i) => {
        const prior = previousVerdict(row, original?.review[i])
        const record = turn.sources[row.source - 1]
        return (
          <section key={i}>
            <div className="claim-label">
              <b className={row.verdict}>{verdictLabels[row.verdict]}</b>
              {prior && <span>First review · {prior}</span>}
              {record && (
                <button className="link" onClick={() => inspect(row.source - 1)}>
                  Inspect {sourceLabel(record)} source {row.source}
                </button>
              )}
            </div>
            {row.candidateQuote ? (
              <>
                <div className="claim-comparison">
                  <div>
                    <strong>Answer</strong>
                    <p>{row.claim}</p>
                  </div>
                  <div>
                    <strong>Passage to check</strong>
                    <p>{row.candidateQuote}</p>
                    {row.siteContext && (
                      <>
                        <strong>Adjacent site context</strong>
                        <p>{row.siteContext}</p>
                      </>
                    )}
                  </div>
                </div>
                <ul className="citation-checks">
                  {reviewQuestions(row).map((q, n) => (
                    <li key={n}>{q}</li>
                  ))}
                </ul>
              </>
            ) : (
              <>
                <p>{row.claim}</p>
                {row.quote && <blockquote>{row.quote}</blockquote>}
              </>
            )}
          </section>
        )
      })}
    </details>
  )
}
