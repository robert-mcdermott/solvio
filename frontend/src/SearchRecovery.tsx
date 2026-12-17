import { useState } from 'react'
import type { Turn } from './api'
import { sameConcepts } from './followup'

export type Recovery = {
  source: string
  preview: (terms: string[]) => Promise<boolean>
}

export function SearchRecovery({ turn, recovery }: { turn: Turn; recovery: Recovery }) {
  const failedExpansion = turn.searches.find((s) => s.count === null && s.expandedWithout)
  const original = turn.plan.terms!.filter((term) => term !== failedExpansion?.expandedWithout)
  const [terms, setTerms] = useState(original)
  const [open, setOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const cleaned = terms.map((t) => t.trim()).filter(Boolean)
  const unavailable = turn.searches.some((s) => s.count === null)
  const invalid =
    !cleaned.length ||
    cleaned.some(
      (t, i) =>
        !/^[\p{L}\p{N}_ +\-]{1,55}$/u.test(t) ||
        !/[\p{L}\p{N}]/u.test(t) ||
        /\b(?:and|or|not)\b/i.test(t) ||
        cleaned.slice(0, i).some((old) => sameConcepts([old], [t])),
    )
  const unchanged = sameConcepts(cleaned, original)
  const blocked = saving || invalid || (!unavailable && unchanged)
  if (!open)
    return (
      <button className="subtle" type="button" onClick={() => setOpen(true)}>
        {failedExpansion ? 'Retry broader search' : unavailable ? 'Review retry' : 'Revise search terms'} · {recovery.source}
      </button>
    )
  return (
    <form
      className="followup-editor"
      aria-label="Revise topic search"
      onSubmit={async (event) => {
        event.preventDefault()
        if (blocked) return
        setSaving(true)
        try {
          if (await recovery.preview(cleaned)) setOpen(false)
        } finally {
          setSaving(false)
        }
      }}
    >
      <strong>
        {recovery.source} ·{' '}
        {failedExpansion ? 'Review the broader query' : unavailable ? 'Retry or edit the original search' : 'Try different terms'}
      </strong>
      <p>
        {unavailable
          ? 'You can keep these terms and retry later.'
          : 'Remove a secondary concept or replace it with a synonym.'}{' '}
        Keep the original question
        {turn.plan.publicationDates
          ? ' and publication dates (' + turn.plan.publicationDates.join(' to ') + ')'
          : ''}
        .
      </p>
      <div className="concepts">
        {terms.map((term, i) => (
          <label key={i}>
            Concept {i + 1}
            <input
              value={term}
              autoComplete="off"
              maxLength={55}
              onChange={(e) => setTerms(terms.map((t, j) => (j === i ? e.target.value : t)))}
            />
          </label>
        ))}
      </div>
      <p>
        Use distinct public terms. Clear a box to drop a concept. Preview adds a new turn. No lookup
        or model call runs before approval.
      </p>
      {invalid && (
        <p role="alert">
          Enter one to four different terms using letters, numbers, spaces, hyphens, underscores or
          plus signs. Leave out AND, OR and NOT.
        </p>
      )}
      <div className="decision-row">
        {terms.length < 4 && (
          <button type="button" className="link" onClick={() => setTerms([...terms, ''])}>
            Add concept
          </button>
        )}
        <button
          type="button"
          className="link"
          onClick={() => {
            setTerms(original)
            setOpen(false)
          }}
        >
          Cancel
        </button>
        <button type="submit" className="primary" disabled={blocked}>
          Preview search
        </button>
      </div>
    </form>
  )
}
