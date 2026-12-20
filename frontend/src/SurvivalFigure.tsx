import { bandAt } from './curveChecks'
import { adjustedAt, type Adjusted } from './competingModels'
import { memo, useMemo } from 'react'
import {
  atTime,
  endTime,
  medianPlateau,
  riskTicks,
  type Curve,
  type SurvivalReport,
} from './survival'

const colors = ['#086e68', '#9e4619', '#454db1', '#88266b']
const dash = [undefined, '8 4', '3 4', '10 4 2 4']
const left = 154,
  right = 849,
  top = 127,
  bottom = 367
const y = (s: number) => top + (1 - s) * (bottom - top)
const x = (t: number, max: number) => left + (right - left) * (t / max)
function paths(c: Curve, max: number) {
  let line = 'M' + left + ' ' + (c.steps[0].incidence ? bottom : top),
    marks = '',
    band = ''
  for (const [i, s] of c.steps.entries()) {
    const u = x(s.time, max),
      v = y(s.incidence?.target ?? s.survival)
    line += 'H' + u + 'V' + v
    if (s.censored) marks += 'M' + (u - 4) + ' ' + v + 'h8m-4 -5v10'
    if (s.lower !== null && s.upper !== null && i + 1 < c.steps.length) {
      band +=
        'M' +
        u +
        ' ' +
        y(s.lower) +
        'H' +
        x(c.steps[i + 1].time, max) +
        'V' +
        y(s.upper) +
        'H' +
        u +
        'Z'
    }
  }
  return { line, marks, band }
}
type Props = {
  report: Pick<SurvivalReport, 'curves' | 'synthetic'> & {
    plan: Pick<SurvivalReport['plan'], 'endpoint' | 'origin' | 'unit'>
  }
  adjusted?: Adjusted
  bands: boolean
  time?: number
  inspect?: (t: number) => void
}
export const SurvivalFigure = memo(function SurvivalFigure({
  report,
  adjusted,
  bands,
  time,
  inspect,
}: Props) {
  const { curves, plan } = report
  const aj = !!curves[0].steps[0].incidence
  const max = endTime(curves)
  const ticks = riskTicks(max)
  const height = 492 + curves.length * 26
  const plots = useMemo(
    () =>
      curves.map((c, i) => {
        if (!adjusted) return paths(c, max)
        const line =
          'M' +
          left +
          ' ' +
          bottom +
          adjusted.values[i].map((v, j) => 'H' + x(adjusted.times[j], max) + 'V' + y(v)).join('') +
          'H' +
          x(c.steps[c.steps.length - 1].time, max)
        const band = adjusted.values[i]
          .map((v, j) => {
            const t = adjusted.times[j],
              limits = bandAt(adjusted, t, v)
            if (!limits) return ''
            const stop = Math.min(adjusted.times[j + 1] ?? max, adjusted.checks!.through!)
            return (
              'M' +
              x(t, max) +
              ' ' +
              y(limits[0]) +
              'H' +
              x(stop, max) +
              'V' +
              y(limits[1]) +
              'H' +
              x(t, max) +
              'Z'
            )
          })
          .join('')
        return { line, marks: '', band }
      }),
    [curves, max, adjusted],
  )
  const title = plan.endpoint + ' · ' + plan.unit + ' from ' + plan.origin
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="175mm"
      height={(175 * height) / 900 + 'mm'}
      viewBox={'0 0 900 ' + height}
      fontFamily="Arial, sans-serif"
      fill="#1b3649"
      fontSize="15"
      role="img"
      aria-label={
        (adjusted
          ? 'Standardized cumulative incidence for '
          : aj
            ? 'Cumulative incidence for '
            : 'Kaplan–Meier curves for ') + title
      }
      onClick={
        inspect
          ? (e) => {
              const matrix = e.currentTarget.getScreenCTM()
              if (!matrix) return
              const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
              if (p.x >= left - 4 && p.x <= right + 4 && p.y >= top && p.y <= bottom + 26)
                inspect(Math.max(0, Math.min(1, (p.x - left) / (right - left))) * max)
            }
          : undefined
      }
    >
      <title>{title}</title>
      <desc>
        {adjusted ? (
          'Fine–Gray predictions averaged over the pooled baseline profiles.'
        ) : aj ? (
          'Aalen–Johansen estimates of target cumulative incidence.'
        ) : (
          <>
            {curves
              .map(
                (c) =>
                  c.name +
                  ' · ' +
                  c.n +
                  ' participants, ' +
                  c.events +
                  ' events, median ' +
                  (c.median ?? 'not reached'),
              )
              .join('. ')}
            . Median is the first time estimated survival reaches 50% or less.{' '}
            {curves
              .map((c) => medianPlateau(c, plan.unit))
              .filter(Boolean)
              .join(' ')}
          </>
        )}
      </desc>
      <rect width="900" height={height} fill="white" />
      <text x="26" y="25" fill="#067266" fontWeight="bold" letterSpacing="1.4" fontSize="13">
        {report.synthetic ? 'SYNTHETIC EXAMPLE  /  ' : ''}
        {adjusted ? 'FINE–GRAY  /  STANDARDIZED INCIDENCE' : aj ? 'AALEN–JOHANSEN' : 'KAPLAN–MEIER'}
      </text>
      <text x="26" y="54" fontSize={Math.min(23, 840 / plan.endpoint.length)} fontWeight="bold">
        {plan.endpoint}
      </text>
      <text x="26" y="81" fill="#506576">
        {'Time from ' + plan.origin + ' (' + plan.unit + ')'}
      </text>
      <text x="26" y="110" fontWeight="bold" fontSize="14">
        {aj ? 'Cumulative incidence' : 'Survival'}
      </text>
      <text x="849" y="110" textAnchor="end" fill="#506576" fontSize="14">
        {adjusted
          ? bands && adjusted.checks?.through != null
            ? '95% simultaneous band through ' + adjusted.checks.through + ' ' + plan.unit
            : 'Pooled baseline profiles · point estimates only'
          : (bands ? 'Shading = pointwise 95% CI     ·     ' : '') + '+ Censored'}
      </text>
      {[1, 0.75, 0.5, 0.25, 0].map((s) => (
        <g key={s}>
          <text x={left - 14} y={y(s) + 5} textAnchor="end">
            {100 * s + '%'}
          </text>
          <path
            d={'M' + left + ' ' + y(s) + 'H' + right}
            stroke={s === 0.5 ? '#95a6b1' : '#dfe6ea'}
            strokeDasharray={s === 0.5 ? '5 4' : undefined}
          />
        </g>
      ))}
      {ticks.map((t) => (
        <g key={t}>
          <path d={'M' + x(t, max) + ' ' + top + 'V' + (bottom + 5)} stroke="#e2e9ec" />
          <text
            x={x(t, max)}
            y={bottom + 24}
            textAnchor="middle"
            fontSize={Math.min(15, 95 / String(t).length)}
          >
            {t}
          </text>
        </g>
      ))}
      {bands && plots.map((p, i) => <path key={i} fill={colors[i]} opacity=".10" d={p.band} />)}
      {plots.map((p, i) => (
        <g key={i} stroke={colors[i]} fill="none">
          <path d={p.line} strokeWidth="2.8" strokeDasharray={dash[i]} />
          <path d={p.marks} strokeWidth="2" />
        </g>
      ))}
      {time !== undefined && (
        <g>
          <line
            x1={x(time, max)}
            x2={x(time, max)}
            y1={top}
            y2={bottom}
            stroke="#334657"
            strokeDasharray="3 3"
          />
          {curves.map((c, i) => {
            const point = atTime(c, time)
            return point.survival === null ? null : (
              <circle
                key={i}
                cx={x(time, max)}
                cy={y(
                  adjusted
                    ? adjustedAt(adjusted, i, time)
                    : (point.incidence?.target ?? point.survival),
                )}
                r="5"
                stroke="white"
                strokeWidth="2"
                fill={colors[i]}
              />
            )
          })}
        </g>
      )}
      <text x="502" y={bottom + 47} textAnchor="middle" fontSize="14">
        {'Follow-up (' + plan.unit + ')'}
      </text>
      <text x="26" y="437" fontSize="14" fontWeight="bold">
        {adjusted ? 'Observed at risk' : 'Number at risk'}
      </text>
      {curves.map((c, i) => (
        <g key={c.name}>
          <g transform={'translate(0 ' + (458 + i * 26) + ')'}>
            <path d="M13 -5h24" stroke={colors[i]} strokeWidth="3" strokeDasharray={dash[i]} />
            <text
              x="44"
              fill={colors[i]}
              fontSize={Math.min(14, 135 / c.name.length)}
              fontWeight="bold"
            >
              {c.name}
            </text>
            {ticks.map((t) => (
              <text key={t} x={x(t, max)} textAnchor="middle">
                {atTime(c, t).risk}
              </text>
            ))}
          </g>
        </g>
      ))}
      <text x="26" y={height - 15} fontSize="13" fill="#506576">
        Risk counts precede events and censoring at each time. Curves end at last follow-up.
      </text>
      {inspect && (
        <rect
          x={left}
          y={top}
          width={right - left}
          height={bottom - top}
          fill="transparent"
          style={{ cursor: 'crosshair' }}
        />
      )}
    </svg>
  )
})
