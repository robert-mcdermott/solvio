import { useEffect, useRef, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { request, type ResearchModel } from './api'
import { projection, schema } from './dataPlans'
import type { Dataset } from './dataset'
import {
  localVisitPlan,
  measurementPlan,
  pairedExample,
  visitsExample,
  type Mapping,
} from './measurementPlan'
import { callLabel, type CallUsage } from './usage'

export function MeasurementPlanner({
  table,
  model,
  reasoning,
  initial,
  visits,
  close,
  apply,
}: {
  table: Dataset
  model: ResearchModel
  reasoning: string
  initial: string
  visits: boolean
  close: () => void
  apply: (proposal: Mapping) => void
}) {
  const [question, edit] = useState(initial)
  const [fields, change] = useState(() => schema(table))
  const [result, propose] = useState<Mapping | undefined>(() =>
    localVisitPlan(initial, fields, table),
  )
  const [error, fail] = useState('')
  // A provider can return a valid mapping with no usage metadata.
  const [usage, report] = useState<string>()
  const [busy, wait] = useState(false)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])
  const columns = fields.filter((f) => f.label.trim() && f.kind !== 'empty')
  const example = visits ? visitsExample : pairedExample
  function reset() {
    propose(undefined)
    fail('')
    report(undefined)
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait(false)
    reset()
    close()
  }
  async function ask() {
    if (!question.trim() || !columns.length || active.current) return
    const controller = new AbortController()
    active.current = controller
    wait(true)
    reset()
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          ...projection(question.trim(), columns, model, reasoning),
          modelVersion: model.version,
          target: 'measurement',
        },
        controller.signal,
      )
      const data: { plan: unknown; toolId: string; toolVersion: number; usage: CallUsage[] } =
        await response.json()
      if (controller.signal.aborted) return
      if (data.toolId !== 'plan_measurement' || data.toolVersion !== 1)
        throw Error('Refresh to use the current workflow planner.')
      report(data.usage.map(callLabel).join(' · '))
      propose(measurementPlan(data.plan, columns, table, question))
    } catch (e) {
      if (!controller.signal.aborted) fail((e as Error).message)
    } finally {
      if (active.current === controller) {
        active.current = null
        wait(false)
      }
    }
  }
  const multi = result?.operation === 'visits'
  const schedule = result?.schedule
  return (
    <section className="measurement-planner stack" aria-label="Plan a project analysis">
      <header>
        <Sparkles size={16} /> Plan paired or longitudinal analysis
      </header>
      <label>
        Research question
        <textarea
          rows={3}
          value={question}
          maxLength={2000}
          disabled={busy}
          placeholder={example}
          onChange={(e) => {
            edit(e.target.value)
            reset()
          }}
        />
      </label>
      {!question && (
        <button className="link" disabled={busy} onClick={() => edit(example)}>
          Use example question
        </button>
      )}
      {result && usage === undefined ? (
        <p>
          Matched the visit schedule and checked the table in this browser. No model call or job
          submission.
        </p>
      ) : (
        <>
          <p>
            Send only this question and the column IDs, labels and types below to{' '}
            <strong>
              {model.provider} / {model.model}
            </strong>{' '}
            ({reasoning} reasoning). Clear a label to omit it. No rows, file name or chat history
            are sent.
          </p>
          <div className="measurement-labels">
            {fields.map(
              (f, i) =>
                f.kind !== 'empty' && (
                  <label key={f.id}>
                    {f.id} · {f.kind}
                    <input
                      maxLength={120}
                      disabled={busy}
                      value={f.label}
                      placeholder="Omitted"
                      onChange={(e) => {
                        change(
                          fields.map((item, j) =>
                            i === j ? { ...item, label: e.target.value } : item,
                          ),
                        )
                        reset()
                      }}
                    />
                  </label>
                ),
            )}
          </div>
        </>
      )}
      {usage && <small>{usage}</small>}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div className="mapping-summary" role="status">
          <strong>{multi ? 'Longitudinal visits' : 'Paired change'} · Proposed columns</strong>
          <dl>
            <dt>Participant ID</dt>
            <dd>{result.participant || 'Choose ID column'}</dd>
            <dt>{multi ? 'Study day' : 'Baseline'}</dt>
            <dd>{result.first || 'Choose column'}</dd>
            <dt>{multi ? 'Score' : 'Follow-up'}</dt>
            <dd>{result.second || 'Choose column'}</dd>
          </dl>
          {(!result.first || !result.second || !result.participant) && (
            <p className="notice">
              Some columns were missing or ambiguous. Choose the remaining columns after applying.
            </p>
          )}
          {multi &&
            (schedule ? (
              <p>
                Days {schedule.days.join(', ')} · ±{schedule.tolerance} days · Day {schedule.target}{' '}
                minus day 0
              </p>
            ) : (
              <p>
                Specify the visit days, window and follow-up manually. For example, “days 0, 28, 56,
                84 (±3 days). Compare day 84 with baseline.”
              </p>
            ))}
          {result.coverage && (
            <p className="mapping-coverage">
              <strong>
                {result.coverage.included} of {result.coverage.total} complete pairs
              </strong>
              {result.coverage.outside !== undefined &&
                ' · ' +
                  result.coverage.outside +
                  (result.coverage.outside === 1 ? ' row' : ' rows') +
                  ' outside windows'}
              <br />
              Checked in this browser. Confirm that the visits measure the same outcome in the same
              units.
            </p>
          )}
          <p>
            Applying replaces the current mapping. Check the original headers, units, visit order
            and exclusions before saving.
          </p>
        </div>
      )}
      <div className="pipeline-input">
        {result ? (
          <button
            className="primary"
            onClick={() => {
              apply(result)
              cancel()
            }}
          >
            Apply mapping
          </button>
        ) : (
          <button
            className="primary"
            disabled={busy || !question.trim() || question.length > 2000 || !columns.length}
            onClick={ask}
          >
            {busy ? 'Planning…' : 'Send for planning'}
          </button>
        )}
        <button className="subtle" onClick={cancel}>
          {busy ? 'Cancel planning' : 'Map manually'}
        </button>
      </div>
    </section>
  )
}
