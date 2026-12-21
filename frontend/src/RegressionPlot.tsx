import { ExternalResults } from './ExternalResults'
import { PatternResults } from './PatternResults'
import { type RegressionFigure, fitSize, intervalText, numberText } from './regression'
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
  const comparison = f.comparison
  const scale = f.odds ? Math.log : (x: number) => x
  const lo = Math.min(0, ...f.intervals.map((v) => scale(v.lower)))
  const hi = Math.max(0, ...f.intervals.map((v) => scale(v.upper)))
  const pos = (value: number) => 162 + 232 * ((value - lo) / (hi - lo || 1))
  const bottom = 58 + f.intervals.length * 31
  return (
    <>
      {f.external && <ExternalResults figure={f} />}
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="100%"
        viewBox={'0 0 570 ' + (bottom + 38)}
        role="img"
        aria-label={
          f.odds
            ? 'Odds ratios and 95% confidence intervals'
            : 'Primary coefficient and 95% confidence intervals'
        }
        fontFamily="Arial, sans-serif"
        fontSize={10}
        fill="#193442"
      >
        <rect width="570" height={bottom + 38} fill="white" />
        <text x={10} y={18} fontSize={13} fontWeight="bold">
          {fit(
            (f.pool || f.odds) && !f.comparison ? f.outcome : f.outcome + ' · ' + f.exposure,
            550,
            13,
          )}
        </text>
        <text x={10} y={36} fill="#36605e">
          {f.pool ? 'Pooled · 20 fits' : f.comparison ? 'Main sample' : 'Complete rows'} · n = {f.n}{' '}
          ·{' '}
          {f.odds
            ? f.odds.events +
              ' events · ' +
              (f.comparison
                ? 'Primary odds ratio'
                : f.intervals.length > 1
                  ? 'Adjusted odds ratios'
                  : 'Odds ratio') +
              ' (95% CI)'
            : 'Coefficient with 95% confidence interval'}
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
                {term.label === 'Omit highest Cook’s D' && (!f.odds || comparison)
                  ? 'Omit max Cook’s D (n=' + (f.n - 1) + ')'
                  : fit(term.label, 143, 10)}
              </text>
              <line
                x1={pos(scale(term.lower))}
                x2={pos(scale(term.upper))}
                y1={y}
                y2={y}
                stroke={color}
                strokeWidth="2"
              />
              <circle cx={pos(scale(term.estimate))} cy={y} r={i === 0 ? 5 : 3.5} fill={color} />
              <text x="405" y={y + 3} fontSize="9">
                {[term.estimate, term.lower, term.upper]
                  .map((v) => Number(v.toPrecision(f.odds ? 5 : 3)))
                  .map(String)
                  .join('  ·  ')}
              </text>
            </g>
          )
        })}
        <path d={'M162 ' + bottom + 'h232'} stroke="#718991" />
        {[lo, (hi + lo) / 2, hi].map((v, i) => (
          <text key={i} x={pos(v)} y={bottom + 14} textAnchor="middle">
            {numberText(f.odds ? Math.exp(v) : v)}
          </text>
        ))}
        <text x={278} y={bottom + 30} textAnchor="middle">
          {f.odds
            ? 'Odds ratio · log scale · dashed line at 1'
            : 'Coefficient · dashed line at zero'}
        </text>
      </svg>
      {select && (
        <div className="chart-controls">
          <label>
            {(f.pool || f.odds) && !f.comparison ? 'Inspect predictor' : 'Inspect fit'}{' '}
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
      {f.pool && (
        <details className="model-comparison" open={!select}>
          <summary>Pooling uncertainty and complete-case sensitivity</summary>
          <p>
            {f.pool.complete} complete rows, {f.n - f.pool.complete} with missing predictors,{' '}
            {f.pool.excluded} excluded for missing outcomes. Variances are on the{' '}
            {f.odds ? 'log odds' : 'coefficient'} scale. The complete-case estimate uses the same
            adjustment set.
          </p>
          <div style={{ overflowX: 'auto' }}>
            <table className="population-shifts">
              <thead>
                <tr>
                  <th>Predictor</th>
                  <th>Matches beyond donor score range</th>
                  <th>Complete-case estimate</th>
                  <th>Within variance</th>
                  <th>Between variance</th>
                  <th>Pooled SE</th>
                  <th>Degrees of freedom</th>
                </tr>
              </thead>
              <tbody>
                {f.pool.terms.map((term, i) => (
                  <tr key={i}>
                    <th scope="row">{f.intervals[i].label}</th>
                    <td>{term.missing ? term.outside + ' of ' + term.missing * 20 : 'No gaps'}</td>
                    {[
                      term.reference,
                      term.within,
                      term.between,
                      Math.sqrt(term.within + 1.05 * term.between),
                      term.df,
                    ].map((v, j) => (
                      <td key={j}>{numberText(v)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {f.pool.terms.some((t) => t.outside > 0) && (
            <p>
              Some predicted means were beyond the donor range. Matches at the extremes may be poor.
              Check the complete-case comparison.
            </p>
          )}
        </details>
      )}
      {comparison?.checks && <PatternResults figure={f} interactive={!!select} />}
      {comparison && (
        <details className="model-comparison" open={!select}>
          <summary>Compare models and inspect each adjustment</summary>
          <div style={{ overflowX: 'auto' }}>
            <p>
              Each row estimates the association of {f.exposure} with {f.outcome}.{' '}
              {comparison.candidates.length > 1 && '“Add” adjusts for one variable alone.'} Lower
              AIC favors fit after penalizing complexity. ΔAIC is relative to the adjusted model and
              only compared on identical rows.
            </p>
            <table>
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Rows</th>
                  <th>{f.odds ? 'Odds ratio' : 'Coefficient'}</th>
                  <th>ΔAIC</th>
                </tr>
              </thead>
              <tbody>
                {f.intervals.map((t, i) => (
                  <tr key={i}>
                    <th scope="row">{t.label}</th>
                    <td>{fitSize(f, t.label)}</td>
                    <td>{intervalText(t)}</td>
                    <td>
                      {i < comparison.deltaAic.length ? numberText(comparison.deltaAic[i]) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h4>Which adjustments matter?</h4>
            <p>
              Correlations use the same {f.n} complete rows. The last column drops one variable from
              the adjusted model while keeping all other adjustments.
            </p>
            <table>
              <thead>
                <tr>
                  <th>Variable</th>
                  <th>r with predictor</th>
                  <th>r with outcome</th>
                  <th>Primary estimate without variable</th>
                </tr>
              </thead>
              <tbody>
                {comparison.candidates.map((c) => (
                  <tr key={c.name}>
                    <th scope="row">{c.name}</th>
                    <td>{numberText(c.exposureR)}</td>
                    <td>{numberText(c.outcomeR)}</td>
                    <td>{intervalText(c.omitted)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </>
  )
}
