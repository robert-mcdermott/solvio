import { useRef, useState } from 'react'
import { fit, PlotTools } from './PlotTools'
import type { FigureSettings } from './replay'
import { coveragePoints, type CoverageFigure } from './workflowCoverage'

export function CoveragePlot({
  data,
  select,
  index,
}: {
  data: CoverageFigure
  select?: (i: number) => void
  index?: number
}) {
  const ref = useRef<SVGSVGElement>(null)
  const [style, change] = useState<FigureSettings>({ width: 175, palette: 'teal' })
  const w = (style.width * 72) / 25.4
  const points = coveragePoints(data)
  const h = 54 + points.length * 29
  const x = (p: number) => 53 + ((w - 136) * p) / 100
  return (
    <>
      <svg
        ref={ref}
        xmlns="http://www.w3.org/2000/svg"
        role="img"
        width={style.width + 'mm'}
        height={(h * 25.4) / 72 + 'mm'}
        viewBox={'0 0 ' + w + ' ' + h}
        style={{ maxWidth: '100%', height: 'auto' }}
        fontFamily="Arial, sans-serif"
        fill="#182938"
      >
        <title>Observed rows by workflow step</title>
        <desc>{points.map((p) => p.label + ' · ' + p.detail).join('\n')}</desc>
        <rect width={w} height={h} fill="white" />
        <text x={9} y={15} fontSize={10} fontWeight="bold">
          {data.series.some((s) => s.synthetic) ? 'Synthetic data included · ' : ''}Observed rows
          (%)
        </text>
        <text x={w - 9} y={29} textAnchor="end" fontSize={8}>
          Observed / total
        </text>
        {[0, 25, 50, 75, 100].map((n) => (
          <text key={n} x={x(n)} y={29} fontSize={8} textAnchor="middle">
            {n}
          </text>
        ))}
        {points.map((p, i) => {
          const y = 56 + Math.floor(i / 2) * 58 + (i % 2) * 23
          const color =
            style.palette === 'mono'
              ? i % 2
                ? '#202734'
                : '#66717a'
              : i % 2
                ? '#006867'
                : '#4d54a4'
          return (
            <g key={i} fontSize={8}>
              <title>{p.label + ' · ' + p.detail}</title>
              <text x={9} y={y - 10}>
                {fit(Math.floor(i / 2) + 1 + ' · ' + p.measure, w - 18, 8)}
              </text>
              <text x={9} y={y} fill={color} fontWeight="bold">
                {p.version}
              </text>
              <rect x={53} y={y - 6} width={x(100) - 53} height={6} fill="#e2e9ee" />
              <rect x={53} y={y - 6} width={x(p.value) - 53} height={6} fill={color} />
              <text x={w - 9} y={y} textAnchor="end">
                {p.observed}/{p.total} · {+p.value.toFixed(1)}%
              </text>
            </g>
          )
        })}
        <text x={9} y={h - 8} fontSize={7}>
          Scatter uses complete pairs. Shaded remainder is missing.
        </text>
      </svg>
      <PlotTools figure={style} onFigure={change} svgRef={ref} filename="workflow-coverage" />
      {select && (
        <label>
          Inspect coverage{' '}
          <select value={index} onChange={(event) => select(Number(event.target.value))}>
            {points.map((p, i) => (
              <option key={i} value={i}>
                {p.label} · {p.detail}
              </option>
            ))}
          </select>
        </label>
      )}
    </>
  )
}
