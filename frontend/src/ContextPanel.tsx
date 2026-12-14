import { useState } from 'react'
import type { ResearchModel } from './api'
import { compactDraft, tokenEstimate, type HistoryInfo, type MemoryChange } from './contextWindow'

export function ContextPanel({
  model,
  history,
  change,
  apply,
  compact,
  estimate,
  reserve,
  available,
  open,
}: {
  model?: ResearchModel
  history: HistoryInfo
  change?: MemoryChange
  apply: (c?: MemoryChange) => void
  compact: boolean
  estimate: { base: number; prior: number }
  reserve: number
  available: boolean
  open: (id: string) => void
}) {
  const [editing, edit] = useState(compact)
  const [text, write] = useState(() =>
    change && 'brief' in change ? change.brief.text : compactDraft(history),
  )
  const limit = model?.contextWindow
  const total = estimate.base + estimate.prior + reserve
  const n = history.basis.length
  return (
    <section className="context-panel">
      <h3>{model?.model} · Fast chat estimate</h3>
      <p>
        {(estimate.base + estimate.prior).toLocaleString()} input + {reserve.toLocaleString()} reply
        reserve · {limit ? limit.toLocaleString() + ' token window' : 'Window not configured'}
      </p>
      {limit && (
        <progress aria-label="Estimated context usage" value={Math.min(limit, total)} max={limit} />
      )}
      {limit && total > limit && (
        <p role="alert">
          {estimate.base + reserve > limit
            ? 'Shorten your question or attachment. Current inputs cannot fit.'
            : 'Older exchanges may be omitted. Review a compact brief before sending.'}
        </p>
      )}
      <p>
        Estimates use UTF-8 size. Actual token counts vary. Search results and project selections
        can change the total. Each answer records the history used.
      </p>
      <p>
        {history.total} completed {history.total === 1 ? 'exchange' : 'exchanges'}. Fast chat
        considers up to five on this model configuration, up to 5,000 characters per prior answer
        and 4,000 per prior attachment. Solvio drops the oldest whole exchanges first when space
        runs short.
      </p>
      {history.active?.plan.brief && (
        <details>
          <summary>Active brief</summary>
          <p style={{ whiteSpace: 'pre-wrap' }}>{history.active.plan.brief.text}</p>
        </details>
      )}
      {!available ? (
        <p>Clear project context or finish the active request to compact this chat.</p>
      ) : !n ? (
        <p>
          No eligible exchanges yet. Project selections, model changes, web-assisted answers and
          plot drafts limit what can go into a brief.
        </p>
      ) : editing ? (
        <>
          <h3>Review compact brief</h3>
          <p>
            Editable excerpts from {n} eligible {n === 1 ? 'exchange' : 'exchanges'}, newest 20 at
            most. No model call. Verify exclusions, reference groups, units, disagreements and
            important numbers against the originals. Attachments and source passages are omitted.
          </p>
          <textarea
            aria-label="Compact brief"
            rows={8}
            maxLength={4000}
            value={text}
            onChange={(e) => write(e.target.value)}
          />
          <small>
            {text.length} / 4,000 characters · ~{tokenEstimate(text)} tokens
          </small>
          <details>
            <summary>Original exchanges</summary>
            {[...history.basis].reverse().map((t, i) => (
              <button className="link" key={t.id} onClick={() => open(t.id)}>
                T{i + 1} · {t.question.slice(0, 80)}
              </button>
            ))}
          </details>
          <p>
            Sending your next Fast chat question saves this brief in place of earlier model context.
            The full transcript stays here. Subsequent Fast chat replies can use it until you clear
            it or change context.
          </p>
          <button
            type="button"
            className="primary"
            disabled={!text.trim() || !model}
            onClick={() =>
              apply({
                brief: {
                  text: text.trim(),
                  basis: history.basis.map((t) => t.id),
                  version: model!.version,
                },
              })
            }
          >
            Use reviewed brief
          </button>
        </>
      ) : (
        <button type="button" className="primary" onClick={() => edit(true)}>
          Compact history
        </button>
      )}
      {available && history.total > 0 && (
        <div className="context-actions">
          {change && (
            <button className="link" onClick={() => apply()}>
              Cancel pending change
            </button>
          )}
          <button className="link" onClick={() => apply({ fresh: true })}>
            Start fresh on next question
          </button>
        </div>
      )}
    </section>
  )
}
