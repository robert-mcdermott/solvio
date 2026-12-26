import { useState } from 'react'

type Interval = { estimate: number; low: number; high: number }
type Point = Interval & { time: number }
type Fit =
  | { warning: string }
  | { effect: Interval; curvature?: Interval; slopeSD: number; people: number; curve: Point[] }
type Result = {
  participants: number
  empty: number
  incomplete: number
  linear: Fit
  quadratic: Fit
  retained: Fit
}
export type TrajectoryInfo = {
  kind: 'trajectory' | 'trajectoryAuto'
  endpoints: { family: 'trajectory'; roles: string[] }[][]
  report?: {
    cohorts: { total: number; complete: number; endpoints: Result[] }[]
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
  const colors = ['#006b76', '#9e4510', '#5043ad']
  const fits = [result.linear, result.quadratic, result.retained].flatMap((f, i) =>
    'curve' in f ? [{ ...f, color: colors[i], name: ['Linear', 'Quadratic', 'Retained'][i] }] : [],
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
        viewBox="0 0 760 270"
        width="760"
        style={{ maxWidth: '100%', height: 'auto' }}
        fill="#183654"
        fontSize="14"
      >
        <rect width="760" height="270" fill="#fff" rx="8" />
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
              opacity=".11"
            />
            <path
              d={'M' + curve.map((p, i) => x(i) + ' ' + y(p.estimate)).join('L')}
              fill="none"
              stroke={color}
              strokeWidth="2.5"
              strokeDasharray={name === 'Linear' ? undefined : name === 'Retained' ? '2 4' : '9 4'}
            />
            <circle cx={x(at)} cy={y(curve[at].estimate)} r="4" fill={color} />
            <text x={433 + j * 107} y="24" fill={color} fontWeight="bold">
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
      <Profile result={d} roles={roles} />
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
  const { cohorts, validation } = info.report!
  const roles = info.endpoints[0][0].roles
  return (
    <>
      <h3>Longitudinal investigation · {roles[0]}</h3>
      <p>
        Change over {roles[1]} within {roles[2]}
        {roles[3] ? ' by ' + roles[3] + ' (1 versus 0)' : ''}
        {roles.length > 4 ? ', adjusted for ' + roles.slice(4).join(', ') : ''}.
      </p>
      {validation && (
        <section>
          <h4>Cross-cohort validation</h4>
          {'warning' in validation ? (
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
          Linear and quadratic time models use restricted maximum likelihood with correlated
          participant intercepts and slopes and independent residuals. Grouped fits include group
          interactions with time terms. Curves show population change from the first observed time
          with pointwise normal 95% intervals. The retained subset requires observations at the
          earliest and latest times in each file. Visits absent from the files cannot be counted.
          These exploratory checks cannot establish why visits were missed or rule out dropout bias.
          Verify units, group coding and independence across cohorts.
        </p>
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
