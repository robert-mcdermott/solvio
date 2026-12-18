import { Download, Search } from 'lucide-react'
import { useId, useState } from 'react'
import { ReviewerPicker } from './ResearchOptions'
import type { Claim, Turn, ResearchModel, Reviewer } from './api'
import {
  claimFocus,
  type Statement,
  checkLabels,
  statementLabels,
  type ClaimAudit,
  citationCsv,
  previousVerdict,
  reviewQuestions,
  verdictLabels,
} from './citations'
import { sourceLabel } from './publications'
import { useEvidenceDownload } from './useEvidenceDownload'

function ManualMatches({ row }: { row: Claim }) {
  if (!row.relatedPassages?.length) return null
  return (
    <div>
      <small>Text matches for manual review · Support unverified</small>
      {row.relatedPassages.map((text, i) => (
        <blockquote key={i}>{text}</blockquote>
      ))}
    </div>
  )
}

function Passages({ row }: { row: Claim }) {
  if (!row.passages?.length) return <blockquote>{row.quote || row.candidateQuote}</blockquote>
  return (
    <div>
      <small>{row.passages.length} passages from the same record · In source order</small>
      {row.passages.map((text, i) => (
        <blockquote key={i}>{text}</blockquote>
      ))}
    </div>
  )
}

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

export type InvestigateOptions = {
  disabled: boolean
  destination: string
  reviewer?: string
  submit: (statement: number, selection: string, question: string) => Promise<boolean>
}

