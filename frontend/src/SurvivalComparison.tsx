import type { RiskSettings } from './competingModels'
import { useState } from 'react'
import { download } from './api'
import type { Dataset } from './dataset'
import type { SurvivalPlan, SurvivalReport } from './survival'
import {
  phInterpretation,
  inferenceCSV,
  type Comparison,
  type CoxFit as Fit,
} from './survivalInference'

type Options = {
  table: Dataset
  plan: SurvivalPlan
  names: string[]
  changeRisks: (settings: RiskSettings | undefined) => void
  change: (settings: Comparison | undefined) => void
}
export function ComparisonOptions({ table, plan, names, change, changeRisks }: Options) {
  const settings = plan.risks
  const spec = settings
    ? { cox: true, logRank: false, reference: settings.reference, covariates: settings.covariates }
    : (plan.comparison ?? { logRank: false, cox: false, reference: '', covariates: [] })
  function update(patch: Partial<Comparison>) {
    const next = { ...spec, ...patch }
    if (!next.cox) {
      next.reference = ''
      next.covariates = []
    }
    if (settings)
      return changeRisks({ ...settings, reference: next.reference, covariates: next.covariates })
    change(next.logRank || next.cox ? next : undefined)
  }
  const available = table.columns
    .map((name, i) => ({ name, i }))
    .filter((c) => !Object.values(plan.columns).includes(c.i))
  return (
    <section className="km-options">
      <h3>
        {plan.competing ? 'Model competing events' : 'Compare survival'} <small>Optional</small>
      </h3>
      {plan.competing ? (
        <div className="km-methods">
          {(['fineGray', 'causeSpecific'] as const).map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={!!settings?.[k]}
                onChange={(e) => {
                  const next = {
                    ...(settings ?? {
                      fineGray: false,
                      causeSpecific: false,
                      reference: names.length > 1 ? names[0] : '',
                      covariates: [],
                    }),
                    [k]: e.target.checked,
                  }
                  changeRisks(
                    next.fineGray || next.causeSpecific
                      ? { ...next, uncertainty: next.fineGray ? true : undefined }
                      : undefined,
                  )
                }}
              />
              {k === 'fineGray' ? (
                <span>
                  Fine–Gray regression
                  <small>
                    Standardize to pooled baseline profiles, bootstrap the curves and check
                    sensitivity to adjustment. Check that a common censoring distribution is
                    reasonable.
                  </small>
                </span>
              ) : (
                <span>
                  Cause-specific Cox models
                  <small>
                    Estimate the rate of each first event among participants still event-free.
                  </small>
                </span>
              )}
            </label>
          ))}
        </div>
      ) : (
        <div className="km-methods">
          <label>
            <input
              type="checkbox"
              checked={spec.logRank}
              disabled={names.length < 2}
              onChange={(e) => update({ logRank: e.target.checked })}
            />
            <span>
              Global log-rank test
              <small>
                {names.length > 1
                  ? 'Compare unadjusted curves across all cohorts.'
                  : 'Choose a cohort column with at least two groups.'}
              </small>
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={spec.cox}
              onChange={(e) =>
                update({ cox: e.target.checked, reference: names.length > 1 ? names[0] : '' })
              }
            />
            <span>
              Cox proportional hazards
              <small>Estimate hazard ratios and check for changes over time.</small>
            </span>
          </label>
        </div>
      )}
      {spec.cox && (
        <>
          {names.length > 1 && (
            <div className="study-grid">
              <label className="wide">
                Reference cohort
                <select
                  value={spec.reference}
                  onChange={(e) => update({ reference: e.target.value })}
                >
                  {names.map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
            </div>
          )}
          <h4>Numeric baseline predictors</h4>
          {available.length ? (
            <div className="km-predictors">
              {available.map(({ name, i }) => (
                <label key={i}>
                  <input
                    type="checkbox"
                    checked={spec.covariates.includes(i)}
                    onChange={(e) =>
                      update({
                        covariates: e.target.checked
                          ? [...spec.covariates, i]
                          : spec.covariates.filter((j) => j !== i),
                      })
                    }
                  />
                  {name}
                </label>
              ))}
            </div>
          ) : (
            <p>No additional columns available.</p>
          )}
          <p>
            Use up to six coefficients. Each predictor enters linearly on the log hazard scale, per
            one unit. Use fixed baseline values or binary indicators only. Leave out identifiers,
            outcomes and measurements taken after entry. A mapped cohort contributes one coefficient
            per non-reference group.
          </p>
        </>
      )}
      {!plan.competing && (spec.logRank || spec.cox) && (
        <p>
          Use a prespecified comparison. Check independent follow-up and censoring within groups.
          Crossing curves can make a log-rank test less informative and a constant hazard ratio
          misleading.
        </p>
      )}
    </section>
  )
}

