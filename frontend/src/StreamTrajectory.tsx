import { useState } from 'react'

type Interval = { estimate: number; low: number; high: number }
type Point = Interval & { time: number }
type Fit =
  | { warning: string }
  | { effect: Interval; curvature?: Interval; slopeSD: number; people: number; curve: Point[] }
type Warning = { warning: string }
type Spline = { curve: Point[]; knots: number[] }
type Pooled = {
  kind: string
  curve: Point[]
  draws: number
  people: number
  visits: number
  observed: Point
}
type Validation = {
  selected: string
  rmse: Record<string, number>
  people: number
  visits: number
  omitted: number
  excluded: string[]
  folds: { people: number; visits: number; rmse: Record<string, number> }[]
}
type Score = {
  used: number
  total: number
  rmse: number
  bias: number
  centered: number
  early: number | null
  late: number | null
}
type Transfer = {
  selected: string
  reference: number
  standardized: number | null
  contrast: Interval | null
  local: number | null
  scores: Record<string, Score>
  missing: number[]
  shifts: { role: string; source: number; target: number; standardized: number | null }[]
  findings: string[]
}
type Confirmation = {
  verdict: 'unchanged' | 'supported' | 'worse' | 'unconfirmed' | 'withheld'
  reason: string
  protocol:
    | Warning
    | {
        model: { kind: string; scale: number[] }
        threshold: number
        selected: 'unchanged' | 'offset' | 'drift'
        reason?: string
        strategies: Record<string, number>
        coefficients: number[]
      }
  check?: {
    people: number
    visits: number
    total: number
    original: number
    adjusted: number
    gain: number
    reduction: Interval
  }
  change?: { source: Interval; third: Interval; difference: Interval }
}
type Result = {
  spline?: Spline | Warning
  cv?: Validation | Warning
  impute?: Pooled | Warning
  participants: number
  empty: number
  incomplete: number
  linear: Fit
  quadratic: Fit
  retained: Fit
}
export type TrajectoryInfo = {
  kind: 'trajectory' | 'trajectoryAuto'
  decision?: string
  endpoints: { family: 'trajectory'; roles: string[] }[][]
  report?: {
    cohorts: { total: number; complete: number; endpoints: Result[] }[]
    transfer?: Transfer | Warning
    confirmation?: Confirmation
    proposal?: Confirmation['protocol']
    validation?:
      { warning: string } | { used: number; total: number; linear: number; quadratic: number }
  }
  verified: { stage: string; cohort: number; usage?: { alias: string; seconds: number } }[]
  stageCount: number
}

const fmt = (x: number) => String(+x.toPrecision(4))
const ci = (x: Interval) => fmt(x.estimate) + ' (95% CI ' + fmt(x.low) + ' to ' + fmt(x.high) + ')'
const uncertain = (x: Interval) => x.low <= 0 && x.high >= 0

