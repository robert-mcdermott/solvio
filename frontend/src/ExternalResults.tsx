import { penalties } from './predictionChecks'
import { fillLabels, selectionText, modelLabels, mixEffect, predictionNotes, type Strategies } from './generalization'
import { siteChange, deterioration } from './siteCorrection'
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
  if (t?.strategies?.alternative) rows.push(['Alternative', t.strategies.alternative.score])
  if (t?.strategies?.ridge) rows.push(['Ridge', t.strategies.ridge.score])
  const label = t ? 'Third cohort' : 'External'
  const cv = t?.correction.comparison
  const max = Math.max(...rows.map((r) => r[1])) || 1
  return (
    <section className="model-comparison" aria-label="External validation results">
      {figure.sites && t ? (
        <CorrectionResults sites={figure.sites} metric={metric} />
      ) : figure.sites ? (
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
      {t?.strategies && <StrategyResults s={t.strategies} figure={figure} metric={metric} />}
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
      <p>{deterioration(sites)}</p>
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

function CorrectionResults({ sites, metric }: { sites: SiteComparison; metric: string }) {
  const rows = sites.groups.map((g) =>
    g.stats ? siteChange(g.stats, metric === 'Brier score') : undefined,
  )
  const size = Math.max(...rows.map((r) => (r ? Math.abs(r.gain) + r.margin : 0))) || 1
  const x = (v: number) => 200 + (120 * v) / size
  return (
    <>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width="100%"
        viewBox={'0 0 460 ' + (88 + rows.length * 35)}
        role="img"
        aria-label="Change in prediction error by test site"
        fontFamily="Arial, sans-serif"
        fontSize="12"
        fill="#14313d"
      >
        <rect width="100%" height="100%" fill="white" />
        <text x="12" y="20" fontWeight="bold" fontSize="14">
          Mean squared error reduction by test site
        </text>
        <text x="80" y="42">
          Worse
        </text>
        <text x="200" y="42" textAnchor="middle">
          0
        </text>
        <text x="320" y="42" textAnchor="end">
          Better
        </text>
        <path d={'M200 48v' + rows.length * 35} stroke="#62768a" strokeDasharray="4 3" />
        {rows.map((r, i) => (
          <g key={i} transform={'translate(0 ' + (65 + i * 35) + ')'}>
            <text x="12" y="4">
              Site {i + 1}
            </text>
            {r ? (
              <>
                <title>
                  {fmt(r.gain)} ({fmt(r.gain - r.margin)} to {fmt(r.gain + r.margin)})
                </title>
                <line
                  x1={x(r.gain - r.margin)}
                  x2={x(r.gain + r.margin)}
                  stroke="#486078"
                  strokeWidth="2.5"
                />
                <circle
                  cx={x(r.gain)}
                  r="5"
                  fill={
                    r.verdict === 'Worse'
                      ? '#a24417'
                      : r.verdict === 'Improved'
                        ? '#046961'
                        : '#526889'
                  }
                />
                <text x="336" y="4">
                  {fmt(r.gain)}
                </text>
                <text x="336" y="16" fontSize="10">
                  {r.verdict}
                </text>
              </>
            ) : (
              <text x="80" y="4">
                Withheld
              </text>
            )}
          </g>
        ))}
        <text x="12" y={74 + 35 * rows.length}>
          Original minus recalibrated loss · bars extend three standard errors
        </text>
      </svg>
      <h4>What changed at each site?</h4>
      <p>
        Lower {metric} is better. The two contributions add up to the reduction in mean squared
        error. Negative values indicate increased error. Bias measures average overprediction or
        underprediction. Spread measures remaining variation around that average.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="population-shifts">
          <thead>
            <tr>
              {[
                'Site',
                'Used',
                'Original',
                'Updated',
                'Constant',
                'Squared bias',
                'Spread',
                'Outside',
              ].map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sites.groups.map(({ n, total, stats: s }, i) => (
              <tr key={i}>
                <th scope="row">Site {i + 1}</th>
                <td data-column="Used">
                  {n}/{total}
                </td>
                {s?.correction ? (
                  <>
                    <td data-column="Original">{+s.score.toPrecision(6)}</td>
                    <td data-column="Updated">{+s.correction.score.toPrecision(6)}</td>
                    <td data-column="Constant">{fmt(s.constant)}</td>
                    <td data-column="Squared bias">{fmt(rows[i]!.biasGain)}</td>
                    <td data-column="Spread">{fmt(rows[i]!.spreadGain)}</td>
                    <td data-column="Outside">{s.outside}</td>
                  </>
                ) : (
                  <td colSpan={6}>Withheld</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>
        Outside counts complete rows beyond training predictor ranges. Site numbers follow first
        appearance in the test file. Withheld sites still contribute to pooled results.
      </p>
    </>
  )
}

function StrategyResults({
  s,
  figure,
  metric,
}: {
  s: Strategies
  figure: RegressionFigure
  metric: string
}) {
  const { alternative: a, missing: m, population: p } = s
  const t = figure.transport!.test
  const c = figure.external!
  const predictor = c.shifts[s.predictor]
  const mix = p && mixEffect(p)
  const [ridgeNote, multipleNote] = predictionNotes(s, t.score, !!figure.odds)
  return (
    <>
      <h4>Did a different model generalize better?</h4>
      <p>
        Training used the same complete rows. Solvio took the alternative with the lowest
        calibration {metric} forward, even if the original scored better. Each comparison uses the
        original model before recalibration.
      </p>
      <div style={{ overflowX: 'auto' }}>
        <table className="population-shifts">
          <thead>
            <tr>
              <th>Specification</th>
              <th>Calibration</th>
              <th>Independent test</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Original</th>
              <td data-column="Calibration">{fmt(c.score)}</td>
              <td data-column="Independent test">{fmt(t.score)}</td>
            </tr>
            {s.candidates.map(({ model, score }) => (
              <tr key={model}>
                <th scope="row">{modelLabels[model]}</th>
                <td data-column="Calibration">{fmt(score)}</td>
                <td data-column="Independent test">
                  {model === a?.model ? fmt(a.score) : 'Held back'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!!s.unavailable.length && (
        <p>
          Insufficient data or unstable fit · {s.unavailable.map((x) => modelLabels[x]).join(', ')}
        </p>
      )}
      {a && (
        <p>
          {a.margin > 0 && a.gain > a.margin
            ? a.score < t.constant
              ? 'The selected alternative reduced error on these test rows. Confirm the gain in another population.'
              : 'The alternative improved on the original but failed to beat the training mean.'
            : a.margin > 0 && a.gain < -a.margin
              ? 'The alternative increased error. Retain the original reference.'
              : 'No clear advantage for the alternative.'}{' '}
          Approximate paired intervals condition on the fitted models. These exploratory comparisons
          have no multiplicity adjustment.
        </p>
      )}
      {a && figure.sites && (
        <>
          <p>
            Alternative vs original by site · positive reductions in MSE favor the alternative.
            Bounds use three standard errors.
          </p>
          <ul>
            {figure.sites.groups.map(({ stats }, i) => {
              if (!stats?.alternative) return <li key={i}>Site {i + 1} · withheld</li>
              const loss = (v: number) => (figure.odds ? v : v * v)
              const gain = loss(stats.score) - loss(stats.alternative.score)
              const width = 3 * stats.alternative.se
              return (
                <li key={i}>
                  Site {i + 1} · {fmt(stats.score)} to {fmt(stats.alternative.score)} · MSE
                  reduction {fmt(gain)} ({fmt(gain - width)} to {fmt(gain + width)}) ·{' '}
                  {width > 0 && Math.abs(gain) > width
                    ? gain > 0
                      ? 'Improved'
                      : 'Worse'
                    : 'Uncertain'}
                </li>
              )
            })}
          </ul>
        </>
      )}
      {s.ridge && (
        <>
          <h4>Did shrinkage help?</h4>
          <p>
            {ridgeNote}
          </p>
          <p>
            Ridge {figure.odds ? 'logistic' : 'linear'} regression used all additive predictors
            standardized on training rows. The intercept was unpenalized.
          </p>
          <details>
            <summary>Compare ridge penalties</summary>
            <p>
              Lower calibration {metric} determines the penalty. Only the chosen penalty is tested.
            </p>
            <ul>
              {s.ridge.calibration.map((score, i) => (
                <li key={i}>
                  λ {penalties[i]} · {fmt(score)}{' '}
                  {s.ridge!.penalty === penalties[i] ? '(selected)' : ''}
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
      {s.selection && <>
        <h4>Which missing-data strategy held up?</h4>
        <p>{selectionText(s, !!figure.odds)}</p>
        {s.selection.methods && <p>Calibration {figure.odds?'Brier score':'RMSE'} · {s.selection.methods.map(x=>fillLabels[x.method]+' '+fmt(x.score)).join(' · ')} · Training mean baseline {fmt(s.selection.constant!)}. Lowest error among eligible filling methods wins. Binary predictors use the training mode for either single fill.</p>}
      </>}
      <h4>Who was excluded?</h4>
      <p>
        Of {t.total} test rows, {t.n} were complete, {m.n} lacked predictors with a known outcome
        and {t.total - t.n - m.n} lacked the outcome. Outcomes were never imputed.
      </p>
      {m.scores ? (
        <p>
          On the {m.n} additional rows alone, the frozen additive model scored{' '}
          {fmt(m.scores.median)} with training medians and {fmt(m.scores.mean)} with training means.
          Both use the training mode for binary values. A constant prediction scored{' '}
          {fmt(m.scores.constant)}.{' '}
          {m.scores.constant <= Math.min(m.scores.median, m.scores.mean) &&
            'Neither strategy beat that baseline. '}
          Compare these scores only within this subset. Single imputation can distort associations.
        </p>
      ) : (
        m.n > 0 && (
          <p>Separate scores need 20 rows and, for binary outcomes, five of each outcome.</p>
        )
      )}
      {s.ridge &&
        m.scores &&
        (m.scores.multiple ? (
          <p>
            {multipleNote} The additive fit stayed fixed. Missing values were sampled together from complete training rows
            matching observed binary levels and sides of training medians. Each draw used Bayesian
            bootstrap weights. The interval reflects test sampling conditional on the fit and draws.
            This check cannot establish unbiased coefficients.
          </p>
        ) : (
          <p>
            Multiple imputation was withheld because a matching group contained fewer than five
            complete training rows.
          </p>
        ))}
      {p && mix && (
        <>
          <h4>How much changed with population mix?</h4>
          <p>
            {predictor.name} had the largest absolute standardized shift from training to
            calibration.{' '}
            {predictor.level
              ? 'The share coded as ' + predictor.level
              : 'The share above the training median (' + fmt(p.cut) + ')'}{' '}
            changed from {fmt((100 * p.calibration.high.n) / c.n)}% to{' '}
            {fmt((100 * p.test.high.n) / t.n)}% between calibration and testing.
          </p>
          <p>
            Original model MSE changed by {fmt(mix.mix + mix.within)}. Holding each group’s test
            error fixed, the change in proportions accounts for {fmt(mix.mix)}. Changes in error
            within groups account for {fmt(mix.within)}. This single split cannot identify causes.
          </p>
        </>
      )}
    </>
  )
}
