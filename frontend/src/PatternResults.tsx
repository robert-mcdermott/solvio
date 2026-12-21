import { useState } from 'react'
import { fit } from './PlotTools'
import { intervalText, numberText, type RegressionFigure } from './regression'
import { conclusion, patternName, withheld, type PatternCheck } from './patternChecks'

type Tested = Extract<PatternCheck, { test: unknown }>
const pText = (p: number) => (p < 0.0001 ? '<0.0001' : numberText(p))
const anchor = (p: Tested['points'][number], i: number) =>
  p.level !== undefined
    ? p.level + ' (n=' + p.count + ')'
    : (i ? 'Q3' : 'Q1') + ' = ' + numberText(p.at)

export function PatternPlot({ figure: f }: { figure: RegressionFigure }) {
  const c = f.comparison
  const rows = c?.checks?.filter((r): r is Tested => 'test' in r)
  if (!c || !rows?.length) return null
  const points = rows.flatMap((r) => r.points)
  const lo = Math.min(0, ...points.map((p) => p.lower)),
    hi = Math.max(0, ...points.map((p) => p.upper))
  const x = (v: number) => 190 + (195 * (v - lo)) / (hi - lo || 1)
  const bottom = 50 + rows.length * 82
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="100%"
      viewBox={'0 0 590 ' + (bottom + 32)}
      role="img"
      aria-label="Conditional primary effects and individual 95% intervals"
      fontFamily="Arial, sans-serif"
      fontSize={10}
      fill="#193442"
    >
      <rect width="590" height={bottom + 32} fill="white" />
      <text x={12} y={17} fontSize={13} fontWeight="bold">
        {fit(f.exposure + ' for ' + f.outcome, 566, 13)}
      </text>
      <text x={12} y={35}>
        Conditional {f.odds ? 'log-odds ' : ''}effects · individual 95% CI · n = {f.n}
      </text>
      <text x={404} y={35}>
        Estimate · Lower · Upper
      </text>
      <path d={'M' + x(0) + ' 40V' + bottom} stroke="#607781" strokeDasharray="3 3" />
      {rows.map((row, j) => {
        const y = 55 + 82 * j
        const name = patternName(row.target, c.candidates)
        return (
          <g key={row.target}>
            <text x={12} y={y} fontWeight="bold">
              {fit(name, 170, 10)}
            </text>
            <text x={404} y={y} fontWeight="bold">
              Holm p {pText(row.test.holm)}
            </text>
            {row.points.map((pt, i) => {
              const cy = y + 23 + 22 * i,
                color = i ? '#3d547a' : '#006c63'
              return (
                <g key={i}>
                  <title>{name + ' · ' + anchor(pt, i) + ' · ' + intervalText(pt)}</title>
                  <text x={22} y={cy + 3}>
                    {fit(anchor(pt, i), 159, 10)}
                  </text>
                  <line
                    x1={x(pt.lower)}
                    x2={x(pt.upper)}
                    y1={cy}
                    y2={cy}
                    stroke={color}
                    strokeWidth={2}
                  />
                  <circle cx={x(pt.estimate)} cy={cy} r={4} fill={color} />
                  <text x={404} y={cy + 3}>
                    {[pt.estimate, pt.lower, pt.upper]
                      .map((v) => String(+v.toPrecision(4)))
                      .join(' · ')}
                  </text>
                </g>
              )
            })}
          </g>
        )
      })}
      <path d={'M190 ' + bottom + 'h195'} stroke="#607781" />
      {[lo, (lo + hi) / 2, hi].map((v, i) => (
        <text key={i} x={x(v)} y={bottom + 14} textAnchor="middle">
          {numberText(v)}
        </text>
      ))}
    </svg>
  )
}

export function PatternResults({
  figure: f,
  interactive,
}: {
  figure: RegressionFigure
  interactive: boolean
}) {
  const [index, select] = useState(0)
  const c = f.comparison
  if (!c?.checks) return null
  const active = index < c.checks.length ? index : 0
  return (
    <section className="model-comparison" aria-label="Exploratory model checks">
      <h4>Does the association change?</h4>
      <p>
        Each check adds one term to the adjusted model. Compare the interaction directly. Different
        significance levels within groups cannot establish a difference between groups.
      </p>
      {c.checks.some((c) => 'test' in c) && (
        <>
          <PatternPlot figure={f} />
          <p>
            Effects are{' '}
            {f.odds ? 'on the log-odds scale (zero means no association)' : 'in outcome units'}.
            Numeric predictors show local slopes. Q1 and Q3 are evaluation points on a continuous
            scale. Two-level predictors show the contrast above.
          </p>
        </>
      )}
      {interactive && c.checks.length > 1 && (
        <label className="chart-controls">
          Inspect check
          <select value={active} onChange={(e) => select(Number(e.target.value))}>
            {c.checks.map((r, i) => (
              <option key={i} value={i}>
                {patternName(r.target, c.candidates)} ·{' '}
                {'reason' in r ? 'withheld' : 'Holm p ' + pText(r.test.holm)}
              </option>
            ))}
          </select>
        </label>
      )}
      {c.checks.map((r, i) => {
        if (interactive && i !== active) return null
        const name = patternName(r.target, c.candidates)
        return (
          <div key={i} aria-live={interactive ? 'polite' : undefined}>
            <h4>{name}</h4>
            {'reason' in r ? (
              <p>Withheld · {withheld[r.reason]}</p>
            ) : (
              <>
                <p>
                  <strong>{conclusion(r)}</strong> {r.target ? 'Product' : 'Squared'} coefficient{' '}
                  {intervalText(r.test)} · raw p {pText(r.test.p)} · Holm p {pText(r.test.holm)}.
                </p>
                {r.points.map((p, k) => (
                  <p key={k}>
                    {anchor(p, k)} · {intervalText(p)}
                  </p>
                ))}
                <p>
                  Omit highest Cook’s D from the additive fit ·{' '}
                  {r.deletion
                    ? intervalText(r.deletion) + ' · Holm p ' + pText(r.deletion.holm)
                    : 'Insufficient support or unstable refit.'}
                </p>
              </>
            )}
          </div>
        )
      })}
      <p>
        Holm correction counts all {c.checks.length} planned checks, including withheld tests.
        Intervals are pointwise. Results require independent confirmation.
      </p>
    </section>
  )
}
