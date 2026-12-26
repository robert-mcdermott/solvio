import { useState } from 'react'
import { AdjustedPlot } from './AdjustedPlot'
import type { ClinicalInfo } from './ClinicalStream'

type Interval = { estimate: number; low: number; high: number }
type Fit = { warning?: string; effect?: Interval }
export type EndpointSpec = { family: 'binary' | 'cox' | 'mixed'; roles: string[] }
export type EndpointResult = {
  complete: number
  warning?: string
  risk?: Fit & { counts?: number[][] }
  odds?: Fit
  adjusted?: Fit
  crudeCox?: Fit
  cox?: Fit & {
    ph?: number | null
    events?: number[]
    periods?: { cut: number; early: Fit; late: Fit }
  }
  participants?: number
  repeated?: number[]
  within?: { estimate?: number; warning?: string }
  mixed?: Fit & { slope?: number; icc?: number; residual?: number; interceptVariance?: number }
}

const fmt = (n: number) => String(+n.toPrecision(4))
const term = (e: Interval) =>
  fmt(e.estimate) + ' (95% CI ' + fmt(e.low) + ' to ' + fmt(e.high) + ')'
export function endpointLabel({ family, roles: r }: EndpointSpec) {
  const cov = r.slice(family === 'binary' ? 2 : family === 'cox' ? 3 : 4)
  const label =
    family === 'binary'
      ? 'Logistic regression · ' + r[0] + ' by ' + r[1]
      : family === 'cox'
        ? 'Cox regression · ' + r[1] + ' over ' + r[0] + ' by ' + r[2]
        : 'Random intercept · ' +
          r[0] +
          ' over ' +
          r[1] +
          ' within ' +
          r[2] +
          (r[3] ? ' by ' + r[3] : '')
  return label + (cov.length ? ', adjusted for ' + cov.join(', ') : '')
}

function finding(spec: EndpointSpec, d: EndpointResult) {
  const { family, roles: r } = spec
  const primary = d.mixed ?? d.cox ?? d.adjusted ?? d.odds
  const comparison = d.crudeCox ?? (d.adjusted ? d.odds : undefined)
  const axis =
    family === 'binary'
      ? 'Odds ratio'
      : family === 'cox'
        ? 'Hazard ratio'
        : r[3]
          ? 'Slope difference'
          : 'Time slope'
  const group = family === 'binary' ? r[1] : family === 'cox' ? r[2] : r[3]
  const label = family === 'cox' ? r[1] : r[0]
  const ref = family === 'mixed' ? 0 : 1
  const e = primary?.effect
  const caution = d.cox?.ph != null && d.cox.ph < 0.05
  const secondary = comparison?.effect?.estimate ?? d.within?.estimate
  const reversed = e && secondary !== undefined && (e.estimate - ref) * (secondary - ref) < 0
  const interpretation = !e
    ? (d.warning ?? primary?.warning ?? 'Estimate unavailable.')
    : caution
      ? 'The hazard contrast may vary over time. A single hazard ratio can obscure that variation.'
      : reversed
        ? 'The direction changes in the sensitivity analysis. Treat this association as unstable.'
        : e.low <= ref && e.high >= ref
          ? 'The interval includes ' + ref + '. The direction remains uncertain.'
          : family === 'mixed'
            ? group
              ? 'The estimated slope is ' + (e.low > 0 ? 'higher' : 'lower') + ' in group 1.'
              : 'The mean trajectory ' + (e.low > 0 ? 'increases' : 'decreases') + ' with time.'
            : 'Group 1 has ' +
              (e.low > 1 ? 'higher' : 'lower') +
              ' estimated ' +
              (family === 'binary' ? 'odds' : 'hazard') +
              ' of ' +
              label +
              '.'
  return { primary, comparison, axis, group, label, interpretation }
}
type Entry = { spec: EndpointSpec; data: EndpointResult; name: string; total: number }
function Endpoint({ spec, data: d, name, total }: Entry) {
  const { primary, comparison, axis, group } = finding(spec, d)
  const [picked, select] = useState(0)
  const periods = d.cox?.periods
  const estimates = [
    { label: comparison ? 'Adjusted' : d.mixed ? 'Mixed model' : 'Crude', fit: primary },
    { label: 'Crude · same rows', fit: comparison },
    { label: 'Early', fit: periods?.early },
    { label: 'Later', fit: periods?.late },
  ].flatMap(({ label, fit }) => (fit?.effect ? [{ label, ...fit.effect }] : []))
  const active = estimates[picked]
  return (
    <section>
      <h4>{endpointLabel(spec)}</h4>
      <p>
        {name} · {d.complete.toLocaleString()} of {total.toLocaleString()} records complete ·{' '}
        {(total - d.complete).toLocaleString()} excluded for missing values.{' '}
        {group && group + ' = 1 versus 0.'}
      </p>
      {d.risk?.counts && (
        <p>
          {d.risk.counts
            .map(
              ([n, y], i) =>
                'Group ' +
                i +
                ' · ' +
                y.toLocaleString() +
                ' of ' +
                n.toLocaleString() +
                ' (' +
                fmt((100 * y) / n) +
                '%)',
            )
            .join(' · ')}
          . {d.risk.effect && 'Crude risk difference ' + term(d.risk.effect) + '.'}
        </p>
      )}
      {d.cox?.events && (
        <p>
          Events in groups 0 and 1 · {d.cox.events.map((n) => n.toLocaleString()).join(' and ')}.{' '}
          {d.cox.ph == null
            ? 'Insufficient timing variation for a proportional hazards check.'
            : 'Group × log time score test ' +
              (d.cox.ph < 0.0001 ? 'p < 0.0001' : 'p = ' + fmt(d.cox.ph)) +
              '. This checks one possible departure from proportional hazards.'}
        </p>
      )}
      {periods && (
        <p>
          Solvio investigated the timing signal by splitting follow-up at the median observed event
          time ({spec.roles[0]} = {fmt(periods.cut)}). Early estimates include events at the cut.
          Later estimates apply only to participants still at risk after it. These exploratory
          estimates can reflect changes in who remains under observation.{' '}
          {periods.early.warning && 'Early period · ' + periods.early.warning + ' '}
          {periods.late.warning && 'Later period · ' + periods.late.warning}
        </p>
      )}
      {d.repeated && (
        <p>
          {d.repeated.reduce((a, b) => a + b, 0).toLocaleString()} of{' '}
          {d.participants!.toLocaleString()} participants had repeated observations.{' '}
          {d.mixed?.icc != null && (
            <>
              Intraclass correlation {fmt(d.mixed.icc)}.{' '}
              {d.mixed.icc === 0 && 'The random intercept variance reached zero. '}
              {group &&
                'Estimated slopes for groups 0 and 1 are ' +
                  fmt(d.mixed.slope!) +
                  ' and ' +
                  fmt(d.mixed.slope! + d.mixed.effect!.estimate) +
                  '. '}
            </>
          )}
          {d.within?.estimate != null
            ? 'After subtracting each participant’s own means, the ' +
              axis.toLowerCase() +
              ' is ' +
              fmt(d.within.estimate) +
              '.'
            : d.within?.warning}
        </p>
      )}
      {comparison?.warning && <p>Crude estimate unavailable. {comparison.warning}</p>}
      {active && (
        <>
          <AdjustedPlot
            chart={{
              title: endpointLabel(spec),
              axis,
              synthetic: false,
              rows: estimates.map((e) => ({ label: e.label, value: e.estimate })),
              bounds: estimates.map((e) => [e.low, e.high]),
            }}
            picked={picked}
            select={select}
          />
          <p>
            {active.label} · {axis.toLowerCase()} {term(active)}.
          </p>
        </>
      )}
    </section>
  )
}

