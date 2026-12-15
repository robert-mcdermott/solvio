import { Download } from 'lucide-react'
import { useState } from 'react'
import { ReviewerPicker } from './ResearchOptions'
import type { Turn, ResearchModel, Reviewer } from './api'
import {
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

function Statements({
  audit,
  turn,
  inspect,
}: {
  audit: ClaimAudit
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
          <section key={i}>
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
                  {check?.quote && <blockquote>{check.quote}</blockquote>}
                  {check?.candidateQuote && (
                    <>
                      <strong>Passage to check</strong>
                      <blockquote>{check.candidateQuote}</blockquote>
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
  original,
}: {
  turn: Turn
  recheck?: RecheckOptions
  original?: Turn
  inspect: (index: number) => void
}) {
  const { save, error, exporting } = useEvidenceDownload(turn, true)
  const audit = turn.claimAudit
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
        <Statements audit={audit} inspect={inspect} turn={turn} />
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
        })
      )}
    </details>
  )
}
