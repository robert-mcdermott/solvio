import { useState } from 'react'
import { download } from './api'
import { BringToChat } from './ChatResult'
import { CohortChart } from './CohortChart'
import {
  cohortExample,
  cohortPoint,
  cohortReview,
  cohortSummary,
  exampleCohortPlan,
  isCohortExample,
  type CohortPlan,
  type CohortFigure,
} from './cohort'
import type { Dataset } from './dataset'

export function CohortPanel({
  table,
  question,
  replay,
  back,
  exit,
}: {
  table: Dataset
  question: string
  replay?: { plan: CohortPlan; report: CohortFigure }
  back: () => void
  exit: () => void
}) {
  const synthetic = isCohortExample(table)
  const [plan, set] = useState<CohortPlan>(
    () =>
      replay?.plan ??
      (synthetic
        ? exampleCohortPlan
        : {
            id: table.columns.findIndex((n) =>
              /^(?:(?:participant|subject|patient)[ _-]?)?id$/i.test(n),
            ),
            by: null,
            split: 'availability',
            numeric: [],
            categories: [],
            visits: [],
            missing: 'blank',
          }),
  )
  const [result, show] = useState(replay?.report)
  const [error, fail] = useState('')
  const [index, select] = useState(0)
  const point = result && cohortPoint(result, index)
  function patch(fields: Partial<CohortPlan>) {
    fail('')
    set({ ...plan, ...fields })
  }
  function run() {
    try {
      const report = cohortReview(table, plan)
      select(0)
      show(report)
    } catch (e) {
      fail((e as Error).message)
    }
  }
  const options = table.columns.map((name, i) => (
    <option key={i} value={i}>
      {name}
    </option>
  ))
  const roles = ['numeric', 'categories', 'visits'] as const
  type Role = (typeof roles)[number]
  function move(i: number, role: Role | '') {
    const next = { ...plan }
    for (const r of roles) next[r] = plan[r].filter((c) => c !== i)
    if (role) next[role].push(i)
    if (plan.by === i && role && !(role === 'visits' && plan.split === 'availability'))
      next.by = null
    patch(next)
  }
  const hasBaseline = !!(plan.numeric.length + plan.categories.length)
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={back}>
          Back to table
        </button>
        <span>Browser analysis · Save results before leaving</span>
        <button className="link" onClick={exit}>
          Back to chat
        </button>
      </div>
      <div className="transcript" key={result ? 'review' : 'plan'}>
        <div className="line-length dataset-body data-analysis cohort-panel">
          <div className="cohort-meta">
            <span>
              {synthetic ? 'Synthetic cohort' : table.name} · {table.rows.length} rows
            </span>
            {synthetic && (
              <button
                className="link"
                onClick={() => download('synthetic-cohort.csv', cohortExample, 'text/csv')}
              >
                Download sample
              </button>
            )}
          </div>
          <h2>Cohort review</h2>
          {question && <p>{question}</p>}
          {result ? (
            <>
              <button className="link" onClick={() => show(undefined)}>
                Edit columns and groups
              </button>
              <CohortChart data={result} index={index} select={select} />
              {point && (
                <p role="status" className="cohort-point">
                  <b>{point.label}</b> · {point.detail}
                </p>
              )}
              <BringToChat
                build={() => cohortSummary(result, synthetic)}
                plot={() => result}
                source={() => ({
                  settings: { kind: 'cohort', plan: hasBaseline ? plan : { ...plan, by: null } },
                  input: table.sha256,
                  report: result,
                })}
              />
            </>
          ) : (
            <>
              <p>
                Use one row per participant. Compare baseline characteristics, review missing scores
                across visits, or do both. Select only visits expected for the entire cohort.
              </p>
              <div className="cohort-fields">
                <label>
                  Participant ID
                  <select
                    value={plan.id}
                    onChange={(e) => {
                      const id = Number(e.target.value)
                      patch({
                        id,
                        by: plan.by === id ? null : plan.by,
                        numeric: plan.numeric.filter((i) => i !== id),
                        categories: plan.categories.filter((i) => i !== id),
                        visits: plan.visits.filter((i) => i !== id),
                      })
                    }}
                  >
                    <option value={-1}>Choose a unique ID</option>
                    {options}
                  </select>
                </label>
                <label>
                  Missing values
                  <select
                    value={plan.missing}
                    onChange={(e) => patch({ missing: e.target.value as CohortPlan['missing'] })}
                  >
                    <option value="blank">Blanks only</option>
                    <option value="common">Blanks, NA, N/A and NULL</option>
                  </select>
                </label>
              </div>
              <h3>Columns</h3>
              <p>
                Choose up to eight baseline variables and eight numeric visits. Use the same outcome
                and units across visits. Keep ID and free-text fields out of the analysis.
              </p>
              <div className="cohort-mapping">
                {table.columns.map((name, i) =>
                  i === plan.id ? null : (
                    <label key={i}>
                      {name}
                      <select
                        value={roles.find((r) => plan[r].includes(i)) ?? ''}
                        onChange={(e) => move(i, e.target.value as Role | '')}
                      >
                        <option value="">Unused</option>
                        <option value="numeric">Baseline · numeric</option>
                        <option value="categories">Baseline · categorical</option>
                        <option value="visits">Visit measurement</option>
                      </select>
                    </label>
                  ),
                )}
              </div>
              {!!plan.visits.length && (
                <>
                  <h3>Visit order</h3>
                  <div className="visit-order">
                    {plan.visits.map((v, i) => (
                      <span key={v}>
                        {i + 1}. {table.columns[v]}
                        {i > 0 && (
                          <button
                            className="link"
                            aria-label={'Move ' + table.columns[v] + ' earlier'}
                            onClick={() => {
                              const visits = plan.visits.slice()
                              visits.splice(i, 1)
                              visits.splice(i - 1, 0, v)
                              patch({ visits })
                            }}
                          >
                            ← Earlier
                          </button>
                        )}
                      </span>
                    ))}
                  </div>
                </>
              )}
              {hasBaseline && (
                <>
                  <h3>Comparison groups</h3>
                  <div className="cohort-fields">
                    <label>
                      Group definition
                      <select
                        value={plan.split}
                        onChange={(e) =>
                          patch({ split: e.target.value as CohortPlan['split'], by: null })
                        }
                      >
                        <option value="availability">Recorded vs missing</option>
                        <option value="levels">Two group labels</option>
                      </select>
                    </label>
                    <label>
                      {plan.split === 'availability' ? 'Follow-up measurement' : 'Group column'}
                      <select
                        value={plan.by ?? -1}
                        onChange={(e) =>
                          patch({ by: e.target.value === '-1' ? null : Number(e.target.value) })
                        }
                      >
                        <option value={-1}>Choose column</option>
                        {options.filter(
                          (_, i) =>
                            i !== plan.id &&
                            !plan.numeric.includes(i) &&
                            !plan.categories.includes(i) &&
                            (plan.split === 'availability' || !plan.visits.includes(i)),
                        )}
                      </select>
                    </label>
                  </div>
                  <small>
                    {plan.split === 'availability'
                      ? 'Use a numeric follow-up column. Zero counts as recorded.'
                      : 'Use two complete labels. The first label in the table is the reference group.'}
                  </small>
                </>
              )}
              {error && (
                <p className="notice" role="alert">
                  {error}
                </p>
              )}
              <div className="analysis-actions">
                <span>Runs locally without a model call.</span>
                <button className="primary" onClick={run}>
                  Run cohort review
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
