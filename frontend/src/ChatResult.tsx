import { RunReplay, SettingsPreview, type OpenRun } from './RunReplay'
import { makeRecord, type RunSource } from './chatReplay'
import { createContext, useContext, useState } from 'react'
import { MessagesSquare, ArrowUpRight } from 'lucide-react'
import { ChatFigureView } from './ChatFigureView'
import {
  disclosure,
  fitsChat,
  initialIndex,
  selectedValue,
  type ChatFigure,
  type Focus,
} from './chatFigures'
import { Modal } from './Dialogs'
import type { Snapshot } from './resultSummary'
import './chat-context.css'

export const ResultBridge = createContext<((result: Snapshot) => Promise<void>) | null>(null)

export function ResultCard({
  result,
  ask,
  preview = false,
  open,
  initial,
}: {
  result: Snapshot
  ask?: (focus?: Focus) => void
  preview?: boolean
  open?: OpenRun
  initial?: number
}) {
  const { chart, text, figure } = result
  const [picked, select] = useState<number | undefined>(initial)
  const index = picked ?? (figure ? initialIndex(figure) : 0)
  const point = selectedValue(chart, figure, index)
  const lo = Math.min(0, ...chart.rows.map((r) => r.value)),
    hi = Math.max(0, ...chart.rows.map((r) => r.value))
  const percent = (v: number) => (100 * (v - lo)) / (hi - lo || 1)
  return (
    <section className="result-card" aria-label="Analysis snapshot">
      <div className="result-figure">
        <small>
          {chart.synthetic ? 'Synthetic example · ' : ''}
          {figure ? 'Interactive chart' : 'Analysis snapshot'}
        </small>
        <h3>{chart.title}</h3>
        {figure ? (
          <div className="chat-figure">
            <ChatFigureView
              figure={figure}
              synthetic={chart.synthetic}
              index={index}
              select={select}
            />
          </div>
        ) : (
          <>
            <p>{chart.axis}</p>
            <div className="result-bars">
              {chart.rows.map(({ label, value }, i) => (
                <div key={i} data-selected={picked === i}>
                  <span>
                    {preview ? (
                      label
                    ) : (
                      <button
                        className="link"
                        type="button"
                        aria-pressed={picked === i}
                        onClick={() => select(i)}
                      >
                        {label}
                      </button>
                    )}
                  </span>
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
          </>
        )}
        {(figure || picked !== undefined) && (
          <div className="chart-choice">
            <div aria-live="polite">
              <strong>{point.label}</strong>
              <p>{point.detail}</p>
            </div>
            {ask && (
              <button type="button" className="subtle" onClick={() => ask(point)}>
                Ask about selection <ArrowUpRight size={15} />
              </button>
            )}
          </div>
        )}
      </div>
      <details open={preview}>
        <summary>Summary and values</summary>
        <p>{text}</p>
      </details>
      {ask && (
        <button type="button" className="subtle" onClick={() => ask()}>
          Ask about this result <ArrowUpRight size={15} />
        </button>
      )}
      {result.run && open && <RunReplay snapshot={result} open={open} />}
    </section>
  )
}

export function BringToChat({
  build,
  plot,
  source,
}: {
  build: () => Snapshot
  plot?: () => ChatFigure
  source?: () => RunSource
}) {
  const [record, setRecord] = useState<RunSource>()
  const [keep, choose] = useState(false)
  const [figure, offer] = useState<ChatFigure>()
  const [interactive, include] = useState(false)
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
            const result = build()
            setRecord(source?.())
            choose(false)
            const data = plot?.()
            offer(data && fitsChat(data) ? data : undefined)
            include(false)
            show(result)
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
          {figure ? (
            <InteractiveOption {...{ figure, interactive, busy, include }} />
          ) : (
            plot && <p>Chart exceeds the interactive size limit. The summary can still be saved.</p>
          )}
          {record?.input && (
            <>
              <label className="save-interactive">
                <input
                  type="checkbox"
                  checked={keep}
                  disabled={busy}
                  onChange={(e) => choose(e.target.checked)}
                />
                <span>
                  <strong>Save settings for replay</strong>
                  <small>
                    Store column positions, analysis settings and input and result fingerprints in
                    this chat. Revisions on the same file link to the original result. Keep the file
                    for future checks.
                  </small>
                </span>
              </label>
              {keep && <SettingsPreview settings={record.settings} input={record.input} />}
            </>
          )}
          <ResultCard
            key={String(interactive)}
            result={interactive ? { ...preview, figure } : preview}
            preview
          />
          <p>
            Check for sensitive labels and small groups. Saving calls no model. Fast chat can send
            the summary and a selection you choose as text. The original file stays out of chat.
          </p>
          {error && <p role="alert">{error}</p>}
          <button
            type="button"
            disabled={busy}
            className="primary"
            onClick={async () => {
              wait(true)
              try {
                const run = keep && record ? await makeRecord(record) : undefined
                await save({ ...preview, figure: interactive ? figure : undefined, run })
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

export function InteractiveOption({
  figure,
  interactive,
  busy,
  include,
}: {
  figure: ChatFigure
  interactive: boolean
  busy: boolean
  include: (on: boolean) => void
}) {
  return (
    <label className="save-interactive">
      <input
        type="checkbox"
        disabled={busy}
        checked={interactive}
        onChange={(e) => include(e.target.checked)}
      />
      <span>
        <strong>Include interactive chart</strong>
        <small>Also store on this Solvio server · {disclosure(figure)}</small>
      </span>
    </label>
  )
}
