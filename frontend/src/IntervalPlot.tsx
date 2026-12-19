import { useRef, useState } from 'react'
import { intervalFocus, intervalLabels, type IntervalFigure } from './intervalFigure'
import { fit, PlotTools } from './PlotTools'
import type { FigureSettings } from './replay'

export function IntervalPlot({
  data: f,
  synthetic,
  select,
  index,
}: {
  data: IntervalFigure
  synthetic: boolean
  select?: (index: number) => void
  index?: number
}) {
  const ref = useRef<SVGSVGElement>(null)
  const [style, change] = useState<FigureSettings>({ width: 175, palette: 'teal' })
  const w = (style.width * 72) / 25.4
  const ink = style.palette === 'mono' ? '#17212b' : '#006d70'
  const split = f.pairMissing
  const h = split ? 181 : 135
  const bounds = f.interval95
  const values = [f.estimate, ...(bounds ?? [])]
  const lo = Math.min(...values)
  const hi = Math.max(...values)
  const x = (n: number) => (hi === lo ? w / 2 : 40 + ((n - lo) / (hi - lo)) * (w - 80))
  const title = f.statistic + ' · ' + f.measure + ' (' + f.unit + ')'
  const note = f.included + ' complete · ' + f.excluded + ' excluded · seed ' + f.seed
  const interval = bounds ? '95% percentile interval ' + bounds.join(' to ') : 'Collapsed interval'
  const number = (n: number) => String(+n.toPrecision(6))
  const showBounds =
    bounds && x(bounds[1]) - x(bounds[0]) > 72 && number(bounds[0]) !== number(bounds[1])
  const estimate = showBounds || !bounds ? number(f.estimate) : String(f.estimate)
  const labelX = Math.max(63, Math.min(w - 63, x(f.estimate)))
  return (
    <>
      <svg
        ref={ref}
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 ' + w + ' ' + h}
        width={style.width + 'mm'}
        height={(h * 25.4) / 72 + 'mm'}
        role="img"
        style={{ maxWidth: '100%', height: 'auto' }}
        fontFamily="Arial, sans-serif"
        fill="#182938"
      >
        <title>{title}</title>
        <desc>
          {f.estimate +
            ' · ' +
            interval +
            ' · ' +
            note +
            (split ? ' · ' + intervalFocus(f, 2).detail : '')}
        </desc>
        <rect width={w} height={h} fill="white" />
        <text x={10} y={16} fontSize={10} fontWeight="bold">
          {fit(title, w - 20, 10)}
        </text>
        <text x={10} y={31} fontSize={8}>
          {synthetic ? 'Synthetic · ' : ''}2,000 bootstrap resamples
        </text>
        <g textAnchor="middle">
          {bounds && (
            <>
              <path
                stroke={ink}
                strokeWidth={2}
                fill="none"
                d={
                  'M' +
                  x(bounds[0]) +
                  ' 58V72 M' +
                  x(bounds[0]) +
                  ' 65H' +
                  x(bounds[1]) +
                  ' M' +
                  x(bounds[1]) +
                  ' 58V72'
                }
              />
              {!showBounds && (
                <text fontSize={7} x={w / 2} y={86}>
                  {bounds.join(' to ')}
                </text>
              )}
              {showBounds &&
                bounds.map((v, i) => (
                  <text key={i} fontSize={8} x={x(v)} y={86}>
                    {number(v)}
                  </text>
                ))}
            </>
          )}
          <circle cx={x(f.estimate)} cy={65} r={5} stroke="white" fill={ink} />
          <text
            fontSize={estimate.length > 15 ? 7 : 9}
            fontWeight="bold"
            x={estimate.length > 15 ? labelX : x(f.estimate)}
            y={52}
          >
            {estimate}
          </text>
          <text fontSize={8} x={w / 2} y={104}>
            {bounds ? '95% percentile bootstrap interval' : 'Interval collapsed · estimate only'}
          </text>
          <text fontSize={8} x={w / 2} y={122}>
            {note}
          </text>
        </g>
        {split && (
          <g fontSize={8}>
            <text x={10} y={139} fontWeight="bold">
              Complete pairs · {f.included} of {f.included + f.excluded}
            </text>
            <rect x={10} y={145} width={w - 20} height={5} fill="#dce3e8" />
            <rect
              x={10}
              y={145}
              width={((w - 20) * f.included) / (f.included + f.excluded)}
              height={5}
              fill={ink}
            />
            <text x={10} y={163}>
              Missing baseline only · {split.missingBaseline}
            </text>
            <text x={10} y={174}>
              Missing follow-up only · {split.missingFollowup}
            </text>
            <text x={w - 10} y={174} textAnchor="end">
              Missing both · {split.missingBoth}
            </text>
          </g>
        )}
      </svg>
      {select && (
        <>
          <PlotTools figure={style} onFigure={change} svgRef={ref} filename="bootstrap-interval" />
          <div className="chart-controls">
            {intervalLabels(f).map((label, i) => (
              <button
                type="button"
                className="subtle"
                key={label}
                aria-pressed={i === index}
                onClick={() => select(i)}
              >
                {label}
              </button>
            ))}
          </div>
        </>
      )}
    </>
  )
}
