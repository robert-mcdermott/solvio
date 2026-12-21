import { fmtMixed as fmt, mixedPoint, fittedPoint, mixedSummary, type MixedFigure } from './mixed'
const colors = ['#006d77', '#a34818']
const short = (s: string, n = 32) => (s.length <= n ? s : s.slice(0, n - 1) + '…')
export function MixedPlot({
  figure: f,
  index,
  select,
}: {
  figure: MixedFigure
  index?: number
  select?: (i: number) => void
}) {
  const times = f.times,
    k = times.length
  const series = f.arms.map((g) => g.visits.map((v, i) => ({ ...mixedPoint(f, g, i), ...v })))
  const ys = series.flatMap((rows) => rows.flatMap((p) => [p.lower, p.upper, p.mean]))
  const lo = Math.min(...ys),
    hi = Math.max(...ys)
  const scale = 10 ** Math.floor(Math.log10((hi - lo) / 4 || 1))
  const step = scale * ([1, 2, 2.5, 5, 10].find((k) => k * scale >= (hi - lo) / 5) ?? 10)
  const min = step * Math.floor(lo / step),
    max = step * Math.ceil(hi / step)
  const count = Math.round((max - min) / step) + 1
  const x = (i: number) => 112 + (608 * (times[i] - times[0])) / (times[k - 1] - times[0])
  const y = (v: number) => 322 - (212 * (v - min)) / (max - min || 1)
  const tick: number[] = [0]
  for (let i = 1; i < k - 1; i++)
    if (x(i) - x(tick.at(-1)!) > 86 && x(k - 1) - x(i) > 86) tick.push(i)
  tick.push(k - 1)
  const active = index ?? 0
  return (
    <>
      <svg
        viewBox="0 0 810 526"
        width="100%"
        fontFamily="Arial, sans-serif"
        fontSize="15"
        fill="#203642"
        role="img"
        aria-label={'Fitted ' + f.outcome + ' trajectories with observed means and visit coverage'}
      >
        <title>
          {f.outcome} by {f.time} · fitted means and pointwise 95% intervals
        </title>
        <rect width="810" height="526" fill="white" rx={6} />
        <text x={22} y={31} fontWeight={700} fontSize={19}>
          {short(f.outcome, 58)}
        </text>
        <text x={22} y={56}>
          Lines show fitted means with pointwise 95% intervals. Symbols show observed means.
        </text>
        {Array.from({ length: count }, (_, i) => {
          const v = min + i * step
          return (
            <g key={i}>
              <path d={'M112 ' + y(v) + 'h608'} stroke="#d6dee4" />
              <text x={101} y={y(v) + 5} textAnchor="end">
                {fmt(v)}
              </text>
            </g>
          )
        })}
        <text x={22} y={362} fontWeight={700}>
          Observed at each visit (%)
        </text>
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <path d={'M112 ' + (454 - v * 0.68) + 'h608'} stroke="#d6dee4" />
            <text x={101} y={459 - v * 0.68} textAnchor="end">
              {v}
            </text>
          </g>
        ))}
        {tick.map((i) => (
          <text key={i} x={x(i)} y={482} textAnchor="middle">
            {fmt(times[i])}
          </text>
        ))}
        <text x={416} y={511} textAnchor="middle" fontWeight={700}>
          {short(f.time, 64)}
        </text>
        {f.arms.map((g, j) => {
          const points = series[j],
            color = colors[j],
            dash = j ? '7 4' : undefined
          const trace = (ys: number[]) => ys.map((v, i) => x(i) + ',' + v)
          const smooth = Array.from({ length: 101 }, (_, i) => fittedPoint(g, i / 100))
          const edge = (bound: 'lower' | 'upper') =>
            smooth.map((point, i) => 112 + (608 * i) / 100 + ',' + y(point[bound]))
          const band = edge('lower').concat(edge('upper').reverse())
          return (
            <g key={j} fill={color}>
              <g transform={'translate(' + (112 + j * 346) + ' 82)'}>
                <path d="M0 0h32" stroke={color} strokeWidth={3} strokeDasharray={dash} />
                <text x={42} y={5} fontWeight={700}>
                  {short(g.name, 25)} (n = {g.n})
                </text>
              </g>
              <polygon points={band.join(' ')} opacity={0.14} />
              {[points.map((p) => y(p.fit)), points.map((p) => 454 - (68 * p.n) / g.n)].map(
                (values, i) => (
                  <polyline
                    key={i}
                    points={trace(values).join(' ')}
                    fill="none"
                    stroke={color}
                    strokeWidth={2.6}
                    strokeDasharray={dash}
                  />
                ),
              )}
              {points.map((p, i) => {
                const id = j * k + i
                return (
                  <g
                    key={i}
                    onClick={select ? () => select(id) : undefined}
                    style={select ? { cursor: 'pointer' } : undefined}
                  >
                    <title>
                      {g.name} · {f.time} {times[i]} · {p.n}/{g.n} observed · mean {fmt(p.mean)} ·
                      fit {fmt(p.fit)}
                    </title>
                    {[y(p.mean), 454 - (68 * p.n) / g.n].map((cy, l) => (
                      <g key={l} transform={'translate(' + x(i) + ' ' + cy + ')'}>
                        {select && id === index && (
                          <circle r={9} fill="none" stroke={color} strokeWidth={2} />
                        )}
                        {j ? (
                          <path d="M0 -5 L5 0 0 5 -5 0Z" stroke="white" />
                        ) : (
                          <circle r={5} stroke="white" />
                        )}
                      </g>
                    ))}
                  </g>
                )
              })}
            </g>
          )
        })}
      </svg>
      {select && (
        <label>
          Inspect a measurement{' '}
          <select value={active} onChange={(e) => select(Number(e.target.value))}>
            {f.arms.flatMap((g, j) =>
              times.map((t, i) => (
                <option key={j * k + i} value={j * k + i}>
                  {g.name} · {f.time} {t} · {g.visits[i].n}/{g.n} recorded
                </option>
              )),
            )}
          </select>
        </label>
      )}
      <ShiftPlot figure={f} />
    </>
  )
}

