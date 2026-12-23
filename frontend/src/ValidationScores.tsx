import type { ChartSummary } from './api'

export function ValidationScores({
  chart,
  select,
  picked,
}: {
  chart: ChartSummary
  select?: (i: number) => void
  picked?: number
}) {
  const h = 84 + chart.rows.length * 26
  const x = (value: number) => 185 + 300 * value
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={'0 0 680 ' + h}
      width="100%"
      role="group"
      aria-label={chart.axis}
      fontFamily="system-ui,sans-serif"
      fontSize="14"
    >
      <rect width="680" height={h} rx="8" fill="#fff" />
      <g fill="#16364a">
        <text x={14} y={24} fontWeight="600">
          Harrell C
        </text>
        <text x={x(0.5)} y={24} textAnchor="middle">
          Chance
        </text>
        <text x={565} y={24} textAnchor="end" fill="#975009">
          Training
        </text>
        <text x={664} y={24} textAnchor="end" fill="#006d72">
          Validation
        </text>
      </g>
      {[0, 0.25, 0.5, 0.75, 1].map((v) => (
        <g key={v}>
          <path
            d={'M' + x(v) + ' 34V' + (h - 30)}
            stroke={v === 0.5 ? '#70869b' : '#dde7ef'}
            strokeDasharray={v === 0.5 ? '4 3' : undefined}
          />
          <text x={x(v)} y={h - 9} fill="#294459" textAnchor="middle">
            {v}
          </text>
        </g>
      ))}
      {chart.rows.map(({ label, value }, i) => {
        const y = 60 + 52 * Math.floor(i / 2)
        const color = i % 2 ? '#006d72' : '#975009'
        const name = label.replace(/ · training$/, '')
        return (
          <g
            key={label}
            fill={color}
            style={{ cursor: select ? 'pointer' : 'default' }}
            onClick={() => select?.(i)}
          >
            <title>{label + ' · ' + value.toFixed(4)}</title>
            <g
              role={select ? 'button' : 'img'}
              aria-label={label + ' ' + value.toFixed(4)}
              tabIndex={select ? 0 : undefined}
              onKeyDown={(e) => {
                if (select && (e.key === 'Enter' || e.key === ' ')) {
                  e.preventDefault()
                  select(i)
                }
              }}
            >
              <rect
                x={i % 2 ? 585 : 498}
                y={y - 17}
                width={i % 2 ? 90 : 75}
                height={34}
                fill="transparent"
              />
              <text
                textAnchor="end"
                x={i % 2 ? 664 : 565}
                y={y + 5}
                fontWeight={picked === i ? 700 : 500}
                textDecoration={picked === i ? 'underline' : undefined}
              >
                {value.toFixed(4)}
              </text>
            </g>
            {i % 2 ? (
              <circle cx={x(value)} cy={y + 7} r={5} />
            ) : (
              <>
                <text x={14} y={y + 5} fill="#16364a">
                  {name.length > 21 ? name.slice(0, 19) + '…' : name}
                </text>
                <rect x={x(value) - 5} y={y - 12} width={10} height={10} />
              </>
            )}
          </g>
        )
      })}
    </svg>
  )
}