export function EndpointReport({
  info,
  names,
}: {
  info: Extract<ClinicalInfo, { endpoints: EndpointSpec[][] }>
  names: string[]
}) {
  const entries = info.endpoints.flatMap((plans, i) =>
    plans.map((spec, j) => {
      const c = info.report!.cohorts[i]
      return { spec, name: names[i], total: c.total, data: c.endpoints[j] }
    }),
  )
  const families = new Set(entries.map((e) => e.spec.family))
  return (
    <>
      <h3>
        {families.size > 1
          ? 'Multi-outcome investigation'
          : entries.length > 1
            ? 'Cross-cohort investigation'
            : 'Model results'}
      </h3>
      {info.kind === 'outcomes' && families.size < 3 && (
        <p>
          Only recognized endpoints are shown. No{' '}
          {(['binary', 'cox', 'mixed'] as const)
            .filter((f) => !families.has(f))
            .map((f) =>
              f === 'binary'
                ? 'binary response'
                : f === 'cox'
                  ? 'time-to-event outcome'
                  : 'repeated score',
            )
            .join(' or ')}{' '}
          was identified.
        </p>
      )}
      <ul>
        {entries.map(({ spec, data, name }, i) => {
          const { label, axis, primary, interpretation } = finding(spec, data)
          return (
            <li key={i}>
              <strong>
                {info.endpoints.length > 1 ? name + ' · ' : ''}
                {label}
              </strong>{' '}
              · {primary?.effect && axis + ' ' + term(primary.effect) + '. '}
              {interpretation}
            </li>
          )
        })}
      </ul>
      <p>
        Exploratory associations.{' '}
        {entries.length > 1 &&
          'Endpoints can share participants and use different complete records. Intervals are pointwise, without adjustment for multiple comparisons. Results are not pooled. '}
        Missing outcomes can bias estimates. No causal effect is established.
      </p>
      {entries.map((e, i) => (
        <Endpoint key={i} {...e} />
      ))}
      <details>
        <summary>Methods and verified stages</summary>
        <p>
          Models use complete records separately per endpoint and numeric baseline adjustments where
          specified. Intervals use a normal approximation. Group contrasts compare 1 with 0.
        </p>
        {families.has('binary') && (
          <p>
            Grouped binomial logistic regression for the odds ratio. Risks and their difference are
            unadjusted. Assumes one independent observation per participant.
          </p>
        )}
        {families.has('cox') && (
          <p>
            Cox partial likelihood with Breslow ties, positive follow-up, one record per
            participant, 1 for events and 0 for right censoring. Assumes independent censoring
            conditional on predictors. The diagnostic tests the group coefficient against log time,
            leaving the other effects fixed over time. When the score test gives p &lt; 0.05, Solvio
            also fits separate models through and after the lower median event time. These
            exploratory intervals do not account for selecting this follow-up.
          </p>
        )}
        {families.has('mixed') && (
          <p>
            Linear mixed model with a participant random intercept fitted by restricted maximum
            likelihood. The contrast is change per time unit, or the group × time interaction when
            grouped. The sensitivity analysis removes time-invariant participant differences. The
            model assumes linear change, independent residuals conditional on the intercept and
            ignorable missingness. Informative dropout can distort slopes.
          </p>
        )}
        <ol>
          {info.verified.map((v, i) => (
            <li key={i}>
              {names[v.cohort]} · {v.stage.split(':')[1]} ·{' '}
              {v.usage
                ? v.usage.alias + ' · ' + fmt(v.usage.seconds) + ' s, checked on coordinator'
                : 'project coordinator'}
            </li>
          ))}
        </ol>
      </details>
    </>
  )
}
