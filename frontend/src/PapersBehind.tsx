import { useContext, useState } from 'react'
import { Check, CircleCheck, FilePlus, FileText, FileX, Plus, Table2 } from 'lucide-react'
import type { Turn } from './api'
import { AddDialog, CopyState, UpdateCard, useCopies, type AddPapers } from './AddPaper'
import { numbered } from './paperFiles'
import { isPaper, morePapers, paperKey } from './comparePapers'
import { KeepFiles } from './SaveToFiles'
import {
  blankPages,
  byline,
  citedNotes,
  counted,
  paperReason,
  progressLine,
  quotesLine,
  readingSummary,
  stateLabel,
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
            ) : paper.state === 'out' ? (
              <FileX size={17} aria-label="Left out" />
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
export function PapersBehind({ turn, model, inspect, add }: {
  turn: Turn
  model: string
  inspect: (index: number) => void
  // Where a PDF can be added to this answer.
  add?: AddPapers
}) {
  const reading = turn.plan.reading
  const keep = useContext(KeepFiles)
  const own = useCopies(turn, keep ? add : undefined)
  const [asking, ask] = useState<number>()
  if (!reading) return null
  if (reading.held)
    return (
      <p className="notice">
        This workspace reviews each use of PubMed Central first, so only abstracts were read. To read whole
        papers, turn on “Review searches” and ask again.
      </p>
    )
  if (!reading.papers.length) return null
  const read = reading.papers.some(wasRead) || own.copies.length > 0
  const quotes = quotesLine(turn)
  const added = turn.plan.more && turn.plan.readSaved
  const updated = turn.plan.updateOf
    ? turn.plan.pdfs?.map((p) => p.source).filter((n) => reading.papers.some((p) => p.source === n && wasRead(p)))
    : undefined
  return (
    <>
      {!!added?.length && (
        <p className="fine">
          Written again with {numbered(added)}. The first version stays above.
        </p>
      )}
      {!!updated?.length && (
        <p className="fine">
          Updated with your {updated.length === 1 ? 'PDF' : 'PDFs'} of {numbered(updated)}. The first version stays
          above.
        </p>
      )}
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
                  paper.file ?? (paper.manuscript ? 'Author manuscript' : paper.license),
                  counted(cited, 'passage') + ' cited',
                  paper.failed && counted(paper.failed, 'quote') + ' left out because the words didn’t match',
                ]
              : [paperReason(paper)]
            const copy = own.copies.find((c) => c.source === paper.source)
            const offer = own.supported && paper.state === 'abstract' && (!copy || copy.state === 'failed')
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
                  {blankPages(paper) && <small>{blankPages(paper)}</small>}
                  {copy && <CopyState copy={copy} change={own.change} />}
                </span>
                <span className="paper-side">
                  <span className="paper-state" data-whole={wasRead(paper)}>
                    {stateLabel(paper)}
                  </span>
                  {offer && (
                    <button
                      type="button"
                      className="link"
                      aria-label={'Add PDF of paper ' + paper.source}
                      onClick={() => ask(paper.source)}
                    >
                      <FilePlus size={15} aria-hidden="true" />
                      Add PDF
                    </button>
                  )}
                </span>
              </li>
            )
          })}
        </ol>
        {add && own.supported && <UpdateCard turn={turn} copies={own.copies} add={add} />}
      </details>
      {keep && add && asking && (
        <AddDialog
          source={turn.sources[asking - 1]}
          number={asking}
          ws={keep.ws}
          project={keep.project}
          model={add.model}
          close={() => ask(undefined)}
          add={(file, project) => void own.put(asking, file, project, !!keep.ws.lab)}
        />
      )}
    </>
  )
}

/** What can be done next with the papers of an answer. */
export function NextPapers({ turn, limit, more, compare }: {
  turn: Turn
  // How many papers one question reads.
  limit: number
  // Reads the next papers and writes the answer again.
  more?: () => Promise<void>
  compare?: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const papers = new Set(turn.sources.filter(isPaper).map(paperKey)).size
  const next = more ? morePapers(turn, limit) : 0
  if (!next && !(compare && papers > 1)) return null
  async function read() {
    setBusy(true)
    setError('')
    try {
      await more!()
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <>
      <div className="papers-next">
        {compare && papers > 1 && (
          <button type="button" className="subtle" onClick={compare}>
            <Table2 aria-hidden="true" /> Compare these papers
          </button>
        )}
        {next > 0 && (
          <button
            type="button"
            className="subtle"
            disabled={busy}
            title="Reads the next papers of this search and writes the answer again. This answer stays."
            onClick={() => void read()}
          >
            <Plus aria-hidden="true" /> {busy ? 'Starting…' : 'Read ' + next + ' more ' + (next === 1 ? 'paper' : 'papers')}
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </>
  )
}
