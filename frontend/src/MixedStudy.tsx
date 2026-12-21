import { useContext, useMemo, useState } from 'react'
import { ResultBridge, ResultCard } from './ChatResult'
import { StudyDownloads } from './StudyDownloads'
import { makeRecord, type RunSource } from './chatReplay'
import type { Dataset } from './dataset'
import { mixedPlan, type MixedPlan, runMixed } from './mixed'

export function MixedStudy({
  table,
  text,
  verified,
  back,
}: {
  table: Dataset
  text: string
  verified?: MixedPlan
  back: () => void
}) {
  const save = useContext(ResultBridge)
  const [plan, change] = useState(() => verified ?? mixedPlan(table, text))
  const [checked, confirm] = useState(!!verified)
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const study = useMemo(() => {
    try {
      return { result: runMixed(table, plan) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, plan])
  const result = study.result
  const source: RunSource = {
    input: table.sha256,
    settings: { kind: 'mixed', plan },
    report: result?.report,
  }
  async function keep() {
    if (!save || !result || busy || !checked) return
    wait(true)
    fail('')
    try {
      await save({ ...result.snapshot, figure: result.figure, run: await makeRecord(source) })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function update(next: MixedPlan) {
    change(next)
    confirm(false)
    fail('')
  }
  return (
    <section className="task-plan inquiry-panel" aria-label="Longitudinal analysis">
      <div className="task-actions">
        <strong>
          {verified === plan ? 'Reproduced mixed model' : 'Repeated measurements'} ·{' '}
          {table.rows.length} rows
        </strong>
        <button type="button" className="link" onClick={back}>
          Back to table
        </button>
      </div>
      <p>
        Fit a linear trend with a random intercept for each participant. Two groups add a
        group-by-time interaction. Use one row per participant and scheduled time.
      </p>
      <div className="task-actions">
        {(['subject', 'time', 'outcome', 'group'] as const).map((key, i) => (
          <label key={key}>
            {['Participant ID', 'Numeric time', 'Continuous outcome', 'Group'][i]}{' '}
            <select
              disabled={busy}
              value={plan[key]}
              onChange={(e) => update({ ...plan, [key]: Number(e.target.value) })}
            >
              <option value="-1">{key === 'group' ? 'No grouping' : 'Choose a column'}</option>
              {table.columns.map((name, j) => (
                <option key={j} value={j}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ))}
        {(['timeUnit', 'outcomeUnit'] as const).map((key) => (
          <label key={key}>
            {key === 'timeUnit' ? 'Time unit' : 'Outcome unit'}{' '}
            <input
              maxLength={24}
              placeholder="Optional"
              disabled={busy}
              value={plan[key] ?? ''}
              onChange={(e) => update({ ...plan, [key]: e.target.value })}
            />
          </label>
        ))}
        <label>
          Missing final outcome shift (±){' '}
          <input
            type="number"
            step="any"
            min="0"
            placeholder="1 residual SD"
            disabled={busy}
            value={plan.delta ?? ''}
            onChange={(e) =>
              update({ ...plan, delta: e.target.value === '' ? null : e.target.valueAsNumber })
            }
          />
        </label>
      </div>
      {(error || study.error) && <p role="alert">{error || study.error}</p>}
      {result && (
        <>
          <p>
            {result.figure.arms.map((a) => a.name + ' · ' + a.n + ' participants').join(' / ')} ·{' '}
            {result.figure.times.length} visits from {result.figure.times[0]} to{' '}
            {result.figure.times.at(-1)}. Absent rows count as missing measurements. The default
            sensitivity shift is one residual standard deviation.
          </p>
          <label>
            <input
              type="checkbox"
              checked={checked}
              disabled={busy}
              onChange={(e) => confirm(e.target.checked)}
            />{' '}
            I checked the continuous outcome, independent participant IDs, common schedule and group
            assignment.
          </label>
          {checked && (
            <>
              <p>
                Calculated in this browser. Saving sends labels, group and visit summaries,
                cross-products by measurement count, settings and fingerprints for independent
                checks. IDs stay here. Small cells can reveal individual values. Use public data.
              </p>
              <div className="task-actions">
                {save && (
                  <button type="button" className="primary" disabled={busy} onClick={keep}>
                    {busy ? 'Verifying…' : 'Verify and save to chat'}
                  </button>
                )}
                <StudyDownloads
                  snapshot={{ ...result.snapshot, figure: result.figure }}
                  source={source}
                  preview
                />
              </div>
              <ResultCard result={{ ...result.snapshot, figure: result.figure }} preview />
            </>
          )}
        </>
      )}
    </section>
  )
}
