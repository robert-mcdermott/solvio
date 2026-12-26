import { SingleModelReport } from './SingleModelReport'
import { ProjectSurvival } from './ProjectSurvival'
import { useState } from 'react'
import { api, download, request } from './api'
import { hash } from './visits'
import { ModelInvestigation, ValidationReport, ForecastFigure } from './ModelTrialReport'
import { trialLabel } from './modelTrials'
import { AdjustedPlot } from './AdjustedPlot'
import { HypothesisReport } from './HypothesisReport'
import { ExplorePlot } from './ExplorePlot'
import { groupChecks, curveChecks } from './robustFindings'
import { contrasts } from './exploration'
import type { Run } from './LabCompute'
import { type Experiment, cohortExperiment, experimentEffects, tests, stops } from './experiment'
import { revision, probability as ordering } from './followupFindings'

const fmt = (n: number) => String(+n.toPrecision(4))
function figure(run: Run, index: number) {
  const { labels, levels, selection } = run.plan.steps[index]
  if (selection.method === 'adjusted' || selection.method === 'survival') throw Error('Use the method-specific report.')
  return {
    ...run.results[index].output,
    kind: 'exploration' as const,
    method: selection.method,
    labels,
    levels,
  }
}

const rank = (m: number[]) => (m[6] === m[7] ? 'tie' : m[6] < m[7] ? 'linear' : 'quadratic')
const below = (p: number) => p < 0.05
const probability = (p: number) => (p < 0.0001 ? '<0.0001' : fmt(p))

