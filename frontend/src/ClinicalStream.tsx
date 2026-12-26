import { StreamTrajectory, type TrajectoryInfo } from './StreamTrajectory'
import { useState } from 'react'
import { EndpointReport, type EndpointSpec, type EndpointResult } from './EndpointReport'
import { AdjustedPlot } from './AdjustedPlot'

type Interval = { estimate: number; low: number; high: number }
type Fit = { effect?: Interval; warning?: string }
type KM = { curve: number[][]; n: number; median: number | null; events: number }
type ClinicalCohort = {
  complete: number
  total: number
  participants?: number
  threeVisits?: number
  risk?: Fit & { counts: [number, number][]; risks: number[] }
  odds?: Fit
  adjusted?: Fit
  survival0?: KM
  survival1?: KM
  logrank?: { chi?: number; p?: number; warning?: string }
  trajectory?: Fit & { n: number }
  endpoints?: Fit
}
export type ClinicalInfo =
  | TrajectoryInfo
  | ({
      verified: { stage: string; cohort: number; usage?: { alias: string; seconds: number } }[]
      stageCount: number
    } & (
      | { kind: 'survival' | 'binary' | 'longitudinal'; report?: { cohorts: ClinicalCohort[] } }
      | {
          kind: 'cox' | 'mixed' | 'outcomes'
          endpoints: EndpointSpec[][]
          report?: { cohorts: { total: number; complete: number; endpoints: EndpointResult[] }[] }
        }
    ))

const fmt = (x: number) => String(+x.toPrecision(5))
const ci = (e: Interval) => fmt(e.estimate) + ' (' + fmt(e.low) + ' to ' + fmt(e.high) + ')'

function Survival({ c, roles }: { c: ClinicalCohort; roles: string[] }) {
  const groups = c.survival1 ? [c.survival0!, c.survival1] : [c.survival0!]
  const times = [...new Set(groups.flatMap((g) => g.curve.map((r) => r[0])))].sort((a, b) => a - b)
  const [at, set] = useState(0)
  const time = times[at]
  const max = times.at(-1)!
  const x = (v: number) => 56 + 644 * (max ? v / max : 0)
  const y = (v: number) => 214 - 190 * v
  return (
    <>
      <svg
        viewBox="0 0 760 265"
        width="760"
        style={{ maxWidth: '100%', height: 'auto' }}
        role="img"
        aria-label="Kaplan–Meier survival by follow-up time"
        fill="#183654"
        fontSize="14"
      >
        <rect width="760" height="265" fill="white" />
        {[0, 0.25, 0.5, 0.75, 1].map((p) => (
          <g key={p}>
            <text x="49" y={y(p) + 5} textAnchor="end">
              {p * 100}%
            </text>
            <path d={'M56 ' + y(p) + 'H700'} stroke="#dde6eb" />
            {max > 0 && (
              <text textAnchor="middle" x={x(max * p)} y="236">
                {fmt(max * p)}
              </text>
            )}
          </g>
        ))}
        {groups.map((g, i) => (
          <path
            key={i}
            fill="none"
            stroke={i ? '#a0410e' : '#006c76'}
            strokeWidth="2.5"
            strokeDasharray={i ? '7 3' : undefined}
            d={'M56 24' + g.curve.map(([t, p]) => 'H' + x(t) + 'V' + y(p)).join('')}
          />
        ))}
        <text x="378" y="258" textAnchor="middle">
          {roles[0]}
        </text>
      </svg>
      {groups.map((g, i) => (
        <p key={i}>
          {groups.length === 2 && (
            <strong>
              {roles[2]} = {i} · {i ? 'dashed' : 'solid'} ·{' '}
            </strong>
          )}
          {g.events.toLocaleString()} events among {g.n.toLocaleString()}. Median survival{' '}
          {g.median === null ? 'not reached' : fmt(g.median)}.
        </p>
      ))}
      {c.logrank && (
        <p>
          {c.logrank.warning ??
            'Log-rank χ² = ' +
              fmt(c.logrank.chi!) +
              ' (1 df), ' +
              (c.logrank.p! < 0.0001 ? 'p < 0.0001' : 'p = ' + fmt(c.logrank.p!)) +
              '.'}
        </p>
      )}
      <label>
        Inspect {roles[0]} = {fmt(time)}{' '}
        <input
          type="range"
          min="0"
          max={times.length - 1}
          value={at}
          onChange={(e) => set(+e.target.value)}
        />
      </label>
      {groups.map((g, i) => {
        const row = g.curve.find((r) => r[0] >= time)
        const last = g.curve.filter((r) => r[0] <= time).at(-1)
        return (
          <p key={i}>
            {groups.length === 2 ? roles[2] + ' = ' + i + ' · ' : ''}
            {row
              ? fmt(100 * (last?.[1] ?? 1)) +
                '% survival · ' +
                row[2].toLocaleString() +
                ' at risk immediately before this time.'
              : 'Beyond observed follow-up.'}
          </p>
        )
      })}
    </>
  )
}

