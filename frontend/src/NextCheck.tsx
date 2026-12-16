import { useEffect, useMemo, useRef, useState } from 'react'
import { ListChecks } from 'lucide-react'
import { request, versionLabel, type ResearchModel, type ToolVersion } from './api'
import { callLabel, type CallUsage } from './usage'
import type { Plan } from './dataPlans'
import type { Dataset } from './dataset'
import type { WorkflowResults } from './tableWorkflow'
import {
  checkPayload,
  extend,
  nextChecks,
  selectedCheck,
  signals,
  type Diagnostic,
  type CheckScope,
} from './adaptiveAnalysis'

export function NextCheck({
  table,
  steps,
  results,
  checks = [],
  scope,
  model,
  reasoning,
  accept,
}: {
  table: Dataset
  steps: Plan[]
  results: WorkflowResults
  checks?: Diagnostic[]
  scope?: CheckScope
  model?: ResearchModel
  reasoning: string
  accept: (run: ReturnType<typeof extend>) => void
}) {
  const choices = useMemo(
    () => nextChecks(table, steps, results, scope),
    [table, steps, results, scope],
  )
  const [active, select] = useState(0)
  const [ask, setAsk] = useState(false)
  const [goal, setGoal] = useState(
    'Which check can help explain the missing observations or unavailable results?',
  )
  const [omit, exclude] = useState<number[]>([])
  const [recommend, setRecommendation] = useState<number>()
  const [usage, setUsage] = useState('')
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  if (!choices.length) return null
  const candidate = choices[active]
  const { basis, signal, observed } = candidate.option
  const total = table.rows.length
  const missing = steps[0].missing
  const selected = choices.filter((_, i) => !omit.includes(i))
  const payload = checkPayload(goal, total, missing, selected)
  function reset() {
    setRecommendation(undefined)
    fail('')
  }
  async function suggest() {
    if (!model || busy || !selected.length || !payload.question) return
    const c = new AbortController()
    controller.current = c
    wait(true)
    reset()
    setUsage('')
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          ...payload,
          target: 'next_check',
          route: model.id,
          model: model.model,
          provider: model.provider,
          modelVersion: model.version,
          reasoning,
        },
        c.signal,
      )
      const result: ToolVersion & { plan: unknown; usage: CallUsage[] } = await response.json()
      if (c.signal.aborted) return
      const choice = selectedCheck(result.plan, selected)
      const i = choice ? choices.indexOf(choice) : -1
      setRecommendation(i)
      if (i >= 0) select(i)
      setUsage([model.model + versionLabel(result), ...result.usage.map(callLabel)].join(' · '))
    } catch (e) {
      if (!c.signal.aborted) fail((e as Error).message)
    } finally {
      if (!c.signal.aborted) wait(false)
    }
  }
  function run() {
    try {
      accept(
        extend(
          table,
          steps,
          results,
          checks,
          candidate,
          recommend === active ? 'model' : 'browser',
          scope,
        ),
      )
    } catch (e) {
      fail((e as Error).message)
    }
  }
  return (
    <details className="next-check">
      <summary>
        <ListChecks size={17} /> Review next checks{' '}
        <span>
          {signals[signal]} · {observed}/{total} observed
        </span>
      </summary>
      <fieldset disabled={busy}>
        <label>
          Proposed step {steps.length + 1}
          <select value={active} onChange={(e) => select(Number(e.target.value))}>
            {choices.map((c, i) => (
              <option key={i} value={i}>
                {c.title}
              </option>
            ))}
          </select>
        </label>
        <p>
          Step {basis} · {signals[signal]} · {observed} of {total} observed. {candidate.reason}
        </p>
        <small>
          {scope &&
            'Checks use the original column names here and your reviewed labels in model requests. '}
          Uses all original rows in this tab.{' '}
          {missing === 'common'
            ? 'Blanks, NA, N/A and NULL count as missing.'
            : 'Only blanks count as missing.'}{' '}
          Check the units and whether rows represent independent observations.
        </small>
        {model && (
          <button className="link" aria-expanded={ask} onClick={() => setAsk(!ask)}>
            {ask ? 'Hide model request' : 'Ask model to choose'}
          </button>
        )}
        {model && ask && (
          <section>
            <p>
              One request to{' '}
              <strong>
                {model.provider} · {model.model}
              </strong>{' '}
              · {reasoning} reasoning. Review the labels and counts for sensitive information. No
              row values, filename or chat history are included. Charges may apply.
            </p>
            <label>
              Research question
              <textarea
                rows={2}
                maxLength={2000}
                value={goal}
                onChange={(e) => {
                  reset()
                  setGoal(e.target.value)
                }}
              />
            </label>
            <strong>Checks to share</strong>
            {choices.map((c, i) => (
              <label className="check-choice" key={i}>
                <input
                  type="checkbox"
                  checked={!omit.includes(i)}
                  onChange={(e) => {
                    reset()
                    exclude(e.target.checked ? omit.filter((j) => j !== i) : [...omit, i])
                  }}
                />
                Step {c.option.basis} · {c.option.observed}/{total} ·{' '}
                {scope
                  ? [signals[c.option.signal], c.option.measure, c.option.group]
                      .filter(Boolean)
                      .join(' · ')
                  : c.title}
                {!scope && c.option.signal === 'group_totals' ? ' for ' + c.option.measure : ''}
              </label>
            ))}
            <details>
              <summary>Preview model input</summary>
              <pre>{JSON.stringify(payload, null, 2)}</pre>
            </details>
            <button
              className="subtle"
              onClick={suggest}
              disabled={!selected.length || !goal.trim()}
            >
              {busy ? 'Requesting suggestion…' : 'Send for suggestion'}
            </button>
          </section>
        )}
        {recommend !== undefined && (
          <p role="status">
            {recommend < 0
              ? 'The model suggested stopping. You can still choose a local check.'
              : 'Model suggestion · ' + choices[recommend].title}
          </p>
        )}
        {usage && <small>{usage}</small>}
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <button className="primary" onClick={run}>
          Run step {steps.length + 1} in browser
        </button>
      </fieldset>
    </details>
  )
}
