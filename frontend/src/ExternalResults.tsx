import { patternName } from './patternChecks'
import type { RegressionFigure } from './regression'

const fmt = (x: number) => String(+x.toPrecision(4))
export function ExternalResults({ figure }: { figure: RegressionFigure }) {
  const v = figure.external!
  const metric = figure.odds ? 'Brier score' : 'RMSE'
  const refinement = figure.comparison?.refinement
  const rows: [string, number][] = [
    ['Training mean', v.constant],
    ['Additive model', v.additive],
  ]
  if (v.omitted.length) rows.push(['Joint model', v.score])
  const max = Math.max(...rows.map((r) => r[1])) || 1
  return (
    <section className="model-comparison" aria-label="External validation results">
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 470 ' + (56 + rows.length * 30)}
        width="100%"
        role="img"
        aria-label={'External ' + metric}
        fontFamily="Arial, sans-serif"
        fontSize="12"
        fill="#14313d"
      >
        <rect width="100%" height="100%" fill="white" />
        <text x="12" y="21" fontWeight="bold" fontSize="14">
          External {metric} · lower is better
        </text>
        <text x="12" y="39">
          Training n = {figure.n} · Validation n = {v.n} of {v.total}
        </text>
        {rows.map(([name, value], i) => (
          <g key={name} transform={'translate(12 ' + (54 + i * 30) + ')'}>
            <title>
              {name} · {metric} {fmt(value)}
            </title>
            <text y="13">{name}</text>
            <rect
              x="112"
              width={(246 * value) / max}
              height="17"
              rx="2"
              fill={i === rows.length - 1 ? '#046961' : '#526889'}
            />
            <text x="368" y="13">
              {fmt(value)}
            </text>
          </g>
        ))}
      </svg>
      <h4>Population differences</h4>
      <p>
        Complete-case means or fractions for the indicated level. Shift uses the training standard
        deviation. Outside counts can overlap.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="population-shifts">
          <thead>
            <tr>
              <th>Predictor</th>
              <th>Training</th>
              <th>Validation</th>
              <th>Shift (SD)</th>
              <th>Outside range</th>
            </tr>
          </thead>
          <tbody>
            {v.shifts.map((s) => (
              <tr key={s.name}>
                <th scope="row">
                  {s.name}
                  {s.level && ' = ' + s.level}
                </th>
                <td data-column="Training">{fmt(s.train)}</td>
                <td data-column="Validation">{fmt(s.test)}</td>
                <td data-column="Shift (SD)">{fmt(s.shift)}</td>
                <td data-column="Outside range">{s.beyond}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {refinement && 'terms' in refinement && (
        <>
          <h4>Which terms helped in the second cohort?</h4>
          <p>
            External {metric} after removing each term during training. A lower score after removal
            suggests the term hurt prediction here.
          </p>
          <ul>
            {refinement.terms.map((t, i) => (
              <li key={t.target}>
                {patternName(t.target, figure.comparison!.candidates)} · {fmt(v.omitted[i])} without
                it vs {fmt(v.score)} with it
              </li>
            ))}
          </ul>
        </>
      )}
      <h4>Training cohort estimates</h4>
    </section>
  )
}
