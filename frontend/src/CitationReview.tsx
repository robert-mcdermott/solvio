import { Download } from 'lucide-react'
import type { Turn } from './api'
import { citationCsv, reviewQuestions, verdictLabels } from './citations'
import { sourceLabel } from './publications'
import { useEvidenceDownload } from './useEvidenceDownload'

export function CitationReview({
  turn,
  inspect,
}: {
  turn: Turn
  inspect: (index: number) => void
}) {
  const { save, error, exporting } = useEvidenceDownload(turn, true)
  const conflicts = turn.review.filter((c) => c.verdict === 'conflict').length
  const flagged = turn.review.filter((c) => reviewQuestions(c).length > 0).length
  return (
    <details className="claim-review">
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
      {error && <p role="alert">{error}</p>}
      {turn.review.map((row, i) => {
        const record = turn.sources[row.source - 1]
        return (
          <section key={i}>
            <div className="claim-label">
              <b className={row.verdict}>{verdictLabels[row.verdict]}</b>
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