function Effects({ c, roles }: { c: ClinicalCohort; roles: string[] }) {
  const [picked, select] = useState(0)
  const entries: [string, Fit | undefined][] = c.risk
    ? [
        ['Crude', c.odds],
        ['Adjusted', c.adjusted],
      ]
    : [
        ['All visits', c.trajectory],
        ['First and last', c.endpoints],
      ]
  const estimates = entries.flatMap(([label, m]) => (m?.effect ? [{ label, ...m.effect }] : []))
  const selected = estimates[picked]
  const reference = c.risk ? 1 : 0
  return (
    <>
      {c.risk && (
        <>
          {c.risk.counts.map(([n, y], i) => (
            <p key={i}>
              {roles[1]} = {i} · {y.toLocaleString()} of {n.toLocaleString()} with {roles[0]} = 1 (
              {fmt(100 * c.risk!.risks[i])}%).
            </p>
          ))}
          {c.risk.effect && (
            <p>Risk difference (1 minus 0) · {ci(c.risk.effect)} on the probability scale.</p>
          )}
          {c.adjusted && <p>Adjusted for {roles.slice(2).join(', ')}.</p>}
        </>
      )}
      {c.trajectory && (
        <p>
          Mean change in {roles[0]} per unit of {roles[1]} across {c.trajectory.n.toLocaleString()}{' '}
          of {c.participants!.toLocaleString()} participants. {c.threeVisits!.toLocaleString()} had
          at least three observed visits. Participants with fewer than two observations were
          excluded.
        </p>
      )}
      {entries.map(([label, m]) => m?.warning && <p key={label}>{m.warning}</p>)}
      {selected && (
        <>
          <AdjustedPlot
            chart={{
              title: 'Estimates',
              axis: c.risk ? 'Odds ratio' : 'Mean slope',
              synthetic: false,
              rows: estimates.map((e) => ({ label: e.label, value: e.estimate })),
              bounds: estimates.map((e) => [e.low, e.high]),
            }}
            picked={picked}
            select={select}
          />
          <p>
            {selected.label} · {ci(selected)}
          </p>
          {estimates.length === 2 &&
            (estimates[0].estimate - reference) * (estimates[1].estimate - reference) < 0 && (
              <p>
                The estimated direction reversed. The conclusion is sensitive to{' '}
                {c.risk ? 'covariate adjustment' : 'which visits are used'}.
              </p>
            )}
        </>
      )}
    </>
  )
}

function isTrajectory(info: ClinicalInfo): info is TrajectoryInfo {
  return info.kind === 'trajectory' || info.kind === 'trajectoryAuto'
}

export function ClinicalResults({
  info,
  roles,
  names,
}: {
  info: ClinicalInfo
  roles: string[]
  names: string[]
}) {
  if (isTrajectory(info)) return <StreamTrajectory info={info} names={names} />
  if ('endpoints' in info) return <EndpointReport info={info} names={names} />
  return (
    <>
      <h3>
        {info.kind === 'survival'
          ? 'Kaplan–Meier survival'
          : info.kind === 'binary'
            ? 'Binary outcome · ' + roles[0]
            : 'Within-participant change · ' + roles[0]}
      </h3>
      {info.report!.cohorts.map((c, i) => (
        <section key={i}>
          <strong>{names[i]}</strong>
          <p>
            {c.complete.toLocaleString()} of {c.total.toLocaleString()} records complete.{' '}
            {(c.total - c.complete).toLocaleString()} excluded for missing values.
          </p>
          {c.survival0 ? <Survival c={c} roles={roles} /> : <Effects c={c} roles={roles} />}
        </section>
      ))}
      <details>
        <summary>Methods and verified stages</summary>
        <p>
          {info.kind === 'survival'
            ? 'Right-censored records, 1 for events and 0 for censoring. Events precede censoring at tied times. Median is the first time survival reaches or falls below 50%. Assumes independent censoring and one record per participant.'
            : info.kind === 'binary'
              ? 'Arm 1 versus 0 on the same complete records. Approximate 95% Wald intervals for the risk difference and log odds ratio. Adjustment uses grouped binomial logistic regression with numeric main effects. Assumes independent records.'
              : 'Equal-weight mean of individual least-squares slopes at recorded times, compared with individual first-to-last slopes. Approximate 95% normal intervals use between-participant variability. Missing visits and informative dropout can bias both estimates.'}{' '}
          Cohorts are analyzed separately. These estimates do not establish causation.
        </p>
        <ol>
          {info.verified.map((v, i) => (
            <li key={i}>
              {names[v.cohort]} · {v.stage} ·{' '}
              {v.usage
                ? v.usage.alias + ' · ' + fmt(v.usage.seconds) + ' s, checked on coordinator'
                : 'project coordinator'}
            </li>
          ))}
        </ol>
      </details>
    </>
  )
}
