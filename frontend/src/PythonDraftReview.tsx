import { useMemo, useState } from 'react'
import { download } from './api'
import type { Field } from './dataPlans'
import type { Dataset } from './dataset'
import { Modal } from './Dialogs'
import {
  draftInput,
  draftSource,
  reviewRecord,
  tools,
  type PythonPlan,
  type Suggestion,
} from './pythonDraft'
import './python-draft.css'

type Props = {
  table: Dataset
  fields: Field[]
  suggestion?: Suggestion
  open: boolean
  close: () => void
}

export function PythonDraft({ table, fields, suggestion, open, close }: Props) {
  const eligible = (suggestion?.fields ?? fields).filter((f) => f.kind === 'number')
  const [plan, setPlan] = useState<PythonPlan>(
    suggestion?.plan ?? {
      operation: 'bootstrap_mean',
      x: '',
      y: null,
      missing: 'blank',
    },
  )
  const [unit, setUnit] = useState('')
  const [edits, setEdits] = useState<string>()
  const [review, setReview] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const paired = plan.operation === 'paired_change'
  const template = draftSource(plan.operation)
  const source = edits ?? template
  const changed = source !== template
  const input = useMemo(() => {
    if (!plan.x || (paired && !plan.y)) return
    try {
      return draftInput(table, suggestion?.fields ?? fields, plan)
    } catch (e) {
      return { problem: (e as Error).message }
    }
  }, [table, fields, suggestion, plan, paired])
  if (!open) return null
  const data = input && 'data' in input ? input.data : undefined

  function invalidate() {
    setReview('')
    setError('')
  }
  function update(next: Partial<PythonPlan>) {
    invalidate()
    setEdits(undefined)
    setPlan({ ...plan, ...next })
  }
  async function approve() {
    if (!data || busy) return
    setBusy(true)
    try {
      setReview(await reviewRecord(table, plan, unit, source, data, suggestion))
    } catch {
      setError('A secure browser context and SHA-256 file fingerprint are required for review.')
    } finally {
      setBusy(false)
    }
  }
  function column(axis: 'x' | 'y', label: string) {
    return (
      <label>
        {label}
        <select value={plan[axis] ?? ''} onChange={(e) => update({ [axis]: e.target.value })}>
          <option value="">Choose a column</option>
          {eligible.map((f) => (
            <option key={f.id} value={f.id}>
              {f.id} · {fields.find((c) => c.id === f.id)?.label}
            </option>
          ))}
        </select>
      </label>
    )
  }
  return (
    <Modal title="Python draft" close={close}>
      <div className="data-analysis python-draft">
        <p>
          <strong>Review and export only.</strong> Solvio won’t run or upload this script or its
          input. Drafts clear when you leave data chat.
        </p>
        {suggestion && (
          <p>
            Suggested by {suggestion.model} · {suggestion.reasoning} reasoning
            {suggestion.usage ? ' · ' + suggestion.usage : ''}. Only selected numeric columns are
            available.
          </p>
        )}
        <fieldset disabled={busy || changed}>
          <label>
            Estimate
            <select
              value={plan.operation}
              onChange={(e) => {
                const operation = e.target.value as PythonPlan['operation']
                update({ operation, y: operation === 'paired_change' ? '' : null })
              }}
            >
              {Object.entries(tools).map(([id, name]) => (
                <option
                  key={id}
                  value={id}
                  disabled={id === 'paired_change' && eligible.length < 2}
                >
                  {name}
                </option>
              ))}
            </select>
          </label>
          {column('x', paired ? 'Before' : 'Measurement')}
          {paired && column('y', 'After')}
          <label>
            Missing values
            <select
              value={plan.missing}
              onChange={(e) => update({ missing: e.target.value as PythonPlan['missing'] })}
            >
              <option value="blank">Blanks only</option>
              <option value="common">Blanks, NA, N/A, NULL</option>
            </select>
          </label>
          <label>
            {paired ? 'Shared unit' : 'Unit'}
            <input
              placeholder="e.g. points"
              maxLength={50}
              value={unit}
              onChange={(e) => {
                invalidate()
                setUnit(e.target.value)
              }}
            />
          </label>
        </fieldset>
        <section className="draft-contract">
          {input && 'problem' in input ? (
            <strong role="alert">{input.problem}</strong>
          ) : input ? (
            <>
              <strong>
                {input.included} complete · {input.excluded} excluded · {table.rows.length} in data
                export
              </strong>
              <div>
                JSON input · {paired ? '[before, after]' : '[value]'} per row · null for missing
              </div>
              <code>{input.preview}</code> <small>First rows</small>
            </>
          ) : (
            <strong>
              Choose {paired ? 'two measurements in the same unit' : 'a numeric column'} to preview
              the input.
            </strong>
          )}
          <div>
            Template output · JSON counts,{' '}
            {paired ? 'mean change (after − before)' : tools[plan.operation].toLowerCase()}{' '}
            {unit.trim() && '(' + unit.trim() + ')'} and a 95% percentile bootstrap interval.
          </div>
        </section>
        <p>
          Use independent rows{paired ? ', one pair per participant' : ''}. The template drops
          incomplete rows and resamples 2,000 times with seed 42. Small samples can give unreliable
          intervals. Collapsed intervals return null.
        </p>
        <div className="row">
          <strong>analysis.py · Python 3.12+ · standard library</strong>
          {changed && (
            <button disabled={busy} className="link" onClick={() => update({})}>
              Discard edits
            </button>
          )}
        </div>
        {(!data || !unit.trim()) && (
          <small>Choose valid measurements and enter a unit to edit the script.</small>
        )}
        <textarea
          aria-label="Python source"
          spellCheck={false}
          wrap="off"
          value={source}
          maxLength={30000}
          disabled={busy}
          readOnly={!data || !unit.trim()}
          onChange={(e) => {
            invalidate()
            setEdits(e.target.value)
          }}
        />
        {changed && (
          <p role="status">
            Edits are unverified and may change requirements or results. Discard edits to unlock
            template settings.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="analysis-actions">
          {review && data ? (
            <>
              <button className="subtle" onClick={() => download('analysis.py', source)}>
                Script .py
              </button>
              <button
                className="subtle"
                onClick={() => download('review.json', review, 'application/json')}
              >
                Review record
              </button>
              <button
                className="subtle"
                onClick={() => download('input.json', data, 'application/json')}
              >
                Numeric data · all rows
              </button>
            </>
          ) : (
            <>
              <small>Check the code, units and input before exporting.</small>
              <button
                className="primary"
                onClick={approve}
                disabled={busy || !source.trim() || !data || !unit.trim()}
              >
                Mark reviewed for export
              </button>
            </>
          )}
        </div>
      </div>
    </Modal>
  )
}
