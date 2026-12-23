import type { ChartSummary } from './api'

export function FactorPlot({
  chart,
  picked,
  select,
}: {
  chart: ChartSummary
  picked?: number
  select?: (index: number) => void
}) {
  const { training } = chart
  const correction = chart.title.startsWith('Correction test · ')
  const unit = correction ? '' : '%'
  const series = correction ? 'Calibration' : 'Training'
  const external = correction ? 'Test' : 'External'
  const values = [...(training ?? []), ...chart.rows.map((r) => r.value)]
  const max = Math.max(0.001, ...values.map(Math.abs))
  const height = 78 + chart.rows.length * 42
  const signed = values.some((v) => v < 0)
  const zero = signed ? (training ? 343 : 392) : 205
  const scale = (signed ? (training ? 135 : 178) : training ? 270 : 355) / max
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={'0 0 670 ' + height}
      width="100%"
      role="group"
      aria-label={chart.axis}
      fontFamily="system-ui,sans-serif"
      fontSize={14}
    >
      <rect width="670" height={height} fill="#fff" rx={8} />
      <text x={16} y={25} fill="#173444" fontWeight="600">
        {correction ? 'Model' : 'Factor omitted'}
      </text>
      {signed && (
        <text x={zero - 14} y={25} textAnchor="end" fill="#8a4613">
          Lower error
        </text>
      )}
      <text x={zero + 14} y={25} fill="#006a6a">
        {correction ? 'Prediction error' : 'Higher error'}
      </text>
      {training && (
        <g textAnchor="end" fontSize={13} fontWeight={600}>
          <text x={562} y={25} fill="#364c99">
            {series}
          </text>
          <text x={652} y={25} fill="#173444">
            {external}
          </text>
        </g>
      )}
      {chart.rows.map(({ label, value }, i) => {
        const y = 56 + i * 42
        return (
          <g
            key={label}
            role={select ? 'button' : 'img'}
            aria-label={
              label +
              (training
                ? ' ' +
                  series.toLowerCase() +
                  ' ' +
                  training[i].toFixed(3) +
                  unit +
                  ', ' +
                  external.toLowerCase()
                : '') +
              ' ' +
              value.toFixed(3) +
              unit
            }
            tabIndex={select ? 0 : undefined}
            onClick={() => select?.(i)}
            onKeyDown={(e) => {
              if (select && (e.key === ' ' || e.key === 'Enter')) {
                e.preventDefault()
                select(i)
              }
            }}
            style={{ cursor: select ? 'pointer' : 'default' }}
          >
            <title>{label + ' · ' + value.toPrecision(4) + unit}</title>
            <rect
              x={6}
              y={y - 19}
              rx={5}
              width={658}
              height={38}
              fill={picked === i ? '#dcf2ef' : i % 2 ? '#f5f8fa' : '#fff'}
            />
            <text x={16} y={y + 5} fill="#173444">
              {label.length > 22 ? label.slice(0, 20) + '…' : label}
            </text>
            <rect
              x={zero + Math.min(0, value * scale)}
              y={y - 8}
              width={Math.abs(value * scale)}
              height={16}
              rx={2}
              fill={value < 0 ? '#ae5917' : '#087877'}
            />
            {training && (
              <>
                <circle
                  cx={zero + training[i] * scale}
                  cy={y}
                  r={5}
                  fill="#364c99"
                  stroke="#fff"
                  strokeWidth={1.5}
                />
                <text x={562} y={y + 5} textAnchor="end" fill="#364c99">
                  {+training[i].toPrecision(correction ? 4 : 3)}
                  {unit}
                </text>
              </>
            )}
            <text
              x={652}
              y={y + 5}
              textAnchor="end"
              fill="#173444"
              fontWeight={picked === i ? 700 : 500}
            >
              {+value.toPrecision(correction ? 4 : 3)}
              {unit}
            </text>
          </g>
        )
      })}
      <path d={'M' + zero + ' 33V' + (height - 44)} stroke="#718699" pointerEvents="none" />
      {training && (
        <text x={649} y={height - 15} textAnchor="end" fill="#364c99">
          ● {series} folds
        </text>
      )}
      <text x={16} y={height - 15} fill="#3f566b">
        {chart.axis}
      </text>
    </svg>
  )
}