function ShiftPlot({ figure: f }: { figure: MixedFigure }) {
  const { change, weight, effect } = mixedSummary(f)
  if (!weight) return null
  const span = weight * f.delta
  const min = Math.min(0, change - span),
    max = Math.max(0, change + span)
  const pos = (v: number) => 156 + (508 * (v - min)) / (max - min)
  const labels = ['Lower scenario', 'Model estimate', 'Upper scenario']
  const values = [change - span, change, change + span]
  return (
    <svg
      viewBox="0 0 810 298"
      width="100%"
      fontFamily="Arial, sans-serif"
      fontSize="15"
      fill="#203642"
      role="img"
      aria-label="Sensitivity of estimated change to missing final measurements"
    >
      <rect width="810" height="298" fill="white" rx={6} />
      <text x={22} y={32} fontWeight={700} fontSize={19}>
        Sensitivity to missing final outcomes
      </text>
      <text x={22} y={60}>
        {short(f.outcome, 29)} · {short(effect, 44)} change
      </text>
      <path d={'M' + pos(0) + ' 93v135'} stroke="#596e7a" strokeDasharray="4 4" />
      <text x={pos(0)} y={86} textAnchor="middle">
        0
      </text>
      {values.map((v, i) => {
        const color = i === 1 ? colors[0] : '#7552a1',
          y = 113 + 48 * i
        return (
          <g key={i}>
            <text x={144} y={y + 5} textAnchor="end">
              {labels[i]}
            </text>
            <path d={'M156 ' + y + 'h508'} stroke="#dce4e8" />
            <path d={'M' + pos(0) + ' ' + y + 'H' + pos(v)} stroke={color} strokeWidth={3} />
            <circle cx={pos(v)} cy={y} r={6} fill={color} />
            <text x={685} y={y + 5} fontWeight={700}>
              {fmt(v)}
            </text>
          </g>
        )
      })}
      <text x={22} y={252}>
        Missing final outcomes shifted by ±{fmt(f.delta)}
        {f.arms.length === 2 ? ' in opposite directions across groups' : ''}.
      </text>
      <text x={22} y={277}>
        Shift to reach zero · {fmt(Math.abs(change) / weight)} outcome units. Scenarios exclude
        sampling uncertainty.
      </text>
    </svg>
  )
}
