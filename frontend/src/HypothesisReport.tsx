import type { Run } from './LabCompute'
import {
  competingPredictions,
  cohortExperiment,
  experimentEffects,
  evidence,
  probes,
  stops,
  tests,
} from './experiment'

const fmt = (v: number) => String(+v.toPrecision(4))

export function HypothesisReport({ run }: { run: Run }) {
  const { rounds, steps, experiment, iteration } = run.plan
  if (!rounds?.length || !iteration || !experiment) return null
  const last = rounds[rounds.length - 1]
  const parents = steps.flatMap((s, i) => (s.round === 1 ? [s.parent!] : []))
  const complete = run.state === 'complete'
  return (
    <section>
      <h4>Competing explanations · {experiment.model}</h4>
      {parents.length > 0 && <p>Each check starts with the original observations.</p>}
      {parents.map((k) => {
        const step = steps[k],
          { checked, findings } = evidence(run, k)
        if (!checked.length) return <p key={k}>{competingPredictions(run, k)}</p>
        return (
          <div key={k}>
            <strong>
              {step.cohort && 'Cohort ' + step.cohort + ' · '}
              {step.labels.join(' by ')}
            </strong>
            <p>{competingPredictions(run, k)}</p>
            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <th>Estimate</th>
                    <th>Original</th>
                    {checked.map((v) => (
                      <th key={v.test}>{tests[v.test]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {findings.map((v, i) => (
                    <tr key={i}>
                      <th>{v.name}</th>
                      <td>{fmt(v.original)}</td>
                      {v.estimates.map((x, j) => (
                        <td key={j}>{fmt(x)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {findings.map((v, i) => (
              <p key={i}>
                <strong>{v.name}.</strong> {v.conclusion}
              </p>
            ))}
          </div>
        )
      })}
      <ol>
        {rounds.map((r, i) => {
          if (!r.choice) return null
          const option = r.options[r.choice - 1]
          const indices = steps.flatMap((s, j) => (s.round === i + 1 ? [j] : []))
          const done = indices.length > 0 && indices.every((j) => run.results[j])
          const checks = done ? indices.flatMap((j) => experimentEffects(run, j)) : []
          return (
            <li key={i}>
              <strong>{probes[option.test]}</strong> {tests[option.test]}.{' '}
              {done
                ? checks.some((c) => c.verdict === 'Direction reverses')
                  ? 'At least one direction reversed.'
                  : checks.some((c) => c.verdict.includes('near zero'))
                    ? 'Near-zero estimates leave direction unresolved.'
                    : 'All directions held.'
                : 'Awaiting verification.'}{' '}
              {done && cohortExperiment(run, i + 1)}
            </li>
          )
        })}
      </ol>
      {last.status !== 'selected' ? (
        <p>
          <strong>Stopped.</strong> {stops[last.status]}{' '}
          {last.options.length > 0 &&
            'Eligible checks left untested include ' +
              [...new Set(last.options.map((o) => '“' + tests[o.test] + '”'))].join(' and ') +
              '.'}
        </p>
      ) : (
        complete && <p>Stopped at the approved limit of {iteration.limit} rounds.</p>
      )}
      {parents.length > 0 && (
        <p>
          Tail checks use 10% per selected end, rounded down. Capping replaces extremes with the
          nearest retained outcome, separately within groups.{' '}
          {steps[parents[0]].selection.method === 'curve' &&
            'Range restrictions retain boundary ties. Shared ranges use the intersection of observed predictor ranges. '}
          A reversal shows sensitivity on these observations. A retained sign can still hide a large
          change in magnitude. Neither result establishes causation or independently confirms a
          finding.
        </p>
      )}
    </section>
  )
}
