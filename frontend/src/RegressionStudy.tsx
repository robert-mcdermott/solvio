import { useMemo, useState, useEffect, useRef } from 'react'
import { BringToChat, ResultCard } from './ChatResult'
import { PairPlot } from './ChatFigureView'
import { StudyDownloads } from './StudyDownloads'
import type { Dataset } from './dataset'
import { id } from './dataPlans'
import type { profile } from './descriptive'
import { runRegression } from './regression'
import {
  maxAdjust,
  regressionDraft,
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
  const [plan, setPlan] = useState(() => verified ?? regressionDraft(question, columns))
  const [running, run] = useState(!!verified)
  const [accepted, accept] = useState(false)
  const [point, pick] = useState(0)
  const top = useRef<HTMLElement>(null)
  useEffect(() => {
    top.current?.scrollIntoView({ block: 'start' })
    pick(0)
  }, [running])
  const fields = regressionFields(columns)
  const limitation = unsupportedRegression(question)
  const unmatched = unmatchedAdjustments(question, columns, plan)
  function revise(next: RegressionPlan) {
    accept(false)
    setPlan(next)
  }
  const view = useMemo(() => {
    if (limitation) return { error: limitation }
    try {
      if (!running) {
        const { selected, n } = regressionInput(table, plan, columns)
        return { selected, n }
      }
      const { report, snapshot, figure, pairs } = runRegression(table, plan)
      return {
        result: { ...snapshot, figure },
        pairs,
        source: { input: table.sha256, settings: { kind: 'regression' as const, plan }, report },
      }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, plan, columns, running, limitation])
  function choose(key: 'outcome' | 'exposure', label: string) {
    return (
      <label>
        {label}
        <select
          aria-label={label}
          value={plan[key]}
          onChange={(e) => {
            const value = e.target.value
            revise({ ...plan, [key]: value, adjust: plan.adjust.filter((c) => c !== value) })
          }}
        >
          <option value="">Choose a column</option>
          {fields
            .filter((c) => key !== 'outcome' || c.distinct > 2)
            .map((c) => (
              <option key={c.index} value={id(c.index)}>
                {c.name}
              </option>
            ))}
        </select>
      </label>
    )
  }
  return (
    <section ref={top} className="data-analysis analysis-start" aria-label="Adjusted regression">
      <div className="analysis-actions">
        <button className="link" onClick={exit}>
          Close analysis
        </button>
        <small>In this browser · {table.rows.length} rows</small>
      </div>
      <h2>{question}</h2>
      {!running && !limitation && (
        <>
          <p>
            I’ll fit a linear regression and compare the primary estimate with and without adjustment on
            the same rows. Check the outcome, direction and adjustment set before running.
          </p>
          <div className="analysis-options">
            {choose('outcome', 'Continuous outcome')}
            {choose('exposure', 'Primary predictor')}
          </div>
          <h3>Adjust for</h3>
          <p>
            Select up to four variables using your study design. A variable measured after the exposure
            may distort the comparison.
          </p>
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
                        adjust: active ? plan.adjust.filter((k) => k !== key) : [...plan.adjust, key],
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
                Check the adjustment list. I couldn’t match “{unmatched}” to a selected variable. Choose
                the appropriate column above or review the reduced model.
              </p>
              {view.selected && (
                <label>
                  <input type="checkbox" checked={accepted} onChange={(e) => accept(e.target.checked)} />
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
                ·{' '}
                {view.selected
                  .slice(2)
                  .map((c) => c.name)
                  .join(', ')}{' '}
                included for adjustment. Blanks, NA, N/A and NULL count as missing.
              </p>
              {view.selected.map(
                (c) =>
                  c.levels && (
                    <p key={c.index}>
                      {c.name} · {c.levels[1]} versus {c.levels[0]} (reference)
                    </p>
                  ),
              )}
              <p>
                Each row must be independent. Numeric predictors enter linearly. I’ll check influence,
                variance inflation, robust uncertainty and the effect of omitting each adjustment.
              </p>
              <button className="primary" disabled={!!unmatched && !accepted} onClick={() => run(true)}>
                Confirm independent rows and fit model
              </button>
            </>
          )}
        </>
      )}
      {view.error && <p role="alert">{view.error}</p>}
      {view.result && (
        <>
          <ResultCard result={view.result} preview />
          <StudyDownloads snapshot={view.result} source={view.source} />
          <details>
            <summary>Residuals versus fitted values · stays in this browser</summary>
            <p>
              Look for curvature or changing spread around zero. These can indicate an inadequate linear
              fit or unequal variance.
            </p>
            <PairPlot
              figure={{ kind: 'scatter', x: 'Fitted value', y: 'Residual', pairs: view.pairs }}
              index={point}
              select={pick}
              synthetic={view.result.chart.synthetic}
            />
            <p>
              Fitted {+view.pairs[point][0].toPrecision(6)} · residual{' '}
              {+view.pairs[point][1].toPrecision(6)}
            </p>
          </details>
          <BringToChat
            build={() => view.result}
            plot={() => view.result.figure}
            source={() => view.source}
          />
        </>
      )}
      <div className="analysis-actions">
        {running && (
          <button className="subtle" onClick={() => run(false)}>
            Revise model
          </button>
        )}
        <button className="link" onClick={back}>
          Other analyses
        </button>
      </div>
    </section>
  )
}
