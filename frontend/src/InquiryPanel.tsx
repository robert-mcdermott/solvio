import { useContext, useMemo, useState } from 'react'
import { ResultBridge, ResultCard } from './ChatResult'
import { StudyDownloads } from './StudyDownloads'
import { makeRecord, type RunSource } from './chatReplay'
import { ExplorePlot } from './ExplorePlot'
import { inquiryProfile, investigateTable } from './exploratoryStudy'
import { inquiryPlan, type InquiryPlan } from './exploratoryGoal'
import type { Dataset } from './dataset'
import type { Field } from './dataPlans'
import { privateColumn } from './tableGuide'

export function ExploratoryStudy({
  table,
  fields,
  text,
  verified,
  back,
}: {
  table: Dataset
  fields: Field[]
  text: string
  verified?: InquiryPlan
  back: () => void
}) {
  const save = useContext(ResultBridge)
  const [plan, change] = useState(() => verified ?? inquiryPlan(text, fields))
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const coverage = useMemo(() => {
    try {
      return { profile: inquiryProfile(table, fields) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, fields])
  const study = useMemo(() => {
    if (!coverage.profile || !plan.outcome || !plan.predictor) return
    try {
      return { result: investigateTable(table, plan, fields, coverage.profile) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, fields, plan, coverage])
  const result = study?.result
  const unchanged = verified && plan === verified
  const source: RunSource = {
    input: table.sha256,
    settings: { kind: 'exploratory', plan },
    report: result?.report,
  }
  async function keep() {
    if (!result || !save || busy) return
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
  const choices = fields.filter((f) => f.kind !== 'empty' && !privateColumn(f.label))
  const problem = error || coverage.error || study?.error
  return (
    <section className="task-plan inquiry-panel" aria-label="Investigate this table">
      <div className="task-actions">
        <strong>
          {unchanged ? 'Reproduced investigation' : 'Exploratory investigation'} ·{' '}
          {table.rows.length} rows
        </strong>
        <button type="button" className="link" onClick={back}>
          Back to table
        </button>
      </div>
      {!verified && <p>{text}</p>}
      {coverage.profile && (
        <>
          {!result && !study?.error && (
            <p>Which continuous outcome should I investigate, and what should I compare it with?</p>
          )}
          <div className="task-actions">
            {(['outcome', 'predictor'] as const).map((key) => (
              <label key={key}>
                {key === 'outcome' ? 'Outcome' : 'Predictor or group'}{' '}
                <select
                  value={plan[key]}
                  disabled={busy}
                  onChange={(e) => {
                    fail('')
                    change({
                      ...plan,
                      [key]: e.target.value,
                      method: key === 'predictor' ? 'auto' : plan.method,
                    })
                  }}
                >
                  <option value="">Choose a column</option>
                  {choices
                    .filter((f) => key === 'predictor' || f.kind === 'number')
                    .map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.label}
                      </option>
                    ))}
                </select>
              </label>
            ))}
          </div>
        </>
      )}
      {problem && <p role="alert">{problem}</p>}
      {result ? (
        <>
          <p role="status">
            Profile complete ·{' '}
            {result.figure.method === 'groups'
              ? 'Welch group comparisons'
              : 'Linear and quadratic fits'}{' '}
            ·{' '}
            {result.figure.investigation?.refit
              ? 'Sensitivity checked'
              : 'Sensitivity fit withheld'}
          </p>
          <p>
            Calculated in this browser. Saving shares the profile, labels, estimates, settings and
            fingerprints with this chat. Small groups, ranges and differences between fits can
            reveal individual values. Use public data only.
          </p>
          <div className="task-actions">
            {save && (
              <button type="button" className="primary" disabled={busy} onClick={keep}>
                {busy ? 'Saving…' : 'Save investigation to chat'}
              </button>
            )}
            <StudyDownloads
              snapshot={{ ...result.snapshot, figure: result.figure }}
              source={source}
              preview
            />
          </div>
          <ResultCard
            key={plan.outcome + ':' + plan.predictor}
            result={{ ...result.snapshot, figure: result.figure }}
            preview
          />
        </>
      ) : (
        coverage.profile && <ExplorePlot figure={coverage.profile} />
      )}
    </section>
  )
}