function Profile({ result, roles }: { result: Result; roles: string[] }) {
  const [at, setAt] = useState(20)
  const colors = ['#006b76', '#9e4510', '#5043ad', '#235bb6', '#9c265c']
  const fits = [
    result.linear,
    result.quadratic,
    result.retained,
    result.spline,
    result.impute,
  ].flatMap((f, i) =>
    f && 'curve' in f
      ? [
          {
            ...f,
            color: colors[i],
            name: ['Linear', 'Quadratic', 'Retained', 'Spline', 'Imputed'][i],
          },
        ]
      : [],
  )
  if (!fits.length) return null
  const bounds = fits.flatMap((f) => f.curve.flatMap((p) => [p.low, p.high]))
  const lo = Math.min(...bounds),
    hi = Math.max(...bounds)
  const x = (i: number) => 87 + (640 * i) / 20
  const y = (v: number) => 226 - (180 * (v - lo)) / (hi - lo || 1)
  const points = fits[0].curve
  const title = roles[3] ? 'Difference in change · group 1 minus 0' : 'Mean change from first time'
  return (
    <>
      <svg
        role="img"
        aria-label={title}
        viewBox="0 0 760 296"
        width="760"
        style={{ maxWidth: '100%', height: 'auto' }}
        fill="#183654"
        fontSize="14"
      >
        <rect width="760" height="296" fill="#fff" rx="8" />
        <text x="16" y="24" fontWeight="bold">
          {title}
        </text>
        {Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4).map((v, i) => (
          <g key={i}>
            <text x="79" y={y(v) + 5} textAnchor="end">
              {fmt(v)}
            </text>
            <path d={'M87 ' + y(v) + 'H727'} stroke="#dde6eb" />
          </g>
        ))}
        <path d={'M87 ' + y(0) + 'H727'} stroke="#657888" strokeDasharray="5 4" />
        {[0, 5, 10, 15, 20].map((i) => (
          <text key={i} x={x(i)} y="250" textAnchor="middle">
            {fmt(points[i].time)}
          </text>
        ))}
        {fits.map(({ curve, name, color }, j) => (
          <g key={name}>
            <path
              d={
                'M' +
                curve.map((p, i) => x(i) + ' ' + y(p.high)).join('L') +
                'L' +
                curve
                  .map((p, i) => x(i) + ' ' + y(p.low))
                  .reverse()
                  .join('L') +
                'Z'
              }
              fill={color}
              opacity=".07"
            />
            <path
              d={'M' + curve.map((p, i) => x(i) + ' ' + y(p.estimate)).join('L')}
              fill="none"
              stroke={color}
              strokeWidth="2.5"
              strokeDasharray={
                name === 'Spline'
                  ? undefined
                  : name === 'Imputed'
                    ? '10 3 2 3'
                    : name === 'Linear'
                      ? '6 3'
                      : name === 'Retained'
                        ? '2 4'
                        : '12 5'
              }
            />
            <circle cx={x(at)} cy={y(curve[at].estimate)} r="4" fill={color} />
            <text x={87 + j * 139} y="280" fill={color} fontWeight="bold">
              {name}
            </text>
          </g>
        ))}
        <path d={'M' + x(at) + ' 42V226'} stroke="#637689" strokeDasharray="2 4" />
      </svg>
      <label>
        Inspect {roles[1]} = {fmt(points[at].time)}{' '}
        <input type="range" min="0" max="20" value={at} onChange={(e) => setAt(+e.target.value)} />
      </label>
      <p>{fits.map((f) => f.name + ' ' + ci(f.curve[at])).join(' · ')}</p>
    </>
  )
}

function Summary({ d, roles }: { d: Result; roles: string[] }) {
  const { linear, quadratic, retained } = d
  const group = !!roles[3]
  const curvature = 'curvature' in quadratic && quadratic.curvature
  return (
    <>
      <p>
        {'warning' in linear ? (
          linear.warning
        ) : (
          <>
            {group ? 'Slope difference' : 'Mean slope'} per {roles[1]} ·{' '}
            <strong>{ci(linear.effect)}</strong>. Participant slope SD {fmt(linear.slopeSD)}.{' '}
          </>
        )}
        {'warning' in quadratic
          ? 'Quadratic model · ' + quadratic.warning
          : curvature && (
              <>
                {group ? 'Group difference in curvature' : 'Curvature'} (quadratic coefficient) ·{' '}
                {ci(curvature)}.{' '}
                {uncertain(curvature)
                  ? 'The interval includes zero, leaving curvature uncertain.'
                  : 'A straight line may miss changes in rate over time.'}
              </>
            )}
      </p>
      {d.cv && <CrossValidation cv={d.cv} />}
      {d.spline && (
        <p>
          <strong>Natural cubic spline</strong> ·{' '}
          {'warning' in d.spline ? (
            d.spline.warning
          ) : (
            <>
              Interior knots at {d.spline.knots.map(fmt).join(' and ')}.{' '}
              {group ? 'Group difference in change' : 'Mean change'} by the last time ·{' '}
              {ci(d.spline.curve[20])}.
            </>
          )}
        </p>
      )}
      <Profile result={d} roles={roles} />
      {d.impute && <Imputation result={d.impute} />}
      <p>
        <strong>Missing visits</strong> · {d.incomplete.toLocaleString()} participants had
        incomplete rows, including {d.empty.toLocaleString()} with no usable visits.{' '}
        {'warning' in retained ? (
          retained.warning
        ) : (
          <>
            Restricting the linear fit to {retained.people.toLocaleString()} people with complete
            recorded rows and both endpoints gives {ci(retained.effect)}.{' '}
            {'effect' in linear &&
              (linear.effect.estimate * retained.effect.estimate < 0
                ? 'The estimated direction reverses.'
                : uncertain(linear.effect) !== uncertain(retained.effect)
                  ? 'The intervals differ in whether they include zero.'
                  : uncertain(linear.effect)
                    ? 'Both intervals include zero.'
                    : 'The estimated direction is unchanged and both intervals exclude zero.')}
          </>
        )}
      </p>
    </>
  )
}

