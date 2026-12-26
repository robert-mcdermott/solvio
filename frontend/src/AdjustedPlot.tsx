import type { ChartSummary } from './api'

export function AdjustedPlot({
  chart,
  select,
  picked,
}: {
  chart: ChartSummary
  select?: (index: number) => void
  picked?: number
}) {
  const bounds = chart.bounds!
  const binary = chart.axis === 'Odds ratio' || chart.axis === 'Hazard ratio'
  const transform = binary ? Math.log : (v: number) => v
  const limits = bounds.flat().map(transform)
  const low = Math.min(0, ...limits),
    high = Math.max(0, ...limits)
  const x = (v: number) => 205 + (286 * (transform(v) - low)) / (high - low || 1)
  const height = 78 + 40 * chart.rows.length

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="760"
      height={height}
      viewBox={'0 0 760 ' + height}
      style={{ maxWidth: '100%', height: 'auto' }}
      role={select ? 'group' : 'img'}
      aria-label="Adjusted and crude estimates with 95% intervals"
      fontFamily="Arial,sans-serif"
      fontSize="15"
      fill="#19354a"
    >
      <rect width="760" height={height} fill="#fff" rx="8" />
      <text x="14" y="24" fontWeight="bold">
        Cohort and model
      </text>
      <text x="348" y="24" textAnchor="middle">
        {chart.axis}
        {binary ? ' (log scale)' : ''}
      </text>
      <text x="744" y="24" textAnchor="end">
        Estimate [95% CI]
      </text>
      <path
        d={'M' + x(binary ? 1 : 0) + ' 34v' + (height - 62)}
        stroke="#627889"
        strokeDasharray="4 4"
      />
      <text x={x(binary ? 1 : 0)} y={height - 9} textAnchor="middle">
        Null {binary ? 1 : 0}
      </text>
      {chart.rows.map(({ label, value }, i) => {
        const [l, u] = bounds[i]
        let digits = 3
        while (
          digits < 8 &&
          l < u &&
          (l.toPrecision(digits) === value.toPrecision(digits) ||
            u.toPrecision(digits) === value.toPrecision(digits))
        )
          digits++
        const fmt = (n: number) => String(+n.toPrecision(digits))
        const color = label.startsWith('A') ? '#006c76' : '#a0410e'
        const detail = fmt(value) + ' [' + fmt(l) + ', ' + fmt(u) + ']'
        return (
          <g
            key={label}
            transform={'translate(0 ' + (54 + i * 40) + ')'}
            role={select ? 'button' : undefined}
            aria-label={label + ' ' + detail}
            tabIndex={select ? 0 : undefined}
            onClick={() => select?.(i)}
            onKeyDown={(e) => {
              if (select && ['Enter', ' '].includes(e.key)) {
                e.preventDefault()
                select(i)
              }
            }}
            style={{ cursor: select ? 'pointer' : undefined }}
          >
            <title>{label + ' ' + detail}</title>
            <rect
              width="760"
              y="-19"
              height="38"
              fill={picked === i ? '#d8eef9' : 'transparent'}
              opacity=".65"
            />
            <text x="14" y="5" fontWeight={i < 2 ? 'bold' : 'normal'}>
              {label.length > 23 ? label.slice(0, 22) + '…' : label}
            </text>
            <line x1={x(l)} x2={x(u)} stroke={color} strokeWidth="2.5" />
            <circle
              cx={x(value)}
              r="5"
              fill={i < 2 ? color : '#fff'}
              stroke={color}
              strokeWidth="2"
            />
            <text
              x="744"
              y="5"
              textAnchor="end"
              fill={color}
              fontSize={detail.length > 29 ? 11 : 15}
            >
              {detail}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