function CohortFindings({ run }: { run: Run }) {
  const a = figure(run, 0),
    b = figure(run, 1)
  const effects = (f: ReturnType<typeof figure>) =>
    f.method === 'groups'
      ? contrasts(f).map((c) => [c.name, c.delta] as const)
      : [['Linear slope', f.metrics[0][3]] as const]
  const first = effects(a),
    second = effects(b)
  const sensitivity = [0, 1].map((k) => {
    const i = run.plan.steps.findIndex((s) => s.parent === k && !s.follow)
    return i < 0 ? undefined : effects(figure(run, i))
  })
  // Both programs use the same ordered group levels, checked at approval.
  // Restrict the reweighting to the verified complete pairs of each cohort.
  const means = (side: typeof a) => {
    const observed = side.series.reduce((sum, row) => sum + row[0] * row[1], 0) / side.n
    const pooled =
      side.series.reduce((sum, row, i) => sum + (a.series[i][0] + b.series[i][0]) * row[1], 0) /
      (a.n + b.n)
    return { observed, pooled }
  }
  const mix = a.method === 'groups' && [means(a), means(b)]
  const opposite = (x: number, y: number) => x * y < 0 && Math.min(Math.abs(x), Math.abs(y)) > 1e-12
  const flips = first.filter(([, v], i) => opposite(v, second[i][1])).length
  return (
    <>
      <h4>Cross-cohort findings</h4>
      <p>
        A · {run.name} · v{run.version}
        <br />B · {run.plan.comparison!.name} · v{run.plan.comparison!.number}
      </p>
      <p>
        {flips} of {first.length} estimates had opposite directions. These descriptive differences
        do not test heterogeneity. Check for participant overlap, differences in measurement units
        and population composition.
      </p>
      {mix && (
        <p>
          Across complete pairs the mean was {fmt(mix[0].observed)} in A and {fmt(mix[1].observed)}{' '}
          in B. Using the same group proportions in both cohorts (pooled complete counts), the means
          were {fmt(mix[0].pooled)} and {fmt(mix[1].pooled)}.
          {opposite(mix[1].observed - mix[0].observed, mix[1].pooled - mix[0].pooled) &&
            ' The overall difference reversed after reweighting. Group composition may contribute.'}
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th>Estimate</th>
            <th>A</th>
            <th>B</th>
            <th>B − A</th>
            <th>Direction after sensitivity check</th>
          </tr>
        </thead>
        <tbody>
          {first.map(([label, v], i) => {
            const w = second[i][1]
            const status = (k: number, x: number) =>
              sensitivity[k]
                ? Math.sign(sensitivity[k]![i][1]) === Math.sign(x)
                  ? 'held'
                  : 'changed'
                : 'no refit'
            return (
              <tr key={i}>
                <th scope="row">{label}</th>
                <td>{fmt(v)}</td>
                <td>{fmt(w)}</td>
                <td>{fmt(w - v)}</td>
                <td>
                  A {status(0, v)} · B {status(1, w)}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {a.method === 'curve' && (
        <p>
          Lower leave-one-out error · A {rank(a.metrics[0])}, B {rank(b.metrics[0])}. Linear slopes
          can miss nonlinear relationships.
        </p>
      )}
    </>
  )
}

function Overview({ run }: { run: Run }) {
  const primary = run.plan.steps.flatMap((s, i) => (s.parent === undefined ? [figure(run, i)] : []))
  const estimates = primary.map((f, i) => {
    if (f.method === 'curve') {
      const best = rank(f.metrics[0])
      return (
        <span key={i}>
          {best === 'tie' ? 'Both fits tied' : 'The ' + best + ' fit had lower leave-one-out error'}{' '}
          for {f.labels[1]}.{' '}
        </span>
      )
    }
    const pairs = contrasts(f)
    const high = f.series.reduce((j, row, k) => (row[1] > f.series[j][1] ? k : j), 0)
    const low = f.series.reduce((j, row, k) => (row[1] < f.series[j][1] ? k : j), 0)
    return (
      <span key={i}>
        Across {f.labels[1]}, observed means{' '}
        {low === high
          ? 'were equal'
          : 'ranged from ' +
            fmt(f.series[low][1]) +
            ' (' +
            f.levels[low] +
            ') to ' +
            fmt(f.series[high][1]) +
            ' (' +
            f.levels[high] +
            ')'}
        . {pairs.filter((v) => below(v.p)).length} of {pairs.length} contrasts had Holm p &lt;
        0.05.{' '}
      </span>
    )
  })
  return (
    <p>
      {estimates}
      {primary.length > 1 &&
        'Each comparison was fit separately. The results cannot establish independent effects.'}
    </p>
  )
}

export function RankFigure({
  output,
  levels,
}: {
  output: Run['results'][number]['output']
  levels: string[]
}) {
  const p = ordering(output)
  const label =
    levels[0] + ' above ' + levels[1] + ' · ' + fmt(100 * p) + '% with half credit for ties'
  return (
    <figure>
      <figcaption>{label}</figcaption>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        role="img"
        aria-label={label}
        viewBox="0 0 560 75"
        style={{ width: '100%', maxWidth: 560 }}
      >
        <rect width="560" height="75" fill="#fff" />
        <rect x="25" y="15" width="510" height="18" rx="3" fill="#dee8ed" />
        <rect x="25" y="15" width={510 * p} height="18" rx="3" fill="#087784" />
        <path d="M280 7V40" stroke="#17233d" strokeWidth="2" />
        <g fontSize="14" fill="#17233d" textAnchor="middle">
          <text x="25" y="59">
            0%
          </text>
          <text x="280" y="59">
            50% · Even ordering
          </text>
          <text x="535" y="59">
            100%
          </text>
        </g>
      </svg>
    </figure>
  )
}

export function ExperimentFigure({ run, index }: { run: Run; index: number }) {
  const values = experimentEffects(run, index)
  const extent = Math.max(
    1e-12,
    ...values.flatMap((v) => [Math.abs(v.original), Math.abs(v.revised)]),
  )
  const x = (n: number) => 315 + (135 * n) / extent
  const height = 54 + values.length * 30
  return (
    <figure>
      <figcaption>
        Original and sensitivity estimates · {run.results[index].output.n} observations in the
        sensitivity analysis
      </figcaption>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 660 ' + height}
        role="img"
        aria-label="Original circles and sensitivity squares on a common scale"
        style={{ width: '100%', maxWidth: 750 }}
      >
        <rect width="660" height={height} fill="#fff" />
        <path d={'M315 25V' + (height - 10)} stroke="#9aa8b6" strokeDasharray="3 3" />
        <g fontSize="13" fill="#17233d">
          <text x="10" y="20">
            Estimate
          </text>
          <text x="315" y="20" textAnchor="middle">
            0
          </text>
          <text x="555" y="20" textAnchor="end" fill="#087784">
            ● Original
          </text>
          <text x="650" y="20" textAnchor="end" fill="#a34814">
            ■ Sensitivity
          </text>
          {values.map((v, i) => (
            <g key={i} transform={'translate(0,' + (45 + 30 * i) + ')'}>
              <text x="10" y="4">
                <title>{v.name}</title>
                {v.name.length > 22 ? v.name.slice(0, 21) + '…' : v.name}
              </text>
              <line x1={x(v.original)} x2={x(v.revised)} y1="-3" y2="3" stroke="#7c8795" />
              <circle cx={x(v.original)} cy="-3" r="4" fill="#087784" />
              <rect x={x(v.revised) - 4} y="-1" width="8" height="8" fill="#a34814" />
              <text x="555" y="4" textAnchor="end">
                {fmt(v.original)}
              </text>
              <text x="650" y="4" textAnchor="end">
                {fmt(v.revised)}
              </text>
            </g>
          ))}
        </g>
      </svg>
    </figure>
  )
}

function ExperimentSummary({ run }: { run: Run }) {
  const { trial, experiment, steps } = run.plan
  if (!trial || !experiment) return null
  const selected = trial.options[trial.choice - 1]
  if (trial.status !== 'selected')
    return (
      <p>
        <strong>Additional experiment.</strong> {stops[trial.status]} No extra fit ran. The original
        checks remain available.
      </p>
    )
  const comparison = cohortExperiment(run)
  const kind = selected.test
  const method =
    kind === 'cap'
      ? 'Capped both tails of the outcome at the remaining boundaries after setting aside 10% per tail, rounded down, separately within each group for group comparisons. All rows were retained.'
      : kind === 'overlap'
        ? 'Restricted both cohorts to the intersection of their observed predictor ranges.'
        : 'Excluded the outer 10% of predictor observations at each end, rounding down and keeping ties at the retained boundaries.'
  return (
    <section>
      <h4>Model-selected experiment · {tests[kind]}</h4>
      <p>
        {experiment.model} selected this check to assess{' '}
        {kind === 'cap'
          ? 'whether extreme outcomes drive the estimate'
          : kind === 'overlap'
            ? 'whether different predictor ranges explain the disagreement'
            : 'whether the trend depends on the ends of the predictor range'}
        . {method}
      </p>
      {comparison && (
        <p>
          <strong>Across cohorts.</strong> {comparison}
        </p>
      )}
      {steps.map((step, i) => {
        if (!step.experiment) return null
        const rows = experimentEffects(run, i)
        const changes = rows.filter((v) => v.verdict === 'Direction reverses')
        const uncertain = rows.some((v) => v.verdict.includes('near zero'))
        return (
          <div key={i}>
            <strong>
              {step.cohort && 'Cohort ' + step.cohort + ' · '}
              {step.labels.join(' by ')}
            </strong>
            {!rows.length ? (
              <p>Waiting for verified R and Python results.</p>
            ) : (
              <>
                <p>
                  {changes.length
                    ? 'Direction reversed for ' +
                      changes.map((v) => v.name).join(', ') +
                      '. Treat those directions as sensitive to this choice.'
                    : uncertain
                      ? 'At least one estimate was near zero. Its direction remains unresolved.'
                      : 'Direction held in this experiment. Earlier discrepancies still apply.'}
                </p>
                <table>
                  <thead>
                    <tr>
                      <th>Estimate</th>
                      <th>Original</th>
                      <th>Sensitivity</th>
                      <th>Direction check</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((v, j) => (
                      <tr key={j}>
                        <th>{v.name}</th>
                        <td>{fmt(v.original)}</td>
                        <td>{fmt(v.revised)}</td>
                        <td>{v.verdict}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
        )
      })}
      <p>
        The check changes the quantity or population being estimated. Keep the original estimates
        primary. This exploratory comparison cannot establish the cause of a difference.
      </p>
    </section>
  )
}

export function FollowupProgress({ run }: { run: Run }) {
  const findings = run.results.map((_, i) => revision(run, i))
  if (!findings.some(Boolean)) return null
  return (
    <section>
      {run.plan.iteration ? <HypothesisReport run={run} /> : <ExperimentSummary run={run} />}
      <h4>
        {run.state === 'complete' ? 'What changed after follow-up?' : 'Follow-up investigation'}
      </h4>
      {findings.map(
        (v, i) =>
          v && (
            <p key={i}>
              <strong>{v.label}.</strong> {v.reason} {v.verdict ?? v.pending}
            </p>
          ),
      )}
      {findings.some((v) => v?.verdict) && (
        <p>
          These comparisons were selected after examining the results. They describe the same
          observations and need independent confirmation.
        </p>
      )}
    </section>
  )
}

function RevisedConclusions({ run }: { run: Run }) {
  const statements = run.plan.steps.flatMap((step, index) => {
    if (step.parent !== undefined || !step.selection.robust) return []
    const result = run.results[index]
    const other = run.plan.steps.findIndex((s) => s.parent === index && !s.follow)
    const refit = run.results[other]?.output
    const f = figure(run, index)
    const label = (step.cohort ? 'Cohort ' + step.cohort + ' · ' : '') + f.labels.join(' by ')
    let verdict
    if (f.method === 'groups') {
      const checks = groupChecks(result.output, refit)
      const names = contrasts(f)
      const changed = checks.flatMap((c, i) => (c.reversed ? [names[i].name] : []))
      const uncertain = checks.filter((c) => c.uncertain).length
      verdict = changed.length
        ? 'Do not generalize the direction of ' +
          changed.slice(0, 3).join(', ') +
          (changed.length > 3 ? ' and ' + (changed.length - 3) + ' more' : '') +
          '. At least one check reversed it. Inspect the original distributions and influential observations.'
        : 'No contrast reversed direction across the initial within-cohort checks. ' +
          uncertain +
          ' of ' +
          checks.length +
          ' median differences had bounds including zero or too few observations for finite bounds.'
    } else {
      verdict = 'Initial slope and rank checks. ' + curveChecks(result.output, refit).verdict
    }
    return [
      <li key={index}>
        <strong>{label}.</strong> {verdict}
        {result.finding?.reasons?.includes('cohort') &&
          ' The cohorts disagree on direction. Keep the estimates separate.'}
        {result.decision?.status === 'insufficient' &&
          ' The single-observation check lacked enough data.'}
      </li>,
    ]
  })
  if (!statements.length) return null
  return (
    <>
      <h4>Which conclusions hold up?</h4>
      <ul>{statements}</ul>
      <p>These checks reuse the same observations. Independent replication remains open.</p>
    </>
  )
}

function AlternativeFindings({ run, index, child }: { run: Run; index: number; child: number }) {
  const output = run.results[index].output
  if (!output.checks) return null
  const refit = run.results[child]?.output
  const f = figure(run, index)
  if (f.method === 'groups') {
    const pairs = contrasts(f)
    const results = groupChecks(output, refit)
    return (
      <>
        <h5>Which group differences hold up?</h5>
        <table>
          <thead>
            <tr>
              <th>Contrast</th>
              <th>Median difference (simultaneous 95% bounds)</th>
              <th>Trimmed difference</th>
              <th>Revised interpretation</th>
            </tr>
          </thead>
          <tbody>
            {results.map(({ median, bounds, trimmed, verdict }, i) => (
              <tr key={i}>
                <th scope="row">{pairs[i].name}</th>
                <td>
                  {fmt(median)} ({bounds ? bounds.map(fmt).join(' to ') : 'too few observations'})
                </td>
                <td>{trimmed === undefined ? 'Too few observations' : fmt(trimmed)}</td>
                <td>{verdict}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          These initial checks use the original complete pairs. Directions compare means, medians,
          available trimmed means{refit && ' and the mean after case deletion'}. They describe
          different aspects of the distributions. Agreement in sign alone does not establish a
          difference in population means.
        </p>
      </>
    )
  }
  const r = curveChecks(output, refit)
  return (
    <>
      <h5>How do the initial slope and rank trends compare?</h5>
      <p>
        Spearman rank correlation {fmt(r.rho)} across {r.n} observations.
        {r.split && (
          <>
            {' '}
            The quadratic reduced leave-one-out RMSE by more than 5%. At or below {fmt(
              r.pivot,
            )} on {f.labels[1]} (n = {r.left}), ρ = {r.okLeft ? fmt(r.low) : 'unavailable'}. Above
            it (n = {r.right}), ρ = {r.okRight ? fmt(r.high) : 'unavailable'}.
          </>
        )}
      </p>
      <p>
        <strong>Initial interpretation. </strong>
        {r.verdict}
      </p>
    </>
  )
}

function Finding({ run, index }: { run: Run; index: number }) {
  const f = figure(run, index)
  const { decision } = run.results[index]
  const child = run.plan.steps.findIndex((s) => s.parent === index && !s.follow)
  const check = child < 0 ? undefined : figure(run, child)
  const excluded = run.plan.steps[index].selection.excluded
  let result, change
  if (f.method === 'groups') {
    const pairs = contrasts(f)
    const other = check && contrasts(check)
    const flips = pairs.filter(
      (v, i) => other && Math.sign(v.delta) !== Math.sign(other[i].delta),
    ).length
    const crossings = pairs.filter((v, i) => other && below(v.p) !== below(other[i].p)).length
    result = (
      <table>
        <caption>Mean differences in {f.labels[0]}</caption>
        <thead>
          <tr>
            <th>Contrast</th>
            <th>Difference (95% CI)</th>
            <th>Holm p</th>
            {other && <th>Refit difference (Holm p)</th>}
          </tr>
        </thead>
        <tbody>
          {pairs.map((v, i) => (
            <tr key={i}>
              <th scope="row">{v.name}</th>
              <td>
                {fmt(v.delta)} ({fmt(v.lo)} to {fmt(v.hi)})
              </td>
              <td>{probability(v.p)}</td>
              {other && (
                <td>
                  {fmt(other[i].delta)} ({probability(other[i].p)})
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    )
    change =
      flips || crossings
        ? 'Check for sensitivity. Of ' +
          pairs.length +
          ' contrasts, ' +
          flips +
          ' changed sign and ' +
          crossings +
          ' crossed the Holm p = 0.05 threshold.'
        : 'All contrasts kept their direction and stayed on the same side of the Holm p = 0.05 threshold.'
  } else {
    const describe = (m: number[]) =>
      'Linear slope ' +
      fmt(m[3]) +
      '. Leave-one-out RMSE was ' +
      fmt(m[6]) +
      ' for the line and ' +
      fmt(m[7]) +
      ' for the quadratic (' +
      (rank(m) === 'tie' ? 'tie' : rank(m) + ' lower') +
      ').'
    const primary = f.metrics[0]
    result = <p>{describe(primary)}</p>
    if (check) {
      const refit = check.metrics[0]
      change =
        describe(refit) +
        ' The error ranking ' +
        (rank(primary) === rank(refit) ? 'held' : 'changed') +
        ' and the linear slope ' +
        (Math.sign(primary[3]) === Math.sign(refit[3]) ? 'kept its sign.' : 'changed sign.')
    }
  }
  return (
    <section>
      <h4>
        {run.plan.steps[index].cohort ? 'Cohort ' + run.plan.steps[index].cohort : index + 1}.{' '}
        {f.labels.join(' by ')}
      </h4>
      <p>
        {f.n} complete observations · {excluded} omitted for missing values
      </p>
      {result}
      <AlternativeFindings run={run} index={index} child={child} />
      {decision && (
        <p>
          <strong>Sensitivity. </strong>
          {decision.score !== undefined && (
            <>
              Largest {decision.model} deviation {fmt(decision.score)}.{' '}
            </>
          )}
          {decision.status === 'below' && 'Below the cutoff. No refit.'}
          {decision.status === 'negligible' && 'Residuals were numerically negligible. No refit.'}
          {decision.status === 'insufficient' &&
            'Too few observations or distinct values would remain to repeat this analysis.'}
          {check && (
            <>
              Step {child + 1} omitted complete pair {decision.row} for this check only. {change}
            </>
          )}
        </p>
      )}
    </section>
  )
}

function VerifiedPlot({ run, index }: { run: Run; index: number }) {
  const step = run.plan.steps[index]
  const values = run.results[index].output.series.filter(([term]) =>
    step.test && ['interaction', 'curve', 'joint', 'impute'].includes(step.test)
      ? term !== 0
      : term === 0 || term === 6,
  )
  return (
    <AdjustedPlot
      chart={{
        title: 'Verified models',
        axis:
          step.selection.transforms?.[0] === 'category'
            ? 'Odds ratio'
            : values.some(([term]) => term > 0 && term < 6)
              ? 'Coefficient'
              : 'Linear slope',
        synthetic: false,
        rows: values.map(([term, , value]) => ({
          value,
          label:
            (step.cohort ?? 'C') +
            ' · ' +
            (step.test && term === 0
              ? trialLabel(step.test, run.plan.steps[0].labels).slice(0, 19)
              : term === 0
                ? 'Adjusted'
                : term === 1
                  ? 'Exposure²'
                  : term === 6
                    ? 'Imputed'
                    : 'Interaction ' + (term - 1)),
        })),
        bounds: values.map((v) => v.slice(3)),
      }}
    />
  )
}

export function WorkerUsage({ run }: { run: Run }) {
  const completed = run.results.flatMap((r) => (r.usage ? [r.usage] : []))
  if (!completed.length) return null
  return (
    <details>
      <summary>
        Verified compute · {completed.length} steps ·{' '}
        {completed.reduce((n, s) => n + s.cpu_seconds, 0).toFixed(2)} CPU seconds
      </summary>
      {completed.map((s, i) => (
        <p key={i}>
          Step {i + 1} · {s.alias} · {s.gpu ? 'CUDA event counts' : 'CPU'} · {s.seconds.toFixed(2)}{' '}
          s elapsed · {s.cpu_seconds.toFixed(2)} CPU s · {(s.max_process_kib / 1024).toFixed(1)} MiB
          peak per process · {s.compressed.toLocaleString()} bytes sent for{' '}
          {s.bytes.toLocaleString()} input bytes
        </p>
      ))}
      <p>
        Successful worker calculations only. Excludes queue time, container startup and transfer
        time.
      </p>
    </details>
  )
}

function Reproduction({ run }: { run: Run }) {
  const { plan } = run
  return (
    <details>
      <summary>Reproduction details</summary>
      <p>
        Source SHA-256 · <code>{plan.source}</code>
        {plan.comparison && (
          <>
            <br />
            Cohort B SHA-256 · <code>{plan.comparison.source}</code>
          </>
        )}
      </p>
      <p>
        R {plan.environment.r_version}{' '}
        {plan.environment.image && (
          <>
            · Runner image · <code>{plan.environment.image}</code>
          </>
        )}
      </p>
      <WorkerUsage run={run} />
      {plan.steps.map((s, i) => (
        <p key={i}>
          Step {i + 1} · Input SHA-256 <code>{s.sha256}</code> · Program SHA-256{' '}
          <code>{s.selection.script}</code>
          {run.results[i]?.usage && (
            <>
              {' '}
              · Runner image <code>{run.results[i].usage!.image}</code>
            </>
          )}
          {run.results[i]?.remote_run && (
            <>
              {' '}
              · {plan.environment.backend === 'solvio' ? 'Solvio' : 'CompuFab'} run{' '}
              {run.results[i].remote_run}
            </>
          )}
        </p>
      ))}
    </details>
  )
}

function Summary({ run }: { run: Run }) {
  const { plan } = run
  const first = plan.steps[0]
  if (first.survival)
    return (
      <article>
        <h3>Verified Kaplan–Meier survival</h3>
        <p>
          {first.survival.endpoint} from {first.survival.origin} · {first.survival.unit}. Python and
          R agreed on risk sets, events, censoring and survival at every recorded time.
        </p>
        {run.results[0].output.metrics.map(([group, n, events, median]) => (
          <p key={group}>
            {first.levels[group]} · {n} participants, {events} events, {n - events} censored ·
            median {median < 0 ? 'not reached' : median + ' ' + first.survival!.unit}
          </p>
        ))}
        <p>
          One row per participant. Event code {first.survival.event}, censor code{' '}
          {first.survival.censored}. Tied events precede censoring. The median is the first time
          survival reaches 50% or lower. Interpretation assumes independent censoring. No adjusted
          effects or between-group tests.
        </p>
        <p>
          Grouping · {first.labels[2] ?? 'All participants'}. The independent check covers point
          estimates and counts. Confidence intervals in the original chat are browser estimates.
        </p>
        <Reproduction run={run} />
      </article>
    )
  if (plan.validation) return <ValidationReport run={run} />
  if (plan.single)
    return (
      <>
        <SingleModelReport run={run} />
        <Reproduction run={run} />
      </>
    )
  if (plan.sequence) return <ModelInvestigation run={run} />
  if (plan.adjusted)
    return (
      <article>
        <h3>Independent R verification</h3>
        <p>
          R {plan.environment.r_version} reproduced the browser estimates and pointwise 95%
          intervals for the models listed below. This checks the calculations. It cannot establish
          independent sampling, model suitability or causal effects.
        </p>
        {plan.steps.map((step, i) => (
          <section key={i}>
            <h4>
              Cohort {step.cohort} · {step.labels[0]} by {step.labels[1]}
            </h4>
            <p>
              Adjusted for {step.labels.slice(2).join(', ')}. Each additional term was checked in a
              separate complete-row model. The imputed estimate, when shown, pools 20 additive fits.
            </p>
            <p>
              Source SHA-256 <code>{i ? plan.comparison?.source : plan.source}</code>
            </p>
            <VerifiedPlot run={run} index={i} />
            {run.results[i].output.series.some(([t]) => t > 0 && t < 6) && (
              <table>
                <caption>Additional terms · separate models</caption>
                <thead>
                  <tr>
                    <th>Term</th>
                    <th>Rows</th>
                    <th>Estimate</th>
                    <th>95% interval</th>
                  </tr>
                </thead>
                <tbody>
                  {run.results[i].output.series
                    .filter(([t]) => t > 0 && t < 6)
                    .map(([t, n, v, l, u]) => (
                      <tr key={t}>
                        <th>{step.labels[1] + (t === 1 ? '²' : ' × ' + step.labels[t])}</th>
                        <td>{n}</td>
                        <td>{fmt(v)}</td>
                        <td>
                          {fmt(l)} to {fmt(u)}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            )}
          </section>
        ))}
        <Reproduction run={run} />
      </article>
    )
  const groups = plan.steps.some((s) => s.selection.method === 'groups')
  const curve = plan.steps.some((s) => s.selection.method === 'curve')
  return (
    <article>
      <h3>Investigation report · {plan.steps[0].labels[0]}</h3>
      <p>
        {run.name} · version {run.version} · {run.updated.slice(0, 10)} UTC
      </p>
      {plan.environment.backend === 'compufab' && (
        <p>
          Executed on CompuFab · {plan.environment.server} · project {plan.environment.project}
        </p>
      )}
      <RevisedConclusions run={run} />
      {plan.planner && <FollowupProgress run={run} />}
      {plan.comparison ? <CohortFindings run={run} /> : <Overview run={run} />}
      {plan.steps.map((s, i) => s.parent === undefined && <Finding run={run} index={i} key={i} />)}
      <h4>Methods and limits</h4>
      <p>
        Each analysis used complete pairs for its two variables, assuming independent observations.
        {groups &&
          ' Two-sided Welch tests used unadjusted 95% intervals and Holm-adjusted p-values within each set of contrasts.'}
        {curve &&
          ' Ordinary least squares fits were compared by leave-one-out root mean squared error (RMSE). Small differences may reflect sampling variation.'}
      </p>
      {plan.steps.some((s) => s.selection.robust) && (
        <p>
          {groups &&
            'Median bounds use binomial order statistics with Bonferroni coverage across groups within each step. Difference bounds subtract opposite endpoints. Trimmed means drop the lowest and highest 20% in each group, rounding counts down and requiring at least five observations per group. '}
          {curve &&
            'Rank correlations use average ranks for ties. A split at the predictor median keeps tied values together and needs six observations and three distinct values per variable on each side. Range checks are exploratory and use the same data as model selection. '}
          The server independently rechecked the alternatives against the numeric inputs.
        </p>
      )}
      {plan.planner && (
        <p>
          After any omission checks, Solvio looked for opposing directions across methods, refits or
          cohorts.{' '}
          {groups &&
            'For the first conflicting pair in group order, prioritizing cross-cohort reversals, Solvio compares pooled midranks if both groups have at least five observations and the pair has three or more distinct outcome values. The proportion counts ties as half and is checked by counting pairs on the original scale. '}
          {curve &&
            'A disagreement or a reduction in prediction error above 5% with the quadratic fit prompts separate fits on either side of the predictor median. Values equal to the median stay in the lower range. Both ranges require 12 pairs, five predictor values and three outcome values. The local slopes are descriptive and do not test for a change point.'}
        </p>
      )}
      {plan.adaptive && (
        <p>
          The diagnostic repeated each eligible analysis once if the largest absolute deviation
          reached {plan.adaptive.cutoff} times the within-group sample SD or the root mean square
          residual of the lower-error fit (linear on ties). Tied deviations use the first complete
          pair. The full analysis remains primary. A flagged observation may be valid.
        </p>
      )}
      <p>
        Python and R {plan.environment.r_version} agreed within numerical tolerances. These
        exploratory comparisons do not control for confounding or testing across steps. Check units,
        missingness and study design before inferring a relationship.
      </p>
      <Reproduction run={run} />
    </article>
  )
}

async function illustrated(run: Run) {
  const { renderToStaticMarkup: render } = await import('react-dom/server')
  const plots = run.plan.steps.map((s, i) =>
    s.survival ? render(<ProjectSurvival step={s} output={run.results[i].output} />) : run.plan.adjusted
      ? render(<VerifiedPlot run={run} index={i} />)
      : render(
          <section>
            <h3>
              Figure {i + 1} · {s.cohort && 'Cohort ' + s.cohort + ' · '}
              {s.labels.join(' by ')}
              {s.parent !== undefined &&
                (s.follow
                  ? ' · ' +
                    (s.experiment ? tests[s.follow as Experiment] : s.follow) +
                    ' follow-up for step '
                  : ' · Sensitivity check for step ') +
                  (s.parent + 1)}
            </h3>
            {s.experiment ? (
              <ExperimentFigure run={run} index={i} />
            ) : s.follow === 'ranks' ? (
              <RankFigure output={run.results[i].output} levels={s.levels} />
            ) : (
              <ExplorePlot figure={figure(run, i)} />
            )}
          </section>,
        ),
  )
  const predictions =
    run.plan.validation?.findings?.map((f) =>
      render(<ForecastFigure finding={f} protocol={run.plan.validation!.protocol} />),
    ) ?? []
  const html =
    `<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>Solvio investigation</title>
<style>body{font:16px/1.55 system-ui;color:#173348;margin:3% auto;max-width:850px;padding:1em;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #cddddd;padding:.5em;text-align:left}h3,caption{color:#006859;text-align:left;font-weight:bold}svg,tr{break-inside:avoid}h3,h4{break-after:avoid}</style>
<body>` +
    render(<Summary run={run} />) +
    (run.plan.adjusted ? '' : plots.join('')) +
    '</body></html>'
  return { html, plots, predictions }
}

type Sources = {
  inputs?: string[]
  forecast?: string | null
  storage?: string | null
  single?: string | null
  models?: string | null
  hypotheses?: string | null
  experiment?: string | null
  planner?: string | null
  programs: string[]
  rule: string | null
  manifest: string
  replay: string
}

async function packageRun(path: string, run: Run, sources: Sources) {
  const { strToU8, zipSync } = await import('fflate')
  const { html, plots, predictions } = await illustrated(run)
  const files: Record<string, string> = {
    'report.html': html,
    'manifest.json': sources.manifest,
    'replay.py': sources.replay,
    'README.txt': [
      'Contains individual numeric measurements and labels. Protect this folder as research data.',
      'Inspect the files and check SHA256SUMS before running any code. Checksums do not authenticate the author.',
      'From this directory with Rscript on PATH, use',
      'uv run --no-project --python 3.12 --with "numpy>=2,<3" --with "scipy>=1.14,<2" replay.py',
      run.plan.steps[0].survival ? 'Rows contain time, event indicator and zero-based group code in manifest order.' : run.plan.adjusted
        ? 'Rows contain outcome, exposure and adjustments in manifest order. Coding lists reference then indicator. Null represents missing. Each Python step runs independent R fits.'
        : 'Each Python step contains the independent R code. JSON rows are outcome then predictor or zero-based group index into levels. A ranks step replaces the outcome with its pooled midrank in the selected pair. Use the descriptive ordering proportion only for these steps.',
      'Replay starts at the saved numeric projections. It checks estimates and conditional decisions. It does not recreate column selection or validate scientific assumptions.',
    ].join('\n'),
  }
  predictions.forEach((svg, i) => {
    files['prediction-' + (i + 1) + '.svg'] = svg
  })
  if (run.plan.single)
    files['exposure-estimates.svg'] = html.slice(html.indexOf('<svg'), html.indexOf('</svg>') + 6)
  if (sources.forecast) files['model_forecast.py'] = sources.forecast
  if (sources.storage) files['storage_regression.py'] = sources.storage
  if (sources.single) files['single_trials.py'] = sources.single
  if (sources.models) files['model_trials.py'] = sources.models
  if (sources.hypotheses) files['hypothesis_rule.py'] = sources.hypotheses
  if (sources.experiment) files['experiment_rule.py'] = sources.experiment
  if (sources.planner) files['followup_rule.py'] = sources.planner
  if (sources.rule) files['sensitivity_rule.py'] = sources.rule
  for (const [i, step] of run.plan.steps.entries()) {
    const name = 'step-' + (i + 1)
    const raw = run.plan.single
      ? sources.inputs?.[i]
      : await (await request(path + '/inputs/' + i)).text()
    if (!raw) throw Error('The verified input is missing. Export stopped.')
    if ((await hash(raw)) !== step.sha256) throw Error('Numeric input changed. Export stopped.')
    files[name + '.json'] = raw
    files[name + '.py'] = sources.programs[i]
    files[name + '.svg'] = plots[i].slice(plots[i].indexOf('<svg'), plots[i].indexOf('</svg>') + 6)
  }
  files.SHA256SUMS = (
    await Promise.all(
      Object.entries(files).map(async ([k, v]) => (await hash(v)) + '  ' + k + '\n'),
    )
  ).join('')
  const zip = zipSync(Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strToU8(v)])))
  return new Blob([new Uint8Array(zip)], { type: 'application/zip' })
}

export function ComputationReport({ run, path }: { run: Run; path: string }) {
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const [code, show] = useState<Sources>()
  async function prepare(kind: 'html' | 'zip' | 'code') {
    wait(true)
    fail('')
    try {
      if (kind === 'html')
        return download('investigation.html', (await illustrated(run)).html, 'text/html')
      const includeInputs = kind === 'zip' && run.plan.single
      const sources = await api<Sources>(path + '/programs' + (includeInputs ? '?inputs=1' : ''))
      for (const [i, s] of run.plan.steps.entries())
        if ((await hash(sources.programs[i])) !== s.selection.script)
          throw Error('The program changed. Reopen this computation.')
      if (
        run.plan.adaptive &&
        (!sources.rule || (await hash(sources.rule)) !== run.plan.adaptive.sha256)
      )
        throw Error('The approved decision rule changed.')
      if (
        run.plan.planner &&
        (!sources.planner || (await hash(sources.planner)) !== run.plan.planner.sha256)
      )
        throw Error('The approved follow-up rule changed.')
      if (
        run.plan.experiment &&
        (!sources.experiment || (await hash(sources.experiment)) !== run.plan.experiment.sha256)
      )
        throw Error('The experiment rule changed.')
      if (
        run.plan.iteration &&
        (!sources.hypotheses || (await hash(sources.hypotheses)) !== run.plan.iteration.sha256)
      )
        throw Error('The investigation rule changed.')
      if (
        run.plan.storage &&
        (!sources.storage || (await hash(sources.storage)) !== run.plan.storage)
      )
        throw Error('The independent Python model checks changed.')
      if (
        run.plan.single &&
        (!sources.single ||
          !sources.models ||
          (await hash(sources.single)) !== run.plan.single.rule ||
          (await hash(sources.models)) !== run.plan.single.models)
      )
        throw Error('The registered model checks changed.')
      if (
        run.plan.sequence &&
        (!sources.models || (await hash(sources.models)) !== run.plan.sequence.sha256)
      )
        throw Error('The model comparison rule changed.')
      if (
        run.plan.validation &&
        (!sources.forecast || (await hash(sources.forecast)) !== run.plan.validation.rule)
      )
        throw Error('The independent test rule changed.')
      if (kind === 'code') show(sources)
      else download('investigation.zip', await packageRun(path, run, sources))
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <Summary run={run} />
      <button disabled={busy} onClick={() => prepare('html')}>
        Download illustrated report
      </button>{' '}
      <button disabled={busy} onClick={() => prepare('zip')}>
        Reproduce · ZIP with numeric inputs
      </button>{' '}
      <button
        className="link"
        disabled={busy}
        onClick={() => (code ? show(undefined) : prepare('code'))}
      >
        {code ? 'Hide code' : 'View Python and R code'}
      </button>
      {error && <p role="alert">{error}</p>}
      {code && (
        <>
          {code.programs.map((p, i) => (
            <details key={i}>
              <summary>Step {i + 1} · Python and R</summary>
              <pre>{p}</pre>
            </details>
          ))}
          {code.storage && (
            <details>
              <summary>Independent Python reference models</summary>
              <pre>{code.storage}</pre>
            </details>
          )}
          {code.forecast && (
            <details>
              <summary>Prediction and independent test rules</summary>
              <pre>{code.forecast}</pre>
            </details>
          )}
          {code.models && (
            <details>
              <summary>Model comparison rules</summary>
              <pre>{code.models}</pre>
            </details>
          )}
          {code.hypotheses && (
            <details>
              <summary>Competing explanations and stopping rules</summary>
              <pre>{code.hypotheses}</pre>
            </details>
          )}
          {code.experiment && (
            <details>
              <summary>Experiment selection and transformations</summary>
              <pre>{code.experiment}</pre>
            </details>
          )}
          {code.planner && (
            <details>
              <summary>Follow-up rule</summary>
              <pre>{code.planner}</pre>
            </details>
          )}
          {code.rule && (
            <details>
              <summary>Sensitivity rule</summary>
              <pre>{code.rule}</pre>
            </details>
          )}
        </>
      )}
    </>
  )
}