function Investigate({
  row,
  number,
  options,
}: {
  row: Statement
  number: number
  options: InvestigateOptions
}) {
  const input = useId()
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState(() => claimFocus(row))
  if (!row.selection) return null
  if (!open)
    return (
      <button
        className="link investigate-claim"
        disabled={options.disabled}
        onClick={() => setOpen(true)}
      >
        <Search size={14} /> Investigate claim
      </button>
    )
  return (
    <form
      className="claim-focus"
      onSubmit={async (event) => {
        event.preventDefault()
        if (
          row.selection &&
          question.trim() &&
          !options.disabled &&
          (await options.submit(number, row.selection, question.trim()))
        )
          setOpen(false)
      }}
    >
      <label htmlFor={input}>Research question</label>
      <textarea
        id={input}
        rows={3}
        value={question}
        maxLength={1200}
        onChange={(event) => setQuestion(event.target.value)}
        required
      />
      <p className="fine">
        Add a study name or population if needed. Keep identifying details out of the question.
      </p>
      <p className="fine">
        Solvio sends the statement and your question to <strong>{options.destination}</strong>.{' '}
        Earlier messages stay out of this request. You approve each public search.
        {options.reviewer && <> Citation reviewer · {options.reviewer}.</>} Model charges may apply.
      </p>
      <div className="row">
        <button type="submit" className="primary" disabled={options.disabled || !question.trim()}>
          Propose search
        </button>
        <button type="button" className="subtle" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function Statements({
  audit,
  investigate,
  turn,
  inspect,
}: {
  audit: ClaimAudit
  investigate?: InvestigateOptions
  turn: Turn
  inspect: (index: number) => void
}) {
  const [focus, setFocus] = useState(false)
  const flagged = audit.rows.filter((row) => row.status !== 'support').length
  return (
    <div className="claim-audit">
      {flagged > 0 && flagged < audit.rows.length && (
        <label>
          <input
            type="checkbox"
            checked={focus}
            onChange={(event) => setFocus(event.target.checked)}
          />
          Show only statements needing attention ({flagged})
        </label>
      )}
      {audit.rows.map((row, i) => {
        if (focus && row.status === 'support') return null
        const color = ['mixed', 'conflict'].includes(row.status)
          ? 'conflict'
          : row.status === 'support'
            ? 'support'
            : 'unclear'
        return (
          <section key={i} id={'run-' + turn.id + '-claim-' + (i + 1)} tabIndex={-1}>
            <div className="claim-label">
              <b className={color}>{statementLabels[row.status]}</b>
              <span>Statement {i + 1}</span>
            </div>
            <p>{row.claim}</p>
            {row.guidance && <p className="fine">{row.guidance}</p>}
            {row.citations.map((citation) => {
              const record = turn.sources[citation.source - 1]
              const check = citation.review === undefined ? undefined : turn.review[citation.review]
              const notes = check ? reviewQuestions(check) : []
              return (
                <div className="statement-source" key={citation.source}>
                  <div className="claim-label">
                    {record ? (
                      <button className="link" onClick={() => inspect(citation.source - 1)}>
                        [{citation.source}] {sourceLabel(record)} · {record.key}
                      </button>
                    ) : (
                      <span>Source {citation.source}</span>
                    )}
                    <b className={citation.result}>{checkLabels[citation.result]}</b>
                  </div>
                  {check?.quote && <Passages row={check} />}
                  {check && <ManualMatches row={check} />}
                  {citation.resultPassages?.length ? (
                    <>
                      <strong>What the paper reported</strong>
                      <p className="fine">
                        Extraction and citation review selected the same result. The full statement
                        still needs review.
                      </p>
                      {citation.resultPassages.map((text, i) => <blockquote key={i}>{text}</blockquote>)}
                      {check?.passages && check.passages.length > citation.resultPassages.length && (
                        <details>
                          <summary>All selected passages</summary>
                          <Passages row={check} />
                        </details>
                      )}
                    </>
                  ) : check?.candidateQuote && (
                    <>
                      <strong>Passage to check</strong>
                      <Passages row={check} />
                    </>
                  )}
                  {check?.siteContext && <p>Adjacent site context · {check.siteContext}</p>}
                  {notes.length > 0 && (
                    <ul className="citation-checks">
                      {notes.map((note, j) => (
                        <li key={j}>{note}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )
            })}
            {!!row.omitted && <p className="fine">Additional citations omitted · {row.omitted}</p>}
            {investigate && row.selection && (
              <Investigate key={row.selection} row={row} number={i + 1} options={investigate} />
            )}
          </section>
        )
      })}
      {!!audit.omitted && <p className="fine">Additional statements omitted · {audit.omitted}</p>}
    </div>
  )
}

export function CitationReview({
  turn,
  inspect,
  recheck,
  investigate,
  original,
}: {
  turn: Turn
  recheck?: RecheckOptions
  investigate?: InvestigateOptions
  original?: Turn
  inspect: (index: number) => void
}) {
  const { save, error, exporting } = useEvidenceDownload(turn, true)
  const audit = turn.claimAudit
  const narrower = audit?.rows.some((row) => row.citations.some((c) => c.resultPassages?.length))
  const attention = audit?.rows.filter((row) => row.status !== 'support').length
  const conflicts = turn.review.filter((c) => c.verdict === 'conflict').length
  const flagged = turn.review.filter((c) => reviewQuestions(c).length > 0).length
  return (
    <details className="claim-review" open={original ? true : undefined}>
      <summary>
        {audit ? (
          <>
            Claim review · {audit.rows.length}{' '}
            {audit.rows.length === 1 ? 'statement' : 'statements'}
            {narrower && ' · Result excerpts available'}
            {!!attention && (
              <span>
                {' '}
                · {attention} need{attention === 1 ? 's' : ''} attention
              </span>
            )}
          </>
        ) : (
          <>
            Citation review · {turn.review.length}{' '}
            {turn.review.length === 1 ? 'citation' : 'citations'}
            {conflicts > 0 &&
              ' · ' + conflicts + ' potential ' + (conflicts === 1 ? 'conflict' : 'conflicts')}
            {flagged > 0 && <span> · {flagged} flagged for review</span>}
          </>
        )}
      </summary>
      <div className="claim-intro">
        <p className="fine">
          {audit
            ? 'Up to eight citations are checked against saved excerpts. Uncited statements are flagged by wording and may be missed. Verify each assessment in context.'
            : 'Check the model’s assessment against the original context. Web snippets and publication alerts require manual review.'}
        </p>
        {turn.searches.length > 0 && (
          <button
            className="subtle"
            disabled={exporting}
            onClick={() =>
              save(
                audit ? 'solvio-claims.csv' : 'solvio-citations.csv',
                citationCsv(turn),
                'text/csv',
              )
            }
          >
            <Download size={15} />
            {audit ? 'Claim CSV' : 'Citation CSV'}
          </button>
        )}
      </div>
      {recheck && turn.reviewer && <Recheck initial={turn.reviewer} {...recheck} />}
      {error && <p role="alert">{error}</p>}
      {audit ? (
        <Statements investigate={investigate} audit={audit} inspect={inspect} turn={turn} />
      ) : (
        turn.review.map((row, i) => {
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
                      <Passages row={row} />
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
                  {row.quote && <Passages row={row} />}
                  <ManualMatches row={row} />
                </>
              )}
            </section>
          )
        })
      )}
    </details>
  )
}
