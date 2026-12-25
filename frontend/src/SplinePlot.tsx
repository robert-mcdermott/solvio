import { explanationSummary } from './splineExplanations'
import type { AdjustedPlan } from './adjustedCohorts'
import { useState } from 'react'
import type { SplineCurve } from './cohortSpline'

const fmt = (v: number) => String(+v.toPrecision(4))
const short = (v: string, n: number) => (v.length > n ? v.slice(0, n - 1) + '…' : v)
const teal = '#006c76',
  orange = '#a0410e'

export function SplinePlot({
  curve,
  active,
  select,
}: {
  curve: SplineCurve
  active?: number
  select?: (i: number) => void
}) {
  const { points } = curve
  const ys = points.flatMap((p) => [p[1], p[3], p[4]])
  const min = Math.min(...ys),
    max = Math.max(...ys)
  const X = (i: number) => 96 + 15.5 * i
  const Y = (v: number) => 258 - (189 * (v - min)) / (max - min || 1)
  const path = (k: number) => points.map((p, i) => X(i) + ',' + Y(p[k]))
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="760"
      height="320"
      viewBox="0 0 760 320"
      style={{ maxWidth: '100%', height: 'auto' }}
      role="img"
      aria-label={'Adjusted predictions for ' + curve.y + ' by ' + curve.x + ' in A'}
      fontFamily="Arial,sans-serif"
      fill="#19354a"
      fontSize="15"
    >
      <rect width="760" height="320" fill="white" rx="8" />
      <text x="14" y="24" fontWeight="bold">
        Predicted {short(curve.y, 42)} · training cohort A
      </text>
      <path d="M96 46h32" stroke={teal} strokeWidth="3" />
      <text x="136" y="51">
        Spline and pointwise 95% CI
      </text>
      <path d="M448 46h32" stroke={orange} strokeDasharray="6 4" strokeWidth="3" />
      <text x="488" y="51">
        Additive model
      </text>
      {[0, 0.25, 0.5, 0.75, 1].map((v, i) => {
        const t = min + v * (max - min)
        return (
          <g key={i}>
            <line x1="96" x2="716" y1={Y(t)} y2={Y(t)} stroke="#d1dee5" />
            <text x="87" y={Y(t) + 5} textAnchor="end">
              {fmt(t)}
            </text>
            <text x={X(i * 10)} y="280" textAnchor="middle">
              {fmt(points[i * 10][0])}
            </text>
          </g>
        )
      })}
      <text x="406" y="307" textAnchor="middle">
        {curve.x}
      </text>
      <polygon points={[...path(3), ...path(4).reverse()].join(' ')} fill={teal} opacity=".14" />
      <polyline
        points={path(1).join(' ')}
        stroke={orange}
        fill="none"
        strokeWidth="2.5"
        strokeDasharray="7 4"
      />
      <polyline points={path(2).join(' ')} stroke={teal} fill="none" strokeWidth="3" />
      {active !== undefined && (
        <g>
          <line
            x1={X(active)}
            x2={X(active)}
            y1="69"
            y2="258"
            stroke="#19354a"
            strokeDasharray="3 3"
          />
          {[1, 2].map((j) => (
            <circle
              key={j}
              cx={X(active)}
              cy={Y(points[active][j])}
              r="5"
              fill={j === 1 ? orange : teal}
              stroke="#fff"
            />
          ))}
        </g>
      )}
      {select &&
        points.map((_, i) => (
          <rect
            key={i}
            x={X(i) - 7.75}
            width="15.5"
            y="65"
            height="200"
            fill="transparent"
            style={{ cursor: 'crosshair' }}
            onPointerEnter={() => select(i)}
            onClick={() => select(i)}
          />
        ))}
    </svg>
  )
}

export function SplineResults({
  curve,
  text,
  plan,
  preview,
}: {
  plan: AdjustedPlan
  curve: SplineCurve | 'unavailable'
  text: string
  preview?: boolean
}) {
  const [index, set] = useState(20)
  const lines = text.split('\n')
  const start = lines.findIndex((line) =>
    /^Prediction (?:in cohort B|on a reused population)$/.test(line),
  )
  if (start < 0) return null
  if (curve === 'unavailable') return <p>{lines[start + 1]}</p>
  const proposal = lines.indexOf('Proposed correction')
  const evaluation = lines.indexOf('Test in cohort C')
  const why = lines.indexOf('Why performance changed')
  const hypotheses = lines.indexOf('Competing explanations')
  const [x, line, value, low, high] = curve.points[index]
  const detail =
    curve.x +
    ' ' +
    fmt(x) +
    ' · Spline ' +
    fmt(value) +
    ' (95% CI ' +
    fmt(low) +
    ' to ' +
    fmt(high) +
    ') · Additive ' +
    fmt(line)
  return (
    <div>
      {evaluation >= 0 && (
        <>
          <h4>Test in cohort C</h4>
          <p>
            <strong>{lines[evaluation + 1]}</strong>
          </p>
          <p>{lines[evaluation + 2]}</p>
          <p>{lines[evaluation + 3]}</p>
          <small>{lines[evaluation + 4]}</small>
        </>
      )}
      <h4>
        {lines[start].includes('reused')
          ? 'Exploratory comparison with cohort B'
          : 'Does the curve hold up in cohort B?'}
      </h4>
      <p>
        <strong>{lines[start + 1]}</strong>
      </p>
      <p>{lines[start + 2]}</p>
      <SplinePlot
        curve={curve}
        active={preview ? undefined : index}
        select={preview ? undefined : set}
      />
      {!preview && (
        <>
          <input
            type="range"
            style={{ width: '100%' }}
            min="0"
            max="40"
            aria-label="Explore adjusted predictions"
            aria-valuetext={detail}
            value={index}
            onChange={(e) => set(+e.target.value)}
          />
          <p>{detail}</p>
        </>
      )}
      <small>
        Original fits in A, averaged over A’s adjustment profiles. Lower error is better.
      </small>
      <p>{lines[start + 3]}</p>
      {why >= 0 && (
        <>
          {proposal >= 0 && (
            <p>
              <strong>{evaluation >= 0 ? 'Selected in B' : 'Proposed correction'} · </strong>
              {lines[proposal + 1]}
            </p>
          )}
          <details>
            <summary>Population, measurement and model checks</summary>
            {lines
              .slice(why + 1, hypotheses >= 0 ? hypotheses : start)
              .filter(
                (line) =>
                  line !== 'Proposed correction' &&
                  !line.startsWith('To test the saved choice') &&
                  line !== lines[proposal + 1],
              )
              .map((line, i) => (
                <p key={i}>{line}</p>
              ))}
          </details>
          {hypotheses >= 0 && (
            <section aria-label="Competing explanations">
              <h4>{evaluation >= 0 ? 'Which patterns recurred in C?' : 'What to test in C'}</h4>
              {plan.probes && (
                <ul>
                  {explanationSummary(plan.probes, plan.assessment).map((note, i) => (
                    <li key={i}>{note}</li>
                  ))}
                </ul>
              )}
              <details>
                <summary>Estimates and uncertainty</summary>
                {lines.slice(hypotheses + 1, start).map((line, i) => (
                  <p key={i}>{line}</p>
                ))}
              </details>
              <small>
                Ask “Compare these explanations with published evidence” to investigate them in
                PubMed.
              </small>
            </section>
          )}
          {proposal >= 0 && evaluation < 0 && (
            <p>
              To test this choice, type <strong>Test the correction on</strong> and select a fresh
              file with <strong>@</strong>.
            </p>
          )}
        </>
      )}
    </div>
  )
}
