import type { ChartSummary } from './api'

// Always show the full percentage scale, even for two equally incomplete datasets.
export function PairedCoverage({
  chart,
  paired = true,
}: {
  chart: ChartSummary
  paired?: boolean
}) {
  const height = 64 + chart.rows.length * 24
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={'0 0 480 ' + height}
      width="100%"
      role="img"
      aria-label={
        chart.axis +
        '. ' +
        chart.rows.map((r) => r.label + ' ' + Number(r.value.toFixed(1)) + '%').join(', ')
      }
    >
      <rect width={480} height={height} rx={10} fill="#f6fafb" />
      <g fontFamily="system-ui, sans-serif" fontSize={13} fill="#1c394b">
        <text x={16} y={23} fontWeight="600">
          {chart.axis}
        </text>
        {[0, 25, 50, 75, 100].map((tick) => (
          <g key={tick}>
            <text x={112 + tick * 2.8} y={45} textAnchor="middle" fontSize={11}>
              {tick}%
            </text>
            <path d={'M' + (112 + tick * 2.8) + ' 50V' + (height - 12)} stroke="#d9e5eb" />
          </g>
        ))}
        {chart.rows.map((row, i) => (
          <g key={i} transform={'translate(0 ' + (65 + i * 24) + ')'}>
            <text x={16} y={4}>
              {row.label}
            </text>
            <rect
              x={112}
              y={-7}
              width={row.value * 2.8}
              height={13}
              fill={paired && i % 2 ? '#ad480f' : '#076e78'}
            />
            <text x={464} y={4} textAnchor="end">
              {Number(row.value.toFixed(1))}%
            </text>
          </g>
        ))}
      </g>
    </svg>
  )
}
