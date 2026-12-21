import { LocalSiteKey, useValidationTable } from './ValidationTable'
import { useMemo, useState, useEffect, useRef } from 'react'
import { BringToChat, ResultCard } from './ChatResult'
import { PairPlot } from './ChatFigureView'
import { StudyDownloads } from './StudyDownloads'
import type { Dataset } from './dataset'
import { id } from './dataPlans'
import type { profile } from './descriptive'
import { runRegression } from './regression'
import { chooseMissingMethod } from './pooledRegression'
import { autoMissingGoal, poolingGoal } from './regressionPlan'
import {
  eventFor,
  siteGoal,
  strategyGoal,
  validationGoal,
  transportGoal,
  maxAdjust,
  candidateReason,
  investigationDraft,
  regressionFields,
  regressionInput,
  unsupportedRegression,
  unmatchedAdjustments,
  type RegressionPlan,
} from './regressionPlan'

export function RegressionStudy({
  table,
  columns,
  question,
  verified,
  back,
  exit,
}: {
  table: Dataset
  columns: ReturnType<typeof profile>
  question: string
  verified?: RegressionPlan
  back: () => void
  exit: () => void
}) {
  const [draft, setPlan] = useState(() => verified ?? investigationDraft(question, columns))
  const decision = useMemo(() => {
    if (verified || !autoMissingGoal(question) || !poolingGoal(question)) return
    try {
      return chooseMissingMethod(table, regressionInput(table, draft, columns), draft.event)
    } catch {
      // The regular input preview displays the exact problem until the user corrects the roles.
      return
    }
  }, [verified, question, table, draft, columns])
  const plan = useMemo(
    () => (decision ? { ...draft, pool: decision.pool } : draft),
    [decision, draft],
  )
  const [running, run] = useState(!!verified)
  const [accepted, accept] = useState(false)
  const [point, pick] = useState(0)
  const top = useRef<HTMLElement>(null)
  useEffect(() => {
    top.current?.scrollIntoView({ block: 'start' })
    pick(0)
  }, [running])
  const fields = regressionFields(columns)
  const outcome = fields.find((c) => id(c.index) === plan.outcome)
  const binary = outcome?.distinct === 2
  const external = !verified && validationGoal(question)
  const transport = external && transportGoal(question)
  const sites = external && siteGoal(question)
  const validation = useValidationTable(undefined, () => run(false), transport, undefined, sites)
  const limitation = unsupportedRegression(question, plan.patterns, external)
  const conflict = !outcome
    ? ''
    : !binary && /\b(?:logistic|odds|binary outcome)\b/i.test(question)
      ? 'Select a two-level outcome to estimate odds ratios.'
      : binary && /\b(?:linear regression|ols|least squares)\b/i.test(question)
        ? 'Select a continuous outcome for linear regression.'
        : ''
  const unmatched = unmatchedAdjustments(question, columns, plan)
  function revise(next: RegressionPlan) {
    run(false)
    accept(false)
    setPlan(next)
  }
  const view = useMemo(() => {
    if (limitation || conflict) return { error: limitation || conflict }
    try {
      if (!running) {
        const { selected, n, values } = regressionInput(table, plan, columns)
        return { selected, n, events: values[0].filter((v) => v === 1).length }
      }
      const settings = external
        ? {
            ...plan,
            external: validation.table?.sha256 ?? undefined,
            ...(sites ? { site: validation.site } : {}),
            ...(transport
              ? {
                  predictive: true as const,
                  selectFill: true as const,
                  strategies: true as const,
                  transport: validation.test?.sha256 ?? undefined,
                }
              : {}),
          }
        : plan
      if (transport && !settings.transport) throw Error('Choose a test cohort.')
      if (external && !settings.external) throw Error('Choose a validation table.')
      const { report, snapshot, figure, pairs } = runRegression(
        table,
        settings,
        validation.table,
        validation.test,
      )
      return {
        result: { ...snapshot, figure },
        pairs,
        source: {
          input: table.sha256,
          settings: { kind: 'regression' as const, plan: settings },
          report,
        },
      }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [
    table,
    plan,
    columns,
    running,
    limitation,
    conflict,
    external,
    transport,
    sites,
    validation.site,
    validation.table,
    validation.test,
  ])
  function choose(key: 'outcome' | 'exposure', label: string) {
    return (
      <label>
        {label}
        <select
          aria-label={label}
          value={plan[key]}
          onChange={(e) => {
            const value = e.target.value
            const adjust = plan.adjust.filter((c) => c !== value)
            revise(
              key === 'outcome'
                ? {
                    ...(plan.pool ? { pool: true } : {}),
                    ...(plan.investigation
                      ? { investigation: true, patterns: plan.patterns, refine: plan.refine }
                      : {}),
                    outcome: value,
                    exposure: plan.exposure,
                    adjust,
                    ...eventFor(fields.find((c) => id(c.index) === value)),
                  }
                : { ...plan, exposure: value, adjust },
            )
          }}
        >
          <option value="">Choose a column</option>
          {fields.map((c) => (
            <option key={c.index} value={id(c.index)}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
    )
  }
  return (
    <section ref={top} className="data-analysis analysis-start" aria-label="Regression analysis">
      <div className="analysis-actions">
        <button className="link" onClick={exit}>
          Close analysis
        </button>
        <small>
          {external ? 'Training · ' + table.name : 'In this browser'} · {table.rows.length} rows
        </small>
      </div>
      <h2>{question}</h2>
      {(!running || (external && view.error)) && !limitation && (
        <>
          <p>
            {!outcome
              ? 'Choose an outcome to select a model.'
              : binary
                ? 'The outcome has two levels. I’ll use logistic regression to estimate event odds. Check the event and reference levels.'
                : 'The outcome has more than two numeric values. If it is continuous, I’ll use linear regression. Check the direction and adjustment set.'}
          </p>
          <div className="analysis-options">
            {choose(
              'outcome',
              binary ? 'Binary outcome' : outcome ? 'Continuous outcome' : 'Outcome',
            )}
            {binary && (
              <label>
                Event level
                <select
                  aria-label="Event level"
                  value={plan.event ?? ''}
                  onChange={(e) =>
                    revise({
                      ...plan,
                      event: e.target.value === '' ? undefined : e.target.value === '0' ? 0 : 1,
                    })
                  }
                >
                  <option value="">Select event</option>
                  {outcome.examples.map((v, i) => (
                    <option key={i} value={i}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {choose('exposure', 'Primary predictor')}
          </div>
          <h3>{plan.investigation ? 'Check potential confounders' : 'Adjust for'}</h3>
          {plan.investigation && (
            <>
              <p>
                Suggestions use column names and types. Choose up to four factors measured before
                exposure that could affect both the predictor and outcome. Avoid mediators and
                colliders.
              </p>
              <ul>
                {fields
                  .filter(
                    (c) =>
                      candidateReason(c) && ![plan.outcome, plan.exposure].includes(id(c.index)),
                  )
                  .map((c) => (
                    <li key={c.index}>
                      {c.name} · {candidateReason(c)} · {c.missing} missing
                    </li>
                  ))}
              </ul>
              <p>
                Numeric columns with more than two values enter as continuous. Leave out category
                codes with more than two levels.
              </p>
            </>
          )}
          {!plan.investigation && (
            <p>
              Select up to four variables using your study design. A variable measured after the
              exposure may distort the comparison.
            </p>
          )}
          <div className="analysis-actions">
            {fields
              .filter((c) => ![plan.outcome, plan.exposure].includes(id(c.index)))
              .map((c) => {
                const key = id(c.index),
                  active = plan.adjust.includes(key)
                return (
                  <button
                    className={active ? 'primary' : 'subtle'}
                    type="button"
                    key={key}
                    aria-pressed={active}
                    disabled={!active && plan.adjust.length >= maxAdjust}
                    onClick={() =>
                      revise({
                        ...plan,
                        adjust: active
                          ? plan.adjust.filter((k) => k !== key)
                          : [...plan.adjust, key],
                      })
                    }
                  >
                    {c.name}
                  </button>
                )
              })}
          </div>
          {unmatched && (
            <div className="notice">
              <p>
                Check the adjustment list. I couldn’t match “{unmatched}” to a selected variable.
                Choose the appropriate column above or review the reduced model.
              </p>
              {view.selected && (
                <label>
                  <input
                    type="checkbox"
                    checked={accepted}
                    onChange={(e) => accept(e.target.checked)}
                  />
                  Use only the selected adjustments
                </label>
              )}
            </div>
          )}
          {view.selected && (
            <>
              <p>
                <strong>
                  {view.n} of {table.rows.length} complete rows
                </strong>{' '}
                · {binary && view.events + ' events · '}
                {plan.adjust.length
                  ? 'Adjusting for ' +
                    view.selected
                      .slice(2)
                      .map((c) => c.name)
                      .join(', ')
                  : 'Unadjusted'}
                . Blanks, NA, N/A and NULL count as missing.
              </p>
              {decision && <p>{decision.reason}</p>}
              {view.selected.map(
                (c) =>
                  c.levels && (
                    <p key={c.index}>
                      {c.name} · {c.levels[1]} versus {c.levels[0]} (reference)
                    </p>
                  ),
              )}
              <p>
                Each row must be independent.{' '}
                {plan.pool
                  ? 'I’ll fit and pool 20 models. Missing continuous predictors must have nested gaps. Each imputation model uses the observed outcome. Predictive mean matching draws each value from five similar observed records. Rows without an outcome are excluded.'
                  : binary
                    ? 'Numeric predictors enter linearly on the log-odds scale. I’ll check sparse outcomes, influence and predictor overlap.'
                    : 'Numeric predictors enter linearly. I’ll check influence, variance inflation, robust uncertainty and the effect of omitting each adjustment.'}
              </p>
              {plan.patterns && (
                <p>
                  <strong>Exploratory checks</strong> ·{' '}
                  {plan.patterns !== 'interactions' && 'Quadratic term for the primary predictor. '}
                  {plan.patterns !== 'curvature' &&
                    'Test the primary predictor separately with each adjustment (' +
                      view.selected
                        .slice(2)
                        .map((c) => c.name)
                        .join(', ') +
                      '). Two-level fields define subgroups. Continuous fields stay continuous. '}
                  I’ll correct for multiple tests and check sensitivity to the most influential
                  observation.{' '}
                  {plan.refine &&
                    'I’ll also fit the terms together and compare predictions on five held-out folds. '}
                  Confirm these roles match your question.
                </p>
              )}
              {external && validation.fields}
              <button
                className="primary"
                disabled={(!!unmatched && !accepted) || (external && !validation.ready)}
                onClick={() => run(true)}
              >
                {plan.pool
                  ? 'Fit and pool 20 models'
                  : transport && strategyGoal(question)
                    ? 'Compare models on independent data'
                    : sites && transport
                      ? 'Test recalibration across sites'
                      : sites
                        ? 'Compare sites'
                        : transport
                          ? 'Recalibrate and test model'
                          : external
                            ? 'Train and validate model'
                            : plan.investigation
                              ? 'Confirm design and compare models'
                              : 'Confirm independent rows and fit model'}
              </button>
            </>
          )}
        </>
      )}
      {view.error && <p role="alert">{view.error}</p>}
      {external && running && view.error && validation.fields}
      {view.result && (
        <>
          <p role="status">
            {plan.pool
              ? 'All 20 models checked and pooled in this browser.'
              : 'Fitted values and residual scores checked in this browser.'}
          </p>
          <LocalSiteKey table={validation.test ?? validation.table} site={validation.site} />
          <ResultCard result={view.result} preview key={JSON.stringify(plan)} />
          <StudyDownloads snapshot={view.result} source={view.source} />
          {!plan.pool && (
            <details>
              <summary>
                {external && 'Training · '}Residuals versus fitted values · stays in this browser
              </summary>
              <p>
                {binary
                  ? 'The two bands correspond to events and non-events. Large Pearson residuals identify outcomes that were unlikely under the fitted model.'
                  : 'Look for curvature or changing spread around zero. These can indicate an inadequate linear fit or unequal variance.'}
              </p>
              <PairPlot
                figure={{
                  kind: 'scatter',
                  x: binary ? 'Fitted probability' : 'Fitted value',
                  y: binary ? 'Pearson residual' : 'Residual',
                  pairs: view.pairs,
                }}
                index={point}
                select={pick}
                synthetic={view.result.chart.synthetic}
              />
              <p>
                Fitted {+view.pairs[point][0].toPrecision(6)} · residual{' '}
                {+view.pairs[point][1].toPrecision(6)}
              </p>
            </details>
          )}
          <BringToChat
            build={() => view.result}
            plot={() => view.result.figure}
            source={() => view.source}
          />
        </>
      )}
      <div className="analysis-actions">
        {running && !(external && view.error) && (
          <button className="subtle" onClick={() => run(false)}>
            {external ? 'Review design and files' : 'Revise model'}
          </button>
        )}
        <button className="link" onClick={back}>
          Other analyses
        </button>
      </div>
    </section>
  )
}
