import { useState } from 'react'
import type { Run } from './LabCompute'
import { AdjustedPlot } from './AdjustedPlot'
import { modelEvidence, trialLabel, shapeSummary } from './modelTrials'

const fmt = (n: number) => String(+n.toPrecision(4))

export function SingleModelReport({ run }: { run: Run }) {
  const [picked, select] = useState(0)
  const base = run.plan.steps[0]
  const { rows, observations } = modelEvidence(run, 0)
  const shape = shapeSummary(run, rows)
  const estimates = rows.filter((r) => r.exposure)
  const central = run.plan.steps.find((s) => s.test === 'central')?.range
  const binary = base.selection.transforms?.[0] === 'category'
  const neutral = Number(binary)
  const primary = estimates[0].values
  const current = estimates[picked] ?? estimates[0]
  const pending = run.plan.steps[run.results.length]?.test
  const change = estimates.some((r) => (r.values[2] - neutral) * (primary[2] - neutral) < 0)
  const unclear = estimates.some(({ values: v }) => v[3] <= neutral && v[4] >= neutral)
  const measure = binary ? 'Odds ratio' : 'Linear slope'
  return (
    <article>
      <h3>
        {run.state === 'complete'
          ? 'Verified multivariable investigation'
          : 'Interim results · verified steps only'}
      </h3>
      {pending && <p>Pending check · {trialLabel(pending, base.labels)}</p>}
      <p>
        {base.labels[0]} by {base.labels[1]} adjusted for {base.labels.slice(2).join(', ')}.{' '}
        {measure} {fmt(primary[2])} (95% interval {fmt(primary[3])} to {fmt(primary[4])}) on{' '}
        {primary[1]} complete observations.
      </p>
      {base.coding?.map(
        (levels, i) =>
          levels.length > 0 && (
            <p key={i}>
              {base.labels[i]} · 0 = {levels[0]}, 1 = {levels[1]}
            </p>
          ),
      )}
      {estimates.length > 1 && (
        <p>
          <strong>
            {change
              ? 'The estimated direction changes across specifications.'
              : unclear
                ? 'At least one exposure interval includes the null.'
                : 'The verified exposure intervals stay on the same side of the null.'}
          </strong>{' '}
          {estimates[1].key === 'crude' && (
            <>On the same rows, the unadjusted estimate was {fmt(estimates[1].values[2])}. </>
          )}
          The original adjusted model remains primary.
        </p>
      )}
      {shape && <p>{shape}</p>}
      {central && rows.some((r) => r.key === 'central') && (
        <p>
          Python restricted the exposure range to {central.join(' through ')} using the inner 98% of
          complete records, retaining boundary ties. R checked the adjusted fit in this subset.
        </p>
      )}
      {Object.entries(run.plan.single?.skipped ?? {}).map(([key, reason]) => (
        <p key={key}>
          {trialLabel(key, base.labels)} skipped · {reason}
        </p>
      ))}
      {run.plan.oversized?.length && (
        <p>
          Unavailable because the numeric input exceeds 1.8 MB ·{' '}
          {run.plan.oversized.map((k) => trialLabel(k, base.labels)).join(', ')}
        </p>
      )}
      <AdjustedPlot
        chart={{
          title: 'Exposure estimates',
          axis: measure,
          synthetic: false,
          rows: estimates.map((r) => ({ label: r.label, value: r.values[2] })),
          bounds: estimates.map((r) => r.values.slice(3)),
        }}
        select={select}
        picked={picked}
      />
      <p>
        {current.label} · n = {current.values[1]} · {measure} {fmt(current.values[2])} (
        {fmt(current.values[3])} to {fmt(current.values[4])})
      </p>
      {observations.length > 0 && (
        <details>
          <summary>How each check changed the interpretation</summary>
          {observations.map((note, i) => (
            <p key={i}>{note}</p>
          ))}
        </details>
      )}
      <div style={{ overflowX: 'auto' }}>
        <table>
          <thead>
            <tr>
              <th>Check</th>
              <th>Rows</th>
              <th>Estimate</th>
              <th>95% interval</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ term, values: v, label }, i) => (
              <tr key={i}>
                <th scope="row">
                  {label}
                  {term >= 2 && term < 6 && ' · ' + base.labels[term]}
                </th>
                <td>{v[1]}</td>
                <td>{fmt(v[2])}</td>
                <td>
                  {fmt(v[3])} to {fmt(v[4])}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Methods and limitations</summary>
        <p>
          {base.selection.excluded} rows lacked the outcome or exposure. The primary model also
          excluded incomplete adjustments.{' '}
          {run.plan.storage &&
            'The server read this version directly from project storage. Missing adjustments were not imputed. '}{' '}
          R {run.plan.environment.r_version} independently checked the{' '}
          {run.plan.storage ? 'Python' : 'browser'} estimates and intervals.{' '}
          {rows.some((r) => r.key === 'impute') &&
            'The sensitivity check pools 20 imputations of missing adjustments with seed 2417. It assumes the observed variables explain missingness. '}
          {binary
            ? 'Logistic regression uses Wald intervals. Changes in odds ratios after adjustment can reflect noncollapsibility.'
            : 'Linear regression uses HC3 standard errors with t intervals.'}
        </p>
        <p>
          Comparisons assume independent observations. Changes after adjustment can suggest
          sensitivity to model choice but cannot establish confounding or causation. A shift of at
          least 20% of the larger absolute coefficient on the fitted scale triggers eligible
          omissions. Added terms use centered predictors. A pointwise interval excluding the null
          for curvature or interaction can trigger a combined check. These exploratory intervals
          omit selection and multiplicity corrections. Confirm patterns in independent data.
        </p>
      </details>
    </article>
  )
}
