import { siteFlag, type SiteComparison } from './siteValidation'
import { patternName } from './patternChecks'
import type { RegressionFigure } from './regression'

const fmt = (x: number) => String(+x.toPrecision(4))
export function ExternalResults({ figure }: { figure: RegressionFigure }) {
  const t = figure.transport
  const second = figure.external!
  const v = t?.test ?? second
  const metric = figure.odds ? 'Brier score' : 'RMSE'
  const refinement = figure.comparison?.refinement
  const rows: [string, number][] = [
    ['Training mean', v.constant],
    ['Additive model', v.additive],
  ]
  if (v.omitted.length) rows.push(['Joint model', v.score])
  if (t) rows.push(['Recalibrated', t.score])
  const label = t ? 'Third cohort' : 'External'
  const cv = t?.correction.comparison
  const max = Math.max(...rows.map((r) => r[1])) || 1
  return (
    <section className="model-comparison" aria-label="External validation results">
      {figure.sites ? (
        <SiteResults sites={figure.sites} metric={metric} />
      ) : (
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox={'0 0 470 ' + (56 + rows.length * 30)}
          width="100%"
          role="img"
          aria-label={label + ' ' + metric}
          fontFamily="Arial, sans-serif"
          fontSize="12"
          fill="#14313d"
        >
          <rect width="100%" height="100%" fill="white" />
          <text x="12" y="21" fontWeight="bold" fontSize="14">
            {label} {metric} · lower is better
          </text>
          <text x="12" y="39">
            Training n = {figure.n} · {t ? 'Calibration n = ' + second.n + ' · Test' : 'Validation'}{' '}
            n = {v.n} of {v.total}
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
      )}
      {t && (
        <>
          <h4>How was the correction chosen?</h4>
          <p>
            {t.correction.method === 'scaled'
              ? 'Adjusted intercept and slope'
              : 'Adjusted intercept only'}{' '}
            on the {figure.odds ? 'log-odds' : 'outcome'} scale. The original model scored{' '}
            {fmt(second.score)} on the calibration cohort.
          </p>
          <p>
            {cv
              ? 'Five-fold mean squared error in calibration · intercept only ' +
                fmt(cv.offset) +
                ', with slope ' +
                fmt(cv.scaled) +
                '. Slope helped in ' +
                cv.wins +
                ' of 5 folds. Selection required lower pooled error and at least four wins.'
              : 'Too few observations or unstable slopes for a five-fold comparison. Solvio used a fixed slope of one.'}
          </p>
          <p>
            The third cohort was used only for evaluation. Further changes require a new test
            cohort.
          </p>
        </>
      )}
      <h4>Population differences</h4>
      <p>
        Complete-case means or fractions for the indicated level. Shift uses the training standard
        deviation. {t && 'Shifts and outside counts compare the test cohort with training. '}Outside
        counts can overlap.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="population-shifts">
          <thead>
            <tr>
              <th>Predictor</th>
              <th>Training</th>
              {t && <th>Calibration</th>}
              <th>{t ? 'Test' : 'Validation'}</th>
              <th>Shift (SD)</th>
              <th>Outside range</th>
            </tr>
          </thead>
          <tbody>
            {v.shifts.map((s, i) => (
              <tr key={s.name}>
                <th scope="row">
                  {s.name}
                  {s.level && ' = ' + s.level}
                </th>
                <td data-column="Training">{fmt(s.train)}</td>
                {t && <td data-column="Calibration">{fmt(second.shifts[i].test)}</td>}
                <td data-column={t ? 'Test' : 'Validation'}>{fmt(s.test)}</td>
                <td data-column="Shift (SD)">{fmt(s.shift)}</td>
                <td data-column="Outside range">{s.beyond}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!t && refinement && 'terms' in refinement && (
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

function SiteResults({ sites, metric }: { sites: SiteComparison; metric: string }) {
  const { groups } = sites
  const max =
    Math.max(...groups.flatMap((g) => (g.stats ? [g.stats.score, g.stats.constant] : []))) || 1
  return (
    <>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 470 ' + (60 + groups.length * 32)}
        width="100%"
        role="img"
        aria-label={'Site comparison · ' + metric}
        fontFamily="Arial, sans-serif"
        fontSize="12"
        fill="#14313d"
      >
        <rect width="100%" height="100%" fill="white" />
        <text x="12" y="20" fontSize="14" fontWeight="bold">
          {metric} by site · lower is better
        </text>
        <text x="12" y="39">
          Bar = frozen model · vertical mark = training mean baseline
        </text>
        {groups.map(({ stats: s }, i) => (
          <g key={i} transform={'translate(12 ' + (53 + i * 32) + ')'}>
            <text y="14">Site {i + 1}</text>
            {s ? (
              <>
                <title>
                  {metric} {fmt(s.score)} vs {fmt(s.constant)} for training mean
                </title>
                <rect
                  x="55"
                  width={(200 * s.score) / max}
                  height="17"
                  rx="2"
                  fill={siteFlag(s) === 'Higher error' ? '#a24417' : '#046961'}
                />
                <path
                  d={'M' + (55 + (200 * s.constant) / max) + ' -3v23'}
                  stroke="#142c3c"
                  strokeWidth="2"
                />
                <text x="270" y="14">
                  {fmt(s.score)}
                </text>
                <text x="361" y="14">
                  {siteFlag(s)}
                </text>
              </>
            ) : (
              <text x="55" y="14">
                Insufficient data
              </text>
            )}
          </g>
        ))}
      </svg>
      <h4>Where does the model lose accuracy?</h4>
      <p>
        Flags compare each site with other eligible sites. Gap is the difference in mean squared
        error ± three standard errors. Positive means worse. Bias is predicted minus observed.
        Outside counts rows beyond training ranges.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="population-shifts">
          <thead>
            <tr>
              {['Site', 'Used', 'Model', 'Baseline', 'Gap', 'Bias', 'Outside'].map((x) => (
                <th key={x}>{x}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map(({ n, total, stats: s }, i) => (
              <tr key={i}>
                <th scope="row">Site {i + 1}</th>
                <td data-column="Used">
                  {n}/{total}
                </td>
                {s ? (
                  <>
                    <td data-column="Model">{fmt(s.score)}</td>
                    <td data-column="Baseline">{fmt(s.constant)}</td>
                    <td data-column="Gap">
                      {fmt(s.gap)} ± {fmt(s.margin)}
                    </td>
                    <td data-column="Bias">{fmt(s.predicted - s.observed)}</td>
                    <td data-column="Outside">{s.outside}</td>
                  </>
                ) : (
                  <td colSpan={5}>Withheld</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Sites need 20 complete rows
        {metric === 'RMSE' ? '' : ' and at least five events and five non-events'}. Numbering
        follows first appearance in the validation table.
      </p>
    </>
  )
}
