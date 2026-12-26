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
          {run.plan.predictions && (
            <Predictions forecast={run.plan.predictions} locked={!!run.plan.heldout} />
          )}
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

type Prediction = {
  test: 'adjusted' | 'curve' | 'interaction' | 'crude'
  term: number
  sign: number
  estimates: number[]
}
export type Finding = Prediction & { joint?: number[]; observed: number[]; status: string }
export type Forecast = {
  evidence: [string, string, number[][]][]
  sources: string[]
  labels: string[]
  binary: boolean
  hypotheses: Prediction[]
}

function description(p: Prediction, forecast: Forecast) {
  const name =
    p.test === 'adjusted'
      ? 'Adjusted association'
      : p.test === 'crude'
        ? 'Unadjusted association in the opposite direction'
        : p.test === 'curve'
          ? 'Quadratic coefficient'
          : 'Interaction with ' + forecast.labels[p.term]
  return name + ' ' + (p.sign > 0 ? 'above' : 'below') + ' ' + Number(forecast.binary)
}

export function Predictions({ forecast, locked }: { forecast: Forecast; locked?: boolean }) {
  return (
    <section>
      <h4>Predictions for a fresh cohort</h4>
      {!forecast.hypotheses.length ? (
        <p>No shared pattern met the prediction criteria. Keep these findings exploratory.</p>
      ) : (
        <>
          <ul>
            {forecast.hypotheses.map((p) => (
              <li key={p.test}>
                {description(p, forecast)} · A {fmt(p.estimates[0])} · B {fmt(p.estimates[1])}
              </li>
            ))}
          </ul>
          <p>
            {forecast.binary ? 'Estimates are exponentiated. ' : ''}Both adjusted or added-term
            intervals must exclude the null on the same side. Opposite crude estimates suggest a
            reversal to check. Curvature takes priority over an interaction, which must persist with
            curvature included.
          </p>
          {locked ? (
            <p>
              The first test file is locked to these predictions. Verify units, timing and
              participant independence.
            </p>
          ) : (
            <p>
              Ask “Test these hypotheses in @project/file.csv” using a fresh project file with
              matching columns and units. The first file stays linked even if you cancel the run.
            </p>
          )}
        </>
      )}
    </section>
  )
}

export function ForecastFigure({ finding, protocol }: { finding: Finding; protocol: Forecast }) {
  const estimates = ['A', 'B'].map((c) =>
    protocol.evidence
      .find(([cohort, test]) => c === cohort && test === finding.test)![2]
      .find((row) => row[0] === finding.term)!,
  )
  estimates.push(finding.observed)
  if (finding.joint) estimates.push(finding.joint)
  const names = ['A · Discovery', 'B · Discovery', 'C · Held out', 'C · With curvature']
  return (
    <AdjustedPlot
      chart={{
        title: description(finding, protocol),
        axis: protocol.binary ? 'Odds ratio' : finding.term === 0 ? 'Linear slope' : 'Coefficient',
        synthetic: false,
        rows: estimates.map((r, i) => ({ label: names[i], value: r[2] })),
        bounds: estimates.map((r) => r.slice(3)),
      }}
    />
  )
}

export function ValidationReport({ run }: { run: Run }) {
  const { protocol, findings, digest } = run.plan.validation!
  const [outcome, exposure, ...adjust] = protocol.labels
  if (!findings) return null
  return (
    <article>
      <h3>Independent cohort test</h3>
      <strong>
        {outcome} by {exposure} · adjusted for {adjust.join(', ')}
      </strong>
      <p>
        {findings.filter((p) => p.status === 'Recurred').length} of {findings.length} predictions
        recurred in C. {run.results[0].output.series[0][1]} complete observations in {run.name} v
        {run.version}.
      </p>
      {findings.map((p) => (
        <section key={p.test}>
          <h4>
            {p.status} · {description(p, protocol)}
          </h4>
          <p>
            A {fmt(p.estimates[0])} · B {fmt(p.estimates[1])} · C {fmt(p.observed[2])} (95% interval{' '}
            {fmt(p.observed[3])} to {fmt(p.observed[4])})
          </p>
          <ForecastFigure finding={p} protocol={protocol} />
          {p.joint && (
            <p>
              With curvature included · {fmt(p.joint[2])} (95% interval {fmt(p.joint[3])} to{' '}
              {fmt(p.joint[4])}). Both specifications must resolve the same direction.
            </p>
          )}
          {p.status === 'Inconclusive' && (
            <p>
              The required intervals did not resolve a consistent direction. This does not establish
              absence of an association.
            </p>
          )}
          {p.test === 'crude' && (
            <p>
              A reversal requires both the adjusted and unadjusted estimates to clear the null in
              the predicted directions on identical rows.
            </p>
          )}
        </section>
      ))}
      <p>
        The browser and R independently fitted{' '}
        {protocol.binary
          ? 'logistic models with Wald intervals on the odds ratio scale'
          : 'linear models with HC3 standard errors and t intervals'}
        . Each additional term was tested separately with the original adjustments. Missing values
        were excluded. The pointwise intervals do not correct for multiple tests.
      </p>
      <p>
        These are directional checks. Confirm participant independence, timing and measurement
        compatibility before generalizing. A new file alone cannot establish these. The tests cannot
        prove causation or equivalent effect sizes.
      </p>
      <p>
        Ask “Compare these hypotheses with published evidence” to investigate competing explanations
        in PubMed using public methods terms. To compare the primary adjusted estimate, ask “Compare
        cohort C with published studies on [exposure] and [outcome]” using two public terms.
      </p>
      <details>
        <summary>Locked prediction record</summary>
        <Predictions forecast={protocol} locked />
        <p>
          Protocol SHA-256 <code>{digest}</code>
        </p>
        {[...protocol.sources, run.plan.source].map((s, i) => (
          <p key={s}>
            {'ABC'[i]} SHA-256 <code>{s}</code>
          </p>
        ))}
      </details>
    </article>
  )
}
