import { externalTrajectory, trajectorySites } from './trajectoryIntent.ts'
import { TrajectoryPlot } from './TrajectoryPlot'
import { useContext, useMemo, useState } from 'react'
import { ResultBridge, ResultCard } from './ChatResult'
import { StudyDownloads } from './StudyDownloads'
import { makeRecord, type RunSource } from './chatReplay'
import type { Dataset } from './dataset'
import { useValidationTable } from './ValidationTable'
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
  const [external, enable] = useState(() => !!verified?.external || externalTrajectory(text))
  const [sites, checkSites] = useState(() => !!verified?.site || trajectorySites(text))
  const validation = useValidationTable(
    verified?.external,
    () => confirm(false),
    false,
    undefined,
    sites,
    true,
  )
  const needsValidation = !!plan.investigate && external
  const settings = useMemo(
    () =>
      needsValidation && validation.table?.sha256
        ? {
            ...plan,
            external: validation.table.sha256,
            ...(sites ? { site: validation.site } : {}),
          }
        : plan,
    [plan, needsValidation, validation.table, validation.site, sites],
  )
  const study = useMemo(() => {
    if ((plan.compare && !checked) || (needsValidation && !validation.ready)) return {}
    try {
      return { result: runMixed(table, settings, needsValidation ? validation.table : undefined) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, plan, checked, needsValidation, settings, validation.ready, validation.table])
  const result = study.result
  const source: RunSource = {
    input: table.sha256,
    settings: { kind: 'mixed', plan: settings },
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
      <label>
        Analysis{' '}
        <select
          value={plan.compare ? 'compare' : 'scheduled'}
          disabled={busy}
          onChange={(e) =>
            update({
              ...plan,
              compare: e.target.value === 'compare' ? true : undefined,
              pool: e.target.value === 'compare' ? true : undefined,
              investigate: e.target.value === 'compare' ? true : undefined,
              external: undefined,
              sharedSchedule: undefined,
              delta: null,
            })
          }
        >
          <option value="compare">Compare trajectories at recorded times</option>
          <option value="scheduled">Common schedule and dropout sensitivity</option>
        </select>
      </label>
      <p>
        {plan.compare
          ? plan.investigate
            ? 'Compare linear, quadratic and spline trends. Test predictions on participants held out of each fit and check how missing visits could change the result.'
            : 'Compare linear and quadratic trends with and without participant-specific slopes. Use actual numeric visit times. Scheduling gaps alone cannot establish dropout.'
          : 'Fit a linear trend with a random intercept for each participant. Two groups add a group-by-time interaction. Use one row per participant and scheduled time.'}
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
        {!plan.compare && (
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
        )}
      </div>
      {plan.investigate && (
        <label>
          <input
            type="checkbox"
            disabled={busy}
            checked={!!plan.sharedSchedule}
            onChange={(e) =>
              update({ ...plan, sharedSchedule: e.target.checked ? true : undefined })
            }
          />{' '}
          Everyone was scheduled at every listed time. Count absent rows as missing visits. Leave
          unchecked for irregular visits or individual schedules.
        </label>
      )}
      {plan.investigate && (
        <>
          {!verified?.external && (
            <button
              type="button"
              className="link"
              disabled={busy}
              onClick={() => {
                enable(!external)
                confirm(false)
                validation.clear()
              }}
            >
              {external ? 'Use training data only' : 'Validate on a second cohort'}
            </button>
          )}
          {external && (
            <>
              <p>
                Match the time origin, units and group labels. Use distinct participant IDs across
                cohorts. Only observed validation outcomes inside the training time range are
                scored.
              </p>
              {!verified?.external && (
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => {
                    checkSites(!sites)
                    confirm(false)
                  }}
                >
                  {sites ? 'Use one validation cohort' : 'Investigate differences across sites'}
                </button>
              )}
              {validation.fields}
            </>
          )}
          {plan.pool && (
            <p>
              For missing outcomes within the observed range, compare 20 conditional imputations
              with lower and higher change scenarios.
            </p>
          )}
        </>
      )}
      {plan.compare && (!needsValidation || validation.ready) && (
        <label>
          <input
            type="checkbox"
            disabled={busy}
            checked={checked}
            onChange={(e) => confirm(e.target.checked)}
          />{' '}
          I checked the continuous outcome, participant IDs, actual visit times and group
          assignment.
        </label>
      )}
      {(error || study.error) && <p role="alert">{error || study.error}</p>}
      {plan.pool && study.error?.includes('pool these fits') && (
        <button type="button" className="link" onClick={() => update({ ...plan, pool: undefined })}>
          Review the observed data without pooling
        </button>
      )}
      {result && (
        <>
          {result.figure.kind === 'mixed' && (
            <>
              <p>
                {result.figure.arms.map((a) => a.name + ' · ' + a.n + ' participants').join(' / ')}{' '}
                · {result.figure.times.length} visits from {result.figure.times[0]} to{' '}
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
                I checked the continuous outcome, independent participant IDs, common schedule and
                group assignment.
              </label>
            </>
          )}
          {checked && (
            <>
              <p>
                Calculated in this browser. Saving sends labels, summaries,
                {plan.compare
                  ? ' model equations and scores'
                  : ' cross-products by measurement count'}
                , settings and fingerprints for independent checks. IDs stay here. Small cells can
                reveal individual values. Use public data.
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
              {result.figure.kind === 'trajectory' && 'individuals' in result && (
                <details>
                  <summary>Participant trajectories · local only</summary>
                  <TrajectoryPlot figure={result.figure} individuals={result.individuals} />
                </details>
              )}
              <ResultCard result={{ ...result.snapshot, figure: result.figure }} preview />
            </>
          )}
        </>
      )}
    </section>
  )
}