type Score = Fit['likelihoodRatio']
const pValue = (p: number) => (p < 0.0001 ? '<0.0001' : p.toFixed(4))
const fmt = (value: number) =>
  value !== 0 && (Math.abs(value) < 0.001 || Math.abs(value) >= 10000)
    ? value.toExponential(2)
    : value.toFixed(3)
function summary(t: Score) {
  return (
    'χ²(' + t.df + ') = ' + fmt(t.statistic) + ' · p ' + (t.p < 0.0001 ? '' : '= ') + pValue(t.p)
  )
}

function HazardFigure({ report, fit }: { report: SurvivalReport; fit: Fit }) {
  const terms = fit.coefficients
  const min = Math.min(0, ...terms.map((t) => Math.log(t.lower))),
    max = Math.max(0, ...terms.map((t) => Math.log(t.upper)))
  const x = (v: number) => 263 + (356 * (Math.log(v) - min)) / (max - min)
  const ticks = [1]
  for (const side of [min, max]) {
    for (const fraction of [1, 0.5]) {
      const raw = Math.exp(side * fraction)
      const rounded = Number(raw.toPrecision(2))
      const value = Math.abs(x(raw) - x(rounded)) < 10 ? rounded : raw
      if (ticks.every((t) => Math.abs(x(t) - x(value)) > 57)) ticks.push(value)
    }
  }
  const height = 144 + terms.length * 41
  const header = report.plan.endpoint + ' · ' + report.plan.unit + ' from ' + report.plan.origin
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="175mm"
      height={(175 * height) / 900 + 'mm'}
      viewBox={'0 0 900 ' + height}
      role="img"
      aria-label="Cox hazard ratios and 95% Wald intervals"
      fontFamily="Arial, sans-serif"
      fontSize="15"
      fill="#1c3948"
    >
      <title>{header}</title>
      <rect width="900" height={height} fill="white" />
      <text x="18" y="24" fontWeight="bold" fontSize="13" letterSpacing="1" fill="#00685f">
        {report.synthetic ? 'SYNTHETIC EXAMPLE  /  ' : ''}COX PROPORTIONAL HAZARDS
      </text>
      <text x="18" y="48" fontSize={Math.min(17, 850 / header.length)}>
        {header}
      </text>
      <rect x="10" y="62" width="880" height="26" rx="3" fill="#ecf2f6" />
      <g fontSize="14" fontWeight="bold">
        <text x="18" y="80">
          Comparison or predictor
        </text>
        <text x="440" y="80" textAnchor="middle">
          Hazard ratio · log scale
        </text>
        <text x="879" y="80" textAnchor="end">
          HR [95% Wald CI]
        </text>
      </g>
      {ticks.map((t) => (
        <g key={t}>
          <path
            d={'M' + x(t) + ' 88V' + (height - 47)}
            stroke={t === 1 ? '#6c7f8f' : '#dbe5ec'}
            strokeDasharray={t === 1 ? '4 3' : undefined}
          />
          <text
            x={x(t)}
            y={height - 30}
            textAnchor="middle"
            fontSize={Math.min(13, 76 / String(t).length)}
          >
            {t}
          </text>
        </g>
      ))}
      {terms.map((t, i) => {
        const text = fmt(t.hr) + ' [' + fmt(t.lower) + ', ' + fmt(t.upper) + ']'
        const short = Array.from(t.name)
        return (
          <g key={i} transform={'translate(0 ' + (110 + i * 41) + ')'}>
            <title>{t.name + ' · ' + text}</title>
            <text x="18" y="5" fontSize={Math.min(15, 300 / Math.min(short.length, 28))}>
              {short.length > 28 ? short.slice(0, 24).join('') + '… #' + (i + 1) : t.name}
            </text>
            <path
              d={'M' + x(t.lower) + ' -5v10m0 -5H' + x(t.upper) + 'm0 -5v10'}
              fill="none"
              stroke="#224f75"
              strokeWidth="2"
            />
            <circle cx={x(t.hr)} r="6.5" fill="#03736a" stroke="white" strokeWidth="1.4" />
            <text x="879" y="5" textAnchor="end" fontSize={Math.min(15, 365 / text.length)}>
              {text}
            </text>
          </g>
        )
      })}

      <text x="18" y={height - 8} fontSize="12" fill="#495d6f">
        Efron ties · Numeric effects per unit · Model-based intervals · Associations only
      </text>
    </svg>
  )
}
function CoxResults({ fit, report }: { fit: Fit; report: SurvivalReport }) {
  const [error, fail] = useState('')
  const events = report.curves.reduce((s, c) => s + c.events, 0)
  const alert =
    (fit.km?.global && fit.km.global.p < 0.05) ||
    fit.km?.individual.some((v) => v && v.p < 0.05) ||
    (fit.ph && fit.ph.p < 0.05) ||
    fit.coefficients.some((c) => c.ph && c.ph.p < 0.05)
  async function svg() {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      download(
        'solvio-cox.svg',
        renderToStaticMarkup(<HazardFigure report={report} fit={fit} />),
        'image/svg+xml',
      )
    } catch {
      fail('Could not export the hazard ratio figure.')
    }
  }
  return (
    <>
      <div className="study-actions">
        <h3>Cox proportional hazards</h3>
        <button className="subtle" onClick={() => void svg()}>
          Hazard ratios SVG
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <p>
        {events} events · {fit.coefficients.length} coefficients · Efron ties · Likelihood ratio{' '}
        {summary(fit.likelihoodRatio)}
      </p>
      {events < 10 * fit.coefficients.length && (
        <p className="km-caution">
          Few events per coefficient. Estimates and intervals may be unstable.
        </p>
      )}
      <div className="study-scroll">
        <HazardFigure report={report} fit={fit} />
      </div>
      <div className="study-scroll">
        <table aria-label="Cox coefficients">
          <thead>
            <tr>
              <th>Term</th>
              <th>HR [95% CI]</th>
              <th>Log HR</th>
              <th>Std. error</th>
              <th>Wald p</th>
              <th>PH check p</th>
            </tr>
          </thead>
          <tbody>
            {fit.coefficients.map((c, i) => (
              <tr key={i}>
                <td>{c.name}</td>
                <td>
                  {fmt(c.hr)} [{fmt(c.lower)}, {fmt(c.upper)}]
                </td>
                <td>{fmt(c.estimate)}</td>
                <td>{fmt(c.se)}</td>
                <td>{pValue(c.p)}</td>
                <td>{c.ph ? pValue(c.ph.p) : 'Unavailable'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h4>Proportional hazards check</h4>
      {fit.km && (
        <p>
          KM time · global p {fit.km.global ? pValue(fit.km.global.p) : 'unavailable'} ·{' '}
          {fit.coefficients
            .map(
              (c, i) =>
                c.name +
                ' p ' +
                (fit.km!.individual[i] ? pValue(fit.km!.individual[i]!.p) : 'unavailable'),
            )
            .join(' · ')}
        </p>
      )}
      <p className={alert || !fit.ph ? 'km-caution' : ''}>{phInterpretation(fit)}</p>
      <p className={alert || !fit.ph ? 'km-caution' : ''}>
        {fit.ph
          ? 'Elapsed time · global score ' + summary(fit.ph)
          : 'Global check unavailable. Too little independent variation over time.'}
      </p>
      <p>
        The score checks test linear changes in log hazard ratio on each indicated time scale. Wald
        tests are two-sided. P-values are unadjusted. Hazard ratios describe associations
        conditional on the selected terms.
      </p>
    </>
  )
}
export function InferenceResults({ report }: { report: SurvivalReport }) {
  const { logRank, cox } = report.inference!
  const rank = logRank?.result
  return (
    <div className="km-inference">
      <div className="study-actions">
        <strong>
          {report.curves.reduce((n, c) => n + c.n, 0)} participants · {report.plan.endpoint}
        </strong>
        <button
          className="subtle"
          onClick={() => download('solvio-comparisons.csv', inferenceCSV(report), 'text/csv')}
        >
          Comparisons CSV
        </button>
        {report.sha256 && (
          <button
            className="subtle"
            onClick={() =>
              download('solvio-survival.json', JSON.stringify(report, null, 2), 'application/json')
            }
          >
            Run JSON
          </button>
        )}
      </div>
      {logRank?.error && (
        <p className="km-caution" role="alert">
          Log-rank test unavailable. {logRank.error}
        </p>
      )}
      {rank && (
        <>
          <h3>Global log-rank test</h3>
          <p>{summary(rank)} · Unadjusted comparison of survival across cohorts</p>
          <div className="study-scroll">
            <table aria-label="Log-rank events">
              <thead>
                <tr>
                  <th>Cohort</th>
                  <th>Participants</th>
                  <th>Observed</th>
                  <th>Expected</th>
                  <th>Observed − expected</th>
                </tr>
              </thead>
              <tbody>
                {report.curves.map((c, i) => (
                  <tr key={i}>
                    <td>{c.name}</td>
                    <td>{c.n}</td>
                    <td>{c.events}</td>
                    <td>{fmt(rank.expected[i])}</td>
                    <td>{fmt(c.events - rank.expected[i])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rank.expected.some((n) => n < 5) && (
            <p className="km-caution">
              Sparse expected events. The chi-square approximation may be unreliable.
            </p>
          )}
        </>
      )}
      {cox?.error && (
        <p className="km-caution" role="alert">
          Cox regression unavailable. {cox.error}
        </p>
      )}
      {cox?.result && <CoxResults fit={cox.result} report={report} />}
      <p>
        Review assumptions with a statistician. Exports include selected term and group names. Keep
        the original file for replay.
      </p>
    </div>
  )
}
