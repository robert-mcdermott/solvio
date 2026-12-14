import { createContext, useContext, useState } from 'react'
import { MessagesSquare, ArrowUpRight } from 'lucide-react'
import { Modal } from './Dialogs'
import type { Snapshot } from './resultSummary'
import './chat-context.css'

export const ResultBridge = createContext<((result: Snapshot) => Promise<void>) | null>(null)

export function ResultCard({
  result,
  ask,
  preview = false,
}: {
  result: Snapshot
  ask?: () => void
  preview?: boolean
}) {
  const { chart, text } = result
  const lo = Math.min(0, ...chart.rows.map((r) => r.value)),
    hi = Math.max(0, ...chart.rows.map((r) => r.value))
  const percent = (v: number) => (100 * (v - lo)) / (hi - lo || 1)
  return (
    <section className="result-card" aria-label="Analysis snapshot">
      <div className="result-figure">
        <small>{chart.synthetic ? 'Synthetic example · ' : ''}Analysis snapshot</small>
        <h3>{chart.title}</h3>
        <p>{chart.axis}</p>
        <div className="result-bars">
          {chart.rows.map(({ label, value }, i) => (
            <div key={i}>
              <span>{label}</span>
              <div aria-hidden="true">
                <i
                  style={{
                    left: percent(Math.min(value, 0)) + '%',
                    width: Math.abs(percent(value) - percent(0)) + '%',
                    background: value < 0 ? '#5784cd' : undefined,
                  }}
                />
                <b style={{ left: percent(0) + '%' }} />
              </div>
              <strong title={String(value)}>{+value.toPrecision(5)}</strong>
            </div>
          ))}
        </div>
      </div>
      <details open={preview}>
        <summary>Summary and values</summary>
        <p>{text}</p>
      </details>
      {ask && (
        <button type="button" className="subtle" onClick={ask}>
          Ask about this result <ArrowUpRight size={15} />
        </button>
      )}
    </section>
  )
}

export function BringToChat({ build }: { build: () => Snapshot }) {
  const save = useContext(ResultBridge)
  const [preview, show] = useState<Snapshot>()
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  if (!save) return null
  return (
    <>
      <button
        type="button"
        className="subtle"
        onClick={() => {
          try {
            fail('')
            show(build())
          } catch (e) {
            fail((e as Error).message)
          }
        }}
      >
        <MessagesSquare size={16} /> Bring to chat
      </button>
      {preview ? (
        <Modal
          title="Save a result to chat"
          close={() => {
            if (!busy) {
              show(undefined)
              fail('')
            }
          }}
        >
          <p>
            Saving closes this temporary analysis. Export the full results first if you need them.
          </p>
          <ResultCard result={preview} preview />
          <p>
            Check labels and small groups for sensitive data. Saving exits the analysis. No model is
            called. Your next Fast chat question can send these labels, values and notes as text. No
            image or source file is sent.
          </p>
          {error && <p role="alert">{error}</p>}
          <button
            type="button"
            disabled={busy}
            className="primary"
            onClick={async () => {
              wait(true)
              try {
                await save(preview)
              } catch (e) {
                fail((e as Error).message)
              } finally {
                wait(false)
              }
            }}
          >
            {busy ? 'Saving…' : 'Save to chat'}
          </button>
        </Modal>
      ) : (
        error && <p role="alert">{error}</p>
      )}
    </>
  )
}
