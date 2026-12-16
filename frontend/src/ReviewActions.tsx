import { useState } from 'react'
import { PencilLine, RotateCcw } from 'lucide-react'
import type { Turn } from './api'
import { conceptError, sameConcepts, type ReviewChoice } from './followup'

export function ReviewActions({
  plan,
  deciding,
  decide,
}: {
  plan: Turn['plan']
  deciding: boolean
  decide: (action: ReviewChoice, terms?: string[]) => void
}) {
  const decision = plan.nextDecision ?? plan.decision
  const proposal =
    plan.adaptive && decision?.action === 'search' && decision.option === undefined
      ? decision
      : undefined
  const [draft, setDraft] = useState<string[] | null>(null)
  const [error, setError] = useState('')
  const original = plan.modelTerms ?? proposal?.terms
  const deadline = plan.expires && (
    <small>
      Review by{' '}
      {new Date(plan.expires).toLocaleString(undefined, {
        dateStyle: 'medium',
        timeStyle: 'short',
      })}
    </small>
  )
  if (draft && proposal && original) {
    return (
      <form
        className="followup-editor"
        onSubmit={(event) => {
          event.preventDefault()
          if (deciding) return
          const terms = draft.map((t) => t.trim())
          const message = conceptError(terms, proposal.terms)
          setError(message)
          if (!message) decide('revise', terms)
        }}
      >
        <div className="row">
          <strong>Edit follow-up terms</strong>
          {!sameConcepts(draft, original) && (
            <button
              type="button"
              className="link"
              disabled={deciding}
              onClick={() => {
                setDraft(original)
                setError('')
              }}
            >
              <RotateCcw size={14} /> Restore original
            </button>
          )}
        </div>
        <div className="concepts">
          {draft.map((term, i) => (
            <label key={i}>
              Concept {i + 1}
              <input
                type="text"
                value={term}
                autoFocus={i === 0}
                maxLength={55}
                disabled={deciding}
                autoComplete="off"
                onChange={(event) => {
                  setDraft(draft.map((old, j) => (i === j ? event.target.value : old)))
                  setError('')
                }}
              />
            </label>
          ))}
        </div>
        <p>
          Use public terms only. Preview saves your changes in this chat. No search or model call
          runs until you approve.
        </p>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <div className="decision-row">
          {deadline}
          <button
            type="button"
            className="subtle"
            disabled={deciding}
            onClick={() => {
              setDraft(null)
              setError('')
            }}
          >
            Discard edits
          </button>
          <button type="submit" className="primary" disabled={deciding}>
            Preview revision
          </button>
        </div>
      </form>
    )
  }
  return (
    <>
      {proposal && !plan.nextDecision && (
        <button
          className="link edit-concepts"
          disabled={deciding}
          onClick={() => setDraft(proposal.terms)}
        >
          <PencilLine size={15} /> Edit terms
        </button>
      )}
      <div className="decision-row">
        {deadline}
        <button className="subtle" disabled={deciding} onClick={() => decide('cancel')}>
          {plan.registration || proposal || (plan.discovery && decision)
            ? 'Keep papers and stop'
            : 'Cancel search'}
        </button>
        <button
          className="primary"
          disabled={deciding || !plan.queries?.length}
          onClick={() => decide('approve')}
        >
          {plan.discovery?.review
            ? 'Approve this search'
            : plan.orchestrated
              ? 'Approve investigation'
              : plan.projectLink?.pmids
                ? 'Fetch abstracts'
                : plan.registration
                  ? 'Look up trial'
                  : 'Approve and search'}
        </button>
      </div>
    </>
  )
}