function CohortComparison({
  a,
  b,
  unit,
  group,
}: {
  a: Result
  b: Result
  unit: string
  group: boolean
}) {
  // Combine independent Wald interval half-widths on the same measurement scale.
  function compare(first: Interval, second: Interval, term: string) {
    const delta = second.estimate - first.estimate
    const half = Math.hypot(first.high - first.low, second.high - second.low) / 2
    const discordant = first.estimate * second.estimate < 0
    return (
      <p>
        {term} · {ci({ estimate: delta, low: delta - half, high: delta + half })}.{' '}
        {discordant ? 'The point estimates have opposite signs. ' : ''}
        {Math.abs(delta) <= half
          ? 'These data leave the difference uncertain.'
          : 'The interval excludes zero. Check measurement and population differences before transferring this estimate.'}
      </p>
    )
  }
  if (!('effect' in a.linear && 'effect' in b.linear)) return null
  const curveA = 'curvature' in a.quadratic && a.quadratic.curvature
  const curveB = 'curvature' in b.quadratic && b.quadratic.curvature
  return (
    <>
      <h4>Independent estimates · second cohort minus first</h4>
      {compare(
        a.linear.effect,
        b.linear.effect,
        (group ? 'Difference in group slopes' : 'Mean slope') + ' per ' + unit,
      )}
      {curveA &&
        curveB &&
        compare(
          curveA,
          curveB,
          (group ? 'Group contrast in quadratic coefficients' : 'Quadratic coefficient') +
            ' per ' +
            unit +
            '²',
        )}
      <p>
        These comparisons assume independent participants across files and common scales. Different
        follow-up windows can change a linear slope when the trajectory curves.
      </p>
    </>
  )
}

