import { Check, CircleCheck, FileText } from 'lucide-react'
import type { Turn } from './api'
import {
  byline,
  citedNotes,
  counted,
  paperReason,
  progressLine,
  quotesLine,
  readingSummary,
  wasRead,
} from './wholePapers'

/** One line for each paper while the model reads. */
export function PaperProgress({ turn }: { turn: Turn }) {
  const papers = turn.plan.reading?.papers ?? []
  return (
    <ol className="paper-list" aria-label="Reading papers">
      {papers.map((paper) => {
        const busy = ['waiting', 'getting', 'reading'].includes(paper.state)
        return (
          <li key={paper.source}>
            {busy ? (
              <span className={paper.state === 'waiting' ? 'paper-wait' : 'paper-spin'} aria-hidden="true" />
            ) : wasRead(paper) ? (
              <CircleCheck size={17} aria-label="Read" />
            ) : (
              <FileText size={17} aria-label="Abstract" />
            )}
            <span>
              <b>{turn.sources[paper.source - 1]?.title ?? 'Paper ' + paper.source}</b>
              <small>{progressLine(paper)}</small>
            </span>
          </li>
        )
      })}
    </ol>
  )
}

/** Which papers an answer rests on, and how much of each was read. */
export function PapersBehind({ turn, model, inspect }: {
  turn: Turn
  model: string
  inspect: (index: number) => void
}) {
  const reading = turn.plan.reading
  if (!reading) return null
  if (reading.held)
    return (
      <p className="notice">
        This workspace reviews each use of PubMed Central first, so only abstracts were read. To read whole
        papers, turn on “Review searches” and ask again.
      </p>
    )
  if (!reading.papers.length) return null
  const read = reading.papers.some(wasRead)
  const quotes = quotesLine(turn)
  return (
    <>
      {quotes && (
        <p className="paper-quotes">
          <span className="paper-match" title="Solvio compared each quote with the paper, word for word. A match doesn’t show that the passage answers the question.">
            <Check size={15} aria-hidden="true" />
            {quotes}
          </span>
          <span>Read and written by {model}</span>
        </p>
      )}
      <details className="papers-behind" open={read}>
        <summary>
          Papers behind this answer <small>{readingSummary(reading)}</small>
        </summary>
        <ol className="paper-list">
          {reading.papers.map((paper) => {
            const source = turn.sources[paper.source - 1]
            if (!source) return null
            const cited = citedNotes(reading, paper.source).length
            const about = wasRead(paper)
              ? [
                  paper.manuscript ? 'Author manuscript' : paper.license,
                  counted(cited, 'passage') + ' cited',
                  paper.failed && counted(paper.failed, 'quote') + ' left out because the words didn’t match',
                ]
              : [paperReason(paper)]
            return (
              <li key={paper.source}>
                <span className="paper-number">{paper.source}</span>
                <span>
                  <button type="button" onClick={() => inspect(paper.source - 1)}>
                    {source.title}
                  </button>
                  <small>{[byline(source), ...about].filter(Boolean).join(' · ')}</small>
                  {paper.state === 'part' && (
                    <small>Too long for one reading. Read: {paper.parts?.join(', ')}.</small>
                  )}
                </span>
                <span className="paper-state" data-whole={wasRead(paper)}>
                  {paper.state === 'whole' ? 'Read whole' : paper.state === 'part' ? 'Read in part' : 'Only the abstract'}
                </span>
              </li>
            )
          })}
        </ol>
      </details>
    </>
  )
}
