import type { Run } from './LabCompute'
import { modelEvidence, revisedModelConclusion, trialLabel } from './modelTrials'
import { AdjustedPlot } from './AdjustedPlot'

const fmt = (v: number) => String(+v.toPrecision(4))

export function ModelInvestigation({ run }: { run: Run }) {
  const binary = run.plan.steps[0].selection.transforms![0] === 'category'
  const axis = binary ? 'Odds ratio' : 'Linear slope'
  const complete = run.state === 'complete'
  const { steps, sequence } = run.plan
  const active = steps[run.results.length]
  return (
    <article>
      <h3>{complete ? 'Revised findings' : 'Testing competing explanations'}</h3>
      <strong>
        {steps[0].labels[0]} by {steps[0].labels[1]} · adjusted for{' '}
        {steps[0].labels.slice(2).join(', ')}
      </strong>
      <p>{revisedModelConclusion(run)}</p>
      {active && (
        <p>
          Next check · {active.cohort} · {trialLabel(active.test ?? 'adjusted', steps[0].labels)}
        </p>
      )}
      {[0, 1].map((k) => {
        const { rows, observations } = modelEvidence(run, k)
        const exposures = rows.filter((r) => r.exposure)
        if (!exposures.length) return null
        const step = steps[k]
        return (
          <section key={k}>
            <h4>
              Cohort {step.cohort} · {step.selection.included} observed pairs ·{' '}
              {step.selection.excluded} excluded
            </h4>
            {step.coding?.map((v, j) =>
              v.length ? (
                <p key={j}>
                  {step.labels[j]} · 0 = {v[0]}, 1 = {v[1]}
                </p>
              ) : null,
            )}
            <AdjustedPlot
              chart={{
                title: 'Exposure estimates',
                axis,
                synthetic: false,
                rows: exposures.map((r) => ({
                  value: r.values[2],
                  label: step.cohort + ' · ' + r.label.slice(0, 19),
                })),
                bounds: exposures.map((r) => r.values.slice(3)),
              }}
            />
            <ul>
              {observations.map((text, i) => (
                <li key={i}>{text}</li>
              ))}
            </ul>
            <div style={{ overflowX: 'auto' }}>
              <table>
                <caption>
                  Independent R verification · {binary ? 'odds ratios' : 'coefficients'}
                </caption>
                <thead>
                  <tr>
                    <th>Model or term</th>
                    <th>Rows</th>
                    <th>Estimate</th>
                    <th>Pointwise 95% interval</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map(({ label, exposure, term, values: [, n, x, l, u] }, i) => (
                    <tr key={i}>
                      <th>
                        {label}
                        {!exposure &&
                          ' · ' + step.labels[1] + (term === 1 ? '²' : ' × ' + step.labels[term])}
                      </th>
                      <td>{n}</td>
                      <td>{fmt(x)}</td>
                      <td>
                        {fmt(l)} to {fmt(u)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p>
              Source SHA-256 <code>{k ? run.plan.comparison?.source : run.plan.source}</code>
            </p>
          </section>
        )
      })}
      {complete && (
        <>
          <h4>Why the investigation stopped</h4>
          <p>
            All eligible checks finished. {steps.at(-1)?.round ?? 0} follow-up rounds ran.{' '}
            {Object.keys(sequence!.candidates)
              .filter((key) => !steps.some((s) => s.test === key))
              .map((key) => trialLabel(key, steps[0].labels) + ' did not meet its trigger. ')}
          </p>
          <p>
            {!sequence!.candidates.crude && 'The same-row crude comparison was unavailable. '}
            {!sequence!.candidates.curve && 'No paired quadratic check was estimable. '}
            {!sequence!.candidates.interaction && 'No paired interaction was estimable. '}
            {sequence!.candidates.curve &&
              sequence!.candidates.interaction &&
              !sequence!.candidates.joint &&
              'A joint curvature and interaction check was unavailable.'}
          </p>
        </>
      )}
      <h4>Methods and limits</h4>
      <p>
        R {run.plan.environment.r_version} checked browser estimates and intervals.{' '}
        {binary
          ? 'Logistic models use Wald intervals. Odds ratios can change with adjustment even without confounding.'
          : 'Linear models use HC3 standard errors and t intervals.'}
        {binary &&
          ' Added terms are exponentiated coefficients. An interaction compares odds ratios.'}{' '}
        The adjusted complete-row model stays primary. Missing outcomes and exposures are excluded.
        Imputation uses predictive mean matching for eligible incomplete adjustments.
      </p>
      <p>
        A change of at least 20% of the larger absolute coefficient{' '}
        {binary ? 'on the log scale ' : ''}prompts individual omissions when possible. This
        threshold guides computation. It does not define scientific importance. Each interaction
        adds one centered product. If a pointwise interval for curvature or an interaction excludes
        the null, Solvio checks interactions with a quadratic exposure term when feasible.
      </p>
      <p>
        These checks reuse the same observations. Intervals do not account for selection or multiple
        testing. Changes cannot establish confounding, causation or the missingness mechanism. A
        difference between cohorts needs a direct contrast. Check units, timing and cohort
        independence.
      </p>
    </article>
  )
}