export function StreamTrajectory({ info, names }: { info: TrajectoryInfo; names: string[] }) {
  const { cohorts, validation, transfer, confirmation, proposal } = info.report!
  const roles = info.endpoints[0][0].roles
  return (
    <>
      <h3>Longitudinal investigation · {roles[0]}</h3>
      <p>
        Change over {roles[1]} within {roles[2]}
        {roles[3] ? ' by ' + roles[3] + ' (1 versus 0)' : ''}
        {roles.length > 4 ? ', adjusted for ' + roles.slice(4).join(', ') : ''}.
      </p>
      {proposal && !('warning' in proposal) && (
        <p>
          <strong>
            {proposal.selected === 'unchanged'
              ? 'Keep the original model.'
              : proposal.selected === 'offset'
                ? 'Proposed correction · constant offset.'
                : 'Proposed correction · offset and time trend.'}
          </strong>{' '}
          {proposal.selected === 'unchanged'
            ? proposal.reason
            : 'The correction reduced second-cohort error by at least 5% in participant folds. Its benefit still needs independent testing.'}{' '}
          To check the saved decision, ask “Test the correction on @” and select a fresh project
          file. Solvio will reproduce the decision from the pinned versions before opening that
          file.
        </p>
      )}
      {confirmation && (
        <ConfirmationCheck result={confirmation} names={names} grouped={!!roles[3]} />
      )}
      {validation && (
        <section>
          <h4>
            {confirmation
              ? 'Why the model was tested · first two cohorts'
              : 'Cross-cohort validation'}
          </h4>
          {transfer ? (
            <TransferCheck result={transfer} names={names} />
          ) : 'warning' in validation ? (
            <p>{validation.warning}</p>
          ) : (
            <p>
              Models trained on {names[0]} predicted {validation.used.toLocaleString()} of{' '}
              {validation.total.toLocaleString()} complete visits in {names[1]} within the training
              time range. Root mean squared error in {roles[0]} units was{' '}
              <strong>{fmt(validation.linear)} linear</strong> and{' '}
              <strong>{fmt(validation.quadratic)} quadratic</strong>.{' '}
              {validation.quadratic < validation.linear
                ? 'The curved model had lower observed prediction error.'
                : 'The curved model did not reduce observed prediction error.'}{' '}
              This comparison uses fixed population predictions before any recalibration. Each visit
              has equal weight. The difference has no uncertainty interval.
            </p>
          )}
          {!('warning' in validation) && (
            <CohortComparison
              a={cohorts[0].endpoints[0]}
              b={cohorts[1].endpoints[0]}
              group={!!roles[3]}
              unit={roles[1]}
            />
          )}
        </section>
      )}
      {cohorts.map((c, i) => (
        <section key={i}>
          <h4>
            {names[i]} · {validation ? (i ? 'Independent fit' : 'Training fit') : 'Random slopes'}
          </h4>
          <p>
            {c.complete.toLocaleString()} of {c.total.toLocaleString()} visits complete across{' '}
            {c.endpoints[0].participants.toLocaleString()} participants.
          </p>
          <Summary d={c.endpoints[0]} roles={roles} />
        </section>
      ))}
      <details>
        <summary>Methods and verified stages</summary>
        <p>
          Time models use restricted maximum likelihood with correlated participant intercepts and
          slopes and independent residuals. Grouped fits include group interactions with time terms.
          Curves show population change from the first observed time with pointwise normal 95%
          intervals. The retained subset requires observations at the earliest and latest times in
          each file. Visits absent from the files cannot be counted. These exploratory checks cannot
          establish why visits were missed or rule out dropout bias. Verify units, group coding and
          independence across cohorts.
        </p>
        {cohorts[0].endpoints[0].cv && (
          <p>
            The natural cubic spline uses knots at one and two thirds of each training window and a
            linear random slope. Five folds are assigned by hashing participant IDs. Training folds
            set the time scale and knots. Each observed visit counts equally towards population
            prediction error. Selecting the lowest error can make it optimistic. Score differences
            have no uncertainty interval. Missing outcome checks use a separate fit and cannot
            influence model selection. Imputation assumes missingness at random conditional on
            included variables and observed outcomes. It samples fixed effects and joint conditional
            outcomes with variance components held fixed, refits each completed dataset and pools
            changes with Rubin’s rules and normal intervals. It uses the most flexible stable model
            in spline, quadratic, linear order. Interpret as sensitivity analysis.
          </p>
        )}
        <ol>
          {info.verified.map((s, i) => (
            <li key={i}>
              {names[s.cohort]} · {s.stage.split(':')[1]} ·{' '}
              {s.usage
                ? s.usage.alias + ' · ' + fmt(s.usage.seconds) + ' s, checked on coordinator'
                : 'project coordinator'}
            </li>
          ))}
        </ol>
      </details>
    </>
  )
}

function CrossValidation({ cv }: { cv: Validation | Warning }) {
  return (
    <section>
      <h5>Participant cross-validation</h5>
      {'warning' in cv ? (
        <p>{cv.warning}</p>
      ) : (
        <>
          <p>
            {cv.people.toLocaleString()} people · {cv.visits.toLocaleString()} scored visits. Each
            person was held out once with all their visits.{' '}
            {cv.omitted > 0 &&
              cv.omitted.toLocaleString() +
                ' visits fell outside their training windows and were excluded from every model. '}{' '}
            Root mean squared error (RMSE) ·{' '}
            {Object.entries(cv.rmse).map(([k, v], index) => (
              <span key={k}>
                {index > 0 && ' · '}
                {k === cv.selected ? (
                  <strong>
                    {k} {fmt(v)}
                  </strong>
                ) : (
                  k + ' ' + fmt(v)
                )}
              </span>
            ))}
            .{' '}
            {Object.keys(cv.rmse).length > 1
              ? 'Lower is better.'
              : 'Only one model could be evaluated.'}{' '}
            {cv.excluded.length > 0 &&
              'Incomplete fold coverage or unstable fits excluded ' +
                cv.excluded.join(' and ') +
                '.'}
          </p>
          <details>
            <summary>Errors by fold</summary>
            {cv.folds.map((f, i) => (
              <p key={i}>
                Fold {i + 1} · {f.people.toLocaleString()} people · {f.visits.toLocaleString()}{' '}
                visits ·{' '}
                {Object.keys(cv.rmse)
                  .map((k) => k + ' ' + fmt(f.rmse[k]))
                  .join(' · ')}
              </p>
            ))}
          </details>
        </>
      )}
    </section>
  )
}

