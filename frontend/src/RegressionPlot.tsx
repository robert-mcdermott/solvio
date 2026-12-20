import { type RegressionFigure, intervalText, numberText } from './regression'
import { fit } from './PlotTools'

export function RegressionPlot({
  figure: f,
  index,
  select,
}: {
  figure: RegressionFigure
  index?: number
  select?: (i: number) => void
}) {
  const lo = Math.min(0, ...f.intervals.map((v) => v.lower))
  const hi = Math.max(0, ...f.intervals.map((v) => v.upper))
  const pos = (value: number) => 162 + 232 * ((value - lo) / (hi - lo || 1))
  const bottom = 58 + f.intervals.length * 31
  return (
    <>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="100%"
        viewBox={'0 0 570 ' + (bottom + 38)}
        role="img"
        aria-label="Primary coefficient and 95% confidence intervals"
        fontFamily="Arial, sans-serif"
        fontSize={10}
        fill="#193442"
      >
        <rect width="570" height={bottom + 38} fill="white" />
        <text x={10} y={18} fontSize={13} fontWeight="bold">
          {fit(f.outcome + ' · ' + f.exposure, 550, 13)}
        </text>
        <text x={10} y={36} fill="#36605e">
          Complete rows · n = {f.n} · Coefficient with 95% confidence interval
        </text>
        <text x={405} y={36} fill="#36605e">
          Estimate · Lower · Upper
        </text>
        <path d={'M' + pos(0) + ' 48V' + bottom} stroke="#607781" strokeDasharray="3 3" />
        {f.intervals.map((term, i) => {
          const y = 70 + i * 31,
            color = i === 0 ? '#006c63' : '#3d547a'
          return (
            <g
              key={i}
              onClick={select ? () => select(i) : undefined}
              style={{ cursor: select ? 'pointer' : undefined }}
            >
              <title>
                {term.label} · {intervalText(term)}
              </title>
              <rect
                x="4"
                width="562"
                y={y - 15}
                height="29"
                rx="3"
                fill={i === index ? '#def2ef' : 'transparent'}
                fillOpacity=".76"
              />
              <text x="10" y={y + 3} fontWeight={i === 0 ? 'bold' : 'normal'}>
                {fit(
                  term.label === 'Omit highest Cook’s D'
                    ? 'Omit highest Cook’s D (n=' + (f.n - 1) + ')'
                    : term.label,
                  143,
                  10,
                )}
              </text>
              <line
                x1={pos(term.lower)}
                x2={pos(term.upper)}
                y1={y}
                y2={y}
                stroke={color}
                strokeWidth="2"
              />
              <circle cx={pos(term.estimate)} cy={y} r={i === 0 ? 5 : 3.5} fill={color} />
              <text x="405" y={y + 3} fontSize="9">
                {[term.estimate, term.lower, term.upper]
                  .map((v) => Number(v.toPrecision(3)))
                  .map(String)
                  .join('  ·  ')}
              </text>
            </g>
          )
        })}
        <path d={'M162 ' + bottom + 'h232'} stroke="#718991" />
        {[lo, (hi + lo) / 2, hi].map((v, i) => (
          <text key={i} x={pos(v)} y={bottom + 14} textAnchor="middle">
            {numberText(v)}
          </text>
        ))}
        <text x={278} y={bottom + 30} textAnchor="middle">
          Coefficient · dashed line at zero
        </text>
      </svg>
      {select && (
        <div className="chart-controls">
          <label>
            Inspect fit{' '}
            <select value={index} onChange={(e) => select(Number(e.target.value))}>
              {f.intervals.map((r, i) => (
                <option value={i} key={i}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
    </>
  )
}
