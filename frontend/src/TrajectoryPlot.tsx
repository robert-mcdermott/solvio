import { TrajectorySitesPlot } from './TrajectorySitesPlot'
import { scenarios, cvSummary } from './trajectoryChecks'
import { useState } from 'react'
import { fmt, selectedFit, trajectoryPoint, type Trajectory, type compare } from './trajectory'
import { modelName, parameters, meanAt, reasons, type Candidate } from './trajectoryFit'

const colors = ['#006d77', '#a34818']
const short = (s: string, n = 28) => (s.length <= n ? s : s.slice(0, n - 1) + '…')

export function TrajectoryPlot({
  figure: f,
  index,
  select,
  individuals,
}: {
  figure: Trajectory
  index?: number
  select?: (i: number) => void
  individuals?: ReturnType<typeof compare>['individuals']
}) {
  const [person, pick] = useState(0)
  const [alternative, setAlternative] = useState('')
  const winner = selectedFit(f)
  const fit = f.fits.find((v) => v.id === alternative) ?? winner
  const [shift, setShift] = useState(1)
  const ranges = f.check ? scenarios(f.check, winner) : []
  const cv = f.check && cvSummary(f.check.folds)
  const best = Math.min(...f.fits.map((v) => v.aic))
  const first = Math.min(...f.groups.map((g) => g.first)),
    last = Math.max(...f.groups.map((g) => g.last))
  const span = last - first
  const individual = individuals?.[person]
  return (
    <>
      {individual && individuals && (
        <label>
          Inspect a participant locally{' '}
          <select value={person} onChange={(e) => pick(+e.target.value)}>
            {individuals.map((t, i) => (
              <option key={i} value={i}>
                {t.id}
              </option>
            ))}
          </select>
          {winner.random.c > 0 && (
            <p>
              Estimated slope deviation from the group trend · {fmt((2 * individual.slope) / span)}{' '}
              per time unit. Estimates for participants with sparse data shrink toward the group
              trend.
            </p>
          )}
        </label>
      )}
      {select && (
        <label>
          Compare fitted curves{' '}
          <select value={fit.id} onChange={(e) => setAlternative(e.target.value)}>
            {f.fits.map((v) => (
              <option key={v.id} value={v.id}>
                {modelName(v.id)}
                {v === winner ? ' (selected)' : ''}
              </option>
            ))}
          </select>
        </label>
      )}
      <Curve f={f} fit={fit} first={first} span={span} individual={individual} />
      {individual && (
        <p>
          Dots show this participant’s measurements. The dark line includes their estimated random
          effects. Neither IDs nor individual curves are saved to chat.
        </p>
      )}
      {select && fit === winner && (
        <label>
          Inspect the selected trend{' '}
          <select value={index ?? 0} onChange={(e) => select(+e.target.value)}>
            {Array.from({ length: 11 * f.groups.length }, (_, i) => (
              <option key={i} value={i}>
                {trajectoryPoint(f, i).label}
              </option>
            ))}
          </select>
        </label>
      )}
      {fit !== winner && (
        <p>
          Preview only. Saved estimates, selections and exports still use {modelName(winner.id)}.
        </p>
      )}
      {fit === winner && f.transfer && (
        <TrajectorySitesPlot study={f.transfer} group={f.groups[1]?.name} />
      )}
      {fit === winner && f.pooled && (
        <table>
          <caption>Change over the common time range · 20 imputations</caption>
          <thead>
            <tr>
              <th scope="col">Assumption</th>
              <th scope="col">Estimate</th>
              <th scope="col">95% interval</th>
              <th scope="col">Includes zero</th>
            </tr>
          </thead>
          <tbody>
            {f.pooled.pooled.map((v, i) => (
              <tr key={i}>
                <th scope="row">{['Missing at random', 'Lower change', 'Higher change'][i]}</th>
                <td>{fmt(v.estimate)}</td>
                <td>
                  {fmt(v.lower)} to {fmt(v.upper)}
                </td>
                <td>{v.lower <= 0 && v.upper >= 0 ? 'Yes' : 'No'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {select && fit === winner && ranges.length > 0 && (
        <details>
          <summary>Could missing visits change the direction?</summary>
          <label>
            Maximum shift per group and pattern · {shift.toFixed(1)} residual SD (
            {fmt(shift * Math.sqrt(winner.noise))} outcome units)
            <input
              aria-label="Maximum shift in residual SD"
              type="range"
              min={0}
              max={3}
              step={0.1}
              value={shift}
              onChange={(e) => setShift(+e.target.value)}
            />
          </label>
          <div aria-live="polite">
            {ranges.map(({ name, width }) => (
              <p key={name}>
                {name} · {fmt(f.effect - shift * width)} to {fmt(f.effect + shift * width)} ·{' '}
                {Math.abs(f.effect) <= shift * width ? 'Includes zero' : 'Direction holds'}
              </p>
            ))}
          </div>
          <p>These ranges apply to the estimated change. The report keeps the one SD comparison.</p>
        </details>
      )}
      {!individual && (
        <div style={{ overflowX: 'auto' }}>
          <table>
            <caption>Maximum likelihood · smaller AIC indicates better relative fit</caption>
            <thead>
              <tr>
                <th scope="col">Model</th>
                <th scope="col">Parameters</th>
                <th scope="col">AIC</th>
                <th scope="col">Δ AIC</th>
                {cv && <th scope="col">Held-out RMSE</th>}
              </tr>
            </thead>
            <tbody>
              {f.fits
                .slice()
                .sort((a, b) => a.aic - b.aic)
                .map((v) => (
                  <tr key={v.id}>
                    <th scope="row">
                      {modelName(v.id)}
                      {v === winner ? ' · Selected' : ''}
                    </th>
                    <td>{parameters(v)}</td>
                    <td>{v.aic.toFixed(2)}</td>
                    <td>{(v.aic - best).toFixed(2)}</td>
                    {cv && (
                      <td>{cv.scores.has(v.id) ? fmt(cv.scores.get(v.id)!) : 'Unavailable'}</td>
                    )}
                  </tr>
                ))}
              {f.skipped.map((v) => (
                <tr key={v.id}>
                  <th scope="row">{modelName(v.id)}</th>
                  <td colSpan={cv ? 4 : 3}>{reasons[v.reason]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function Curve({
  f,
  fit,
  first,
  span,
  individual,
}: {
  f: Trajectory
  fit: Candidate
  first: number
  span: number
  individual?: ReturnType<typeof compare>['individuals'][number]
}) {
  const u = (t: number) => (2 * (t - first)) / span - 1
  const x = (t: number) => 105 + (630 * (t - first)) / span
  const lines = f.groups.map((g, j) =>
    Array.from({ length: 101 }, (_, i) => {
      const t = g.first + ((g.last - g.first) * i) / 100
      const { mean, half } = meanAt(fit, j, u(t))
      return { t, v: f.center + mean, half }
    }),
  )
  const conditional = individual
    ? Array.from({ length: 101 }, (_, i) => {
        const t =
          individual.values[0][0] +
          ((individual.values.at(-1)![0] - individual.values[0][0]) * i) / 100
        return {
          t,
          v:
            f.center +
            meanAt(fit, individual.arm, u(t)).mean +
            individual.base +
            individual.slope * u(t),
        }
      })
    : []
  const timeScale = 10 ** Math.floor(Math.log10(span / 4))
  const stride = timeScale * ([1, 2, 2.5, 5, 10].find((k) => k * timeScale >= span / 6) ?? 10)
  const start = Math.ceil(first / stride)
  const ticks = Array.from(
    { length: Math.floor((first + span) / stride) - start + 1 },
    (_, i) => (i + start) * stride,
  )
  const values = lines
    .flatMap((l) => l.flatMap((p) => [p.v - p.half, p.v + p.half]))
    .concat(
      conditional.map((p) => p.v),
      individual?.values.map((v) => v[1]) ?? [],
    )
  const min = Math.min(...values),
    max = Math.max(...values)
  const scale = 10 ** Math.floor(Math.log10((max - min) / 4 || 1))
  const step = scale * ([1, 2, 2.5, 5, 10].find((k) => k * scale >= (max - min) / 5) ?? 10)
  const low = Math.floor(min / step) * step,
    high = Math.ceil(max / step) * step
  const y = (v: number) => 362 - (246 * (v - low)) / (high - low || 1)
  const path = (points: { t: number; v: number }[]) =>
    points.map((p) => x(p.t) + ',' + y(p.v)).join(' ')
  return (
    <svg
      viewBox="0 0 810 452"
      width="100%"
      fontFamily="Arial,sans-serif"
      fontSize={15}
      fill="#203642"
      role="img"
      aria-label={f.outcome + ' over ' + f.time + ' with 95% pointwise confidence bands'}
    >
      <rect width={810} height={452} fill="white" rx={6} />
      <text x={24} y={31} fontWeight={700} fontSize={19}>
        {short(f.outcome, 61)}
      </text>
      <text x={24} y={58}>
        {modelName(fit.id)} · population means with pointwise 95% intervals
      </text>
      {Array.from({ length: Math.round((high - low) / step) + 1 }, (_, i) => {
        const v = low + i * step
        return (
          <g key={i}>
            <path d={'M105 ' + y(v) + 'H735'} stroke="#d6dee4" />
            <text x={93} y={y(v) + 5} textAnchor="end">
              {fmt(v)}
            </text>
          </g>
        )
      })}
      {ticks.map((t) => (
        <text key={t} x={x(t)} y={388} textAnchor="middle">
          {fmt(t)}
        </text>
      ))}
      <text x={420} y={425} textAnchor="middle" fontWeight={700}>
        {short(f.time, 61)}
      </text>
      {lines.map((line, i) => {
        const g = f.groups[i],
          color = colors[i],
          dash = i ? '7 4' : undefined
        const band = line
          .map((p) => ({ ...p, v: p.v + p.half }))
          .concat(line.map((p) => ({ ...p, v: p.v - p.half })).reverse())
        return (
          <g key={i} fill={color}>
            <g transform={'translate(' + (102 + 342 * i) + ' 86)'}>
              <path d="M0 0h30" stroke={color} strokeWidth={3} strokeDasharray={dash} />
              <text x={39} y={5} fontWeight="bold">
                {short(g.name)} (n = {g.n})
              </text>
            </g>
            <polygon points={path(band)} opacity=".16" />
            <polyline
              points={path(line)}
              fill="none"
              stroke={color}
              strokeWidth={3}
              strokeDasharray={dash}
            />
          </g>
        )
      })}
      {individual && (
        <g>
          <polyline points={path(conditional)} stroke="#3f314a" strokeWidth={2.2} fill="none" />
          {individual.values.map(([t, v]) => (
            <circle key={t} cx={x(t)} cy={y(v)} r={4.5} fill="#3f314a" stroke="white">
              <title>
                {fmt(t)} · {fmt(v)}
              </title>
            </circle>
          ))}
        </g>
      )}
    </svg>
  )
}