function Imputation({ result: r }: { result: Pooled | Warning }) {
  if ('warning' in r) return <p>Multiple imputation · {r.warning}</p>
  const final = r.curve[20]
  return (
    <p>
      <strong>Multiple imputation</strong> · {r.draws} completed datasets using the {r.kind} model.
      Filled {r.visits.toLocaleString()} recorded outcomes for {r.people.toLocaleString()} people
      with usable visits. At the last time, the change estimate went from {ci(r.observed)} to{' '}
      {ci(final)}.{' '}
      {final.estimate * r.observed.estimate < 0 ? 'The estimated direction reverses. ' : ''}
      {uncertain(r.observed) !== uncertain(final)
        ? 'The intervals differ in whether they include zero.'
        : uncertain(final)
          ? 'Both intervals include zero.'
          : 'Both intervals exclude zero.'}
    </p>
  )
}

function TransferCheck({ result: r, names }: { result: Transfer | Warning; names: string[] }) {
  if ('warning' in r) return <p>{r.warning}</p>
  const v = r.scores[r.selected]
  return (
    <>
      <p>
        The <strong>{r.selected}</strong> model selected on {names[0]} predicted{' '}
        {v.used.toLocaleString()} of {v.total.toLocaleString()} complete visits in {names[1]}{' '}
        without refitting. Root mean squared error went from <strong>{fmt(r.reference)}</strong> in
        participant cross-validation to <strong>{fmt(v.rmse)}</strong> in the second cohort.
      </p>
      {r.contrast && (
        <p>
          End-of-window change, second cohort minus first · <strong>{ci(r.contrast)}</strong>. For
          grouped fits this compares differences in change between arms.
        </p>
      )}
      <ul>
        {r.findings.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
      <p>
        {r.standardized !== null
          ? 'Weighting second-cohort visits to match training times gives RMSE ' +
            fmt(r.standardized) +
            '. '
          : 'Matching visit frequencies needs full training fold coverage and at least ten second-cohort observations at every training time. '}
        Average observed minus predicted · {fmt(v.bias)}
        {v.early !== null &&
          v.late !== null &&
          ' (early ' + fmt(v.early) + ', late ' + fmt(v.late) + ')'}
        . Subtracting this cohort’s mean error gives RMSE {fmt(v.centered)} as a diagnostic only.{' '}
        {r.local !== null &&
          v.total === v.used &&
          'Locally refitting the same model by participant folds gives RMSE ' + fmt(r.local) + '.'}
      </p>
      <p>
        Incomplete visits · {r.missing.map((x) => fmt(100 * x) + '%').join(' versus ')}.{' '}
        {r.shifts.map((s) => (
          <span key={s.role}>
            Mean {s.role} among evaluable participants · {fmt(s.source)} versus {fmt(s.target)}
            {s.standardized !== null && ' (shift ' + fmt(s.standardized) + ' SD)'}.{' '}
          </span>
        ))}
        These checks suggest possible explanations and cannot identify a cause.
      </p>
      <p>
        Frozen model RMSE in the second cohort ·{' '}
        {Object.entries(r.scores)
          .map(([k, s]) => k + ' ' + fmt(s.rmse))
          .join(' · ')}
        .
      </p>
    </>
  )
}

function ConfirmationCheck({
  result,
  names,
  grouped,
}: {
  result: Confirmation
  names: string[]
  grouped: boolean
}) {
  const { protocol: p, check: c, change, verdict } = result
  const rule = 'warning' in p ? undefined : p
  const applied = rule && rule.selected !== 'unchanged'
  const labels: Record<string, string> = {
    offset: 'Constant offset',
    drift: 'Offset and time trend',
    unchanged: 'Original model',
  }
  return (
    <section>
      <h4>Independent test · {names[2]}</h4>
      <p>
        <strong>{result.reason}</strong>
      </p>
      {c && (
        <>
          <p>
            {c.people.toLocaleString()} people · {c.visits.toLocaleString()} of{' '}
            {c.total.toLocaleString()} complete visits scored.{' '}
            {applied ? (
              <>
                RMSE {c.original > c.adjusted ? 'fell' : 'rose'} by {fmt(Math.abs(c.gain) * 100)}%.
                Paired reduction in mean squared error · {ci(c.reduction)}.
              </>
            ) : (
              <>Original model RMSE · {fmt(c.original)}.</>
            )}
          </p>
          {applied && (
            <svg
              viewBox="0 0 680 118"
              role="img"
              aria-label="Third cohort prediction error before and after correction"
              width="680"
              style={{ maxWidth: '100%', height: 'auto' }}
              fontSize="16"
              fill="#183654"
            >
              <rect width="680" height="118" rx="8" fill="white" />
              <text x="14" y="23" fontWeight="bold">
                Prediction error · lower RMSE is better
              </text>
              {[c.original, c.adjusted].map((value, i) => (
                <g key={i} transform={'translate(14 ' + (39 + 37 * i) + ')'}>
                  <text y="16">{i ? 'Corrected' : 'Original'}</text>
                  <rect
                    x="105"
                    width={(432 * value) / Math.max(c.original, c.adjusted)}
                    height="20"
                    rx="3"
                    fill={i ? '#156c73' : '#596598'}
                  />
                  <text x="648" y="16" textAnchor="end">
                    {fmt(value)}
                  </text>
                </g>
              ))}
            </svg>
          )}
        </>
      )}
      {change ? (
        <p>
          <strong>{grouped ? 'Group difference in change' : 'Mean change'}</strong> ·{' '}
          {ci(change.source)} in the first file and {ci(change.third)} in the third. Third minus
          first · {ci(change.difference)}.{' '}
          {uncertain(change.difference)
            ? 'The difference remains uncertain.'
            : 'The change estimates differ beyond their nominal 95% uncertainty.'}{' '}
          The prediction correction leaves these independent estimates unchanged.
        </p>
      ) : (
        verdict !== 'withheld' && (
          <p>
            The original and third cohort need matching observation windows and stable fits to
            compare end-of-window changes.
          </p>
        )
      )}
      {rule && (
        <details>
          <summary>Locked decision · {labels[rule.selected]}</summary>
          <p>
            Selected {rule.model.kind} on {names[0]}.{' '}
            {Object.keys(rule.strategies).length > 0 &&
              'Held-out RMSE in ' +
                names[1] +
                ' · ' +
                Object.entries(rule.strategies)
                  .map(([name, v]) => labels[name] + ' ' + fmt(v))
                  .join(' · ') +
                '. '}
            {applied && (
              <>
                Add {fmt(rule.coefficients[0])}
                {rule.selected === 'drift' &&
                  ' plus ' +
                    fmt(rule.coefficients[1]) +
                    ' × standardized time (center ' +
                    fmt(rule.model.scale[0]) +
                    ', scale ' +
                    fmt(rule.model.scale[1]) +
                    ')'}{' '}
                to the original prediction.{' '}
              </>
            )}
            Solvio locked the decision before reading the third file. The rule requires at least{' '}
            {fmt(rule.threshold * 100)}% lower RMSE in held-out participants in the second cohort
            and again in the third cohort. The third cohort must also have at least 30 participants,
            full time coverage and a positive lower bound for the paired mean squared error
            reduction. The normal interval clusters visits by participant and treats the predictions
            as fixed. Independence and common units require researcher verification.
          </p>
        </details>
      )}
    </section>
  )
}
