import {
  robustness,
  refinementTerms,
  type Refinement,
  type Challenge,
  challengeTerms,
} from './storedRobustness.ts'
import type { Fit, PreviousModel } from './storageSummary'
type Term = Fit['terms'][number]
type Effect = Pick<Term, 'value' | 'low' | 'high'>
type Candidate = { slope: boolean; curved: boolean; aic: number }
export type Trajectory = {
  candidates: Candidate[]
  selected: number
  start: number
  end: number
  slopeSD: number
  effect: Effect
  curve: Effect[]
  pooled?: {
    effect: Effect
    seed: number
    draws: number
    within: number
    between: number
  } | null
}
type Sensitivity = { used?: number | null; participants?: number | null; effect?: Effect | null }
type Longitudinal = {
  quality?: {
    fields: { field: string; negative: number; extreme: number }[]
    flagged: number
    screened?: Sensitivity | null
    lab?: {
      noPrior: number
      stale: number
      missing: number
      windows: (Sensitivity & { days: number; matched: number; invalid?: boolean })[]
    } | null
  } | null
  trajectory?: Trajectory | null
  time: string
  minGap: number
  maxGap: number
  intact: number
  sameDay: number
  gaps: number
  trailing: number
  changing: number
  effect?: Effect | null
  within?: Effect | null
  between?: Effect | null
  complete?: Effect | null
  exact?: Effect | null
  lower?: number | null
  higher?: number | null
  icc?: number | null
  residual?: number | null
}
const scenarios = {
  low_covariates: 'Missing numeric covariates at their lower quartiles',
  high_covariates: 'Missing numeric covariates at their upper quartiles',
  low_outcome: 'Missing outcomes one residual SD below predictions',
  high_outcome: 'Missing outcomes one residual SD above predictions',
  influence: 'Without the record with the largest Cook’s distance',
}
export type SiteFit = (Term & { se: number }) | keyof typeof siteReasons
export const siteReasons = {
  few: 'Fewer than 12 complete rows',
  few_events: 'Too few events or non-events',
  few_clusters: 'Too few independent or repeated participants',
  variation: 'Insufficient variation or dependent predictors',
  unstable: 'Unstable fit',
  empty: 'No complete rows to omit',
}
export type SiteChecks = {
  profiles?:
    | {
        available: number
        missing: number[]
        summaries: (number | number[])[]
        crude: SiteFit
        inclusive: SiteFit
      }[]
    | null
  rows: { total: number; used: number; local: SiteFit; omitted: SiteFit }[]
  heterogeneity: { q: number; df: number; p: number; i2: number } | null
}
export type Investigation = {
  updated?: {
    effect: Term
    intervals: number
    updated: number
    ignored: number
    missing: number
  } | null
  longitudinal?: Longitudinal | null
  individual?: (Term | null)[] | null
  sites?: SiteChecks | null
  challenge?: Challenge | null
  refinement?: Refinement | null
  comparison?: {
    previous: PreviousModel
    used: number
    shared: number
    estimate: Term
    before: Term | null
    after: Term | null
  } | null
  diagnostics?:
    | { family: 'logistic'; events: number; brier: number }
    | { family: 'cox'; field: string; events: number; ph: number | null }
    | {
        family: 'repeated'
        field: string
        participants: number
        singletons: number
        largest: number
      }
    | null
  available: number
  pair: Term
  common: Term
  missing: number[]
  coding: { field: string; reference: string; comparison: string }[]
  omitted: Term[]
  scenarios: {
    kind: keyof typeof scenarios
    rows: number
    slope: number | null
  }[]
  interaction: {
    counts: number[]
    first: Term
    second: Term
    difference: Term
  } | null
  withheld: 'sparse' | 'variation' | 'unstable' | null
}
const fmt = (n: number) => String(+n.toPrecision(5))
const ci = (t: Effect) => fmt(t.value) + ' (95% CI ' + fmt(t.low) + ' to ' + fmt(t.high) + ')'
export function effectScale(fit: Fit) {
  const family = fit.investigation?.diagnostics?.family
  return family === 'logistic' ? 'Odds ratio' : family === 'cox' ? 'Hazard ratio' : 'Estimate'
}

export function limitations(fit: Fit) {
  return (
    (fit.investigation?.diagnostics?.family === 'repeated'
      ? 'Intervals assume independent participants. Correlation within participants is allowed.'
      : 'Intervals assume independent observations.') +
    ' Intervals are unadjusted for multiple comparisons. Check study design, units and potential confounding. These estimates alone cannot establish causality.'
  )
}

function diagnosticSection(fit: Fit) {
  const d = fit.investigation?.diagnostics
  if (!d) return
  const lines: string[] = []
  if (d.family === 'repeated') {
    lines.push(
      fit.used +
        ' observations from ' +
        d.participants +
        ' participants grouped by ' +
        d.field +
        '. ' +
        d.singletons +
        ' contributed one observation. The largest cluster contains ' +
        d.largest +
        ' observations.',
      'This marginal model gives each observed row equal weight. The estimate may combine differences within and between participants. Visit frequency and informative dropout can affect it.',
    )
    if (d.participants < 30)
      lines.push(
        'Few independent participants contribute to this fit. Treat the cluster-robust interval cautiously.',
      )
    if (d.largest / fit.used > 0.1)
      lines.push(
        'One participant contributes over 10% of observations. Review the participant omission check.',
      )
  } else {
    lines.push(
      d.events +
        ' events and ' +
        (fit.used - d.events) +
        (d.family === 'cox'
          ? ' censored observations. Event field · ' + d.field + '.'
          : ' non-events.') +
        ' Event coding uses 1, yes or true. Verify this definition.',
    )
    if (
      (d.family === 'cox' ? d.events : Math.min(d.events, fit.used - d.events)) <
      fit.terms.length * 10
    )
      lines.push(
        'Sparse outcomes relative to the number of predictors. Estimates and intervals may be unstable.',
      )
    if (d.family === 'logistic') {
      const rate = d.events / fit.used
      lines.push(
        'In-sample Brier score ' +
          fmt(d.brier) +
          ' versus ' +
          fmt(rate * (1 - rate)) +
          ' for a constant event probability. Lower scores indicate smaller squared prediction errors. This comparison does not measure performance on new data.',
        'Odds ratios describe relative odds. They cannot be interpreted as risk ratios.',
      )
    } else {
      lines.push(
        d.ph === null
          ? 'The exposure proportional hazards check could not be estimated. Check variation in event times.'
          : 'Proportional hazards check for the exposure only · log-time score test p = ' +
              fmt(d.ph) +
              '. ' +
              (d.ph < 0.05
                ? 'The association may vary over time. A single hazard ratio can obscure this change.'
                : 'No clear time trend was detected. This does not establish proportional hazards.'),
        'Review censoring and the remaining predictors. A hazard ratio alone cannot establish an absolute risk difference.',
      )
    }
  }
  return { title: 'Model diagnostics', lines }
}

function modelComparison(fit: Fit) {
  const c = fit.investigation?.comparison
  if (!c) return
  const adjusted = (names: string[]) =>
    names.length > 1 ? 'adjusted for ' + names.slice(1).join(', ') : 'unadjusted'
  const current = fit.terms[0]
  const ratio = effectScale(fit) !== 'Estimate'
  const ref = ratio ? 1 : 0
  const lines = [
    'Previous model · ' +
      adjusted(c.previous.predictors) +
      ' · ' +
      ci(c.estimate) +
      ' on ' +
      c.used +
      ' rows.',
    'Revised model · ' +
      adjusted(fit.terms.map((t) => t.label)) +
      ' · ' +
      ci(current) +
      ' on ' +
      fit.used +
      ' rows.',
  ]
  const nowGroup =
    fit.investigation?.interaction || fit.investigation?.withheld
      ? fit.investigation.coding.at(-1)?.field
      : undefined
  if (nowGroup || c.previous.subgroup)
    lines.push(
      'Subgroup check · previous ' +
        (c.previous.subgroup ?? 'none') +
        ' · revised ' +
        (nowGroup ?? 'none') +
        '. The primary estimates exclude interactions.',
    )
  const a = c.before,
    b = c.after
  if (!a || !b) {
    lines.push(
      'Only ' +
        c.shared +
        ' complete records overlap or a shared fit was unstable. The effect of changing the adjustment set cannot be isolated from differences in the included records.',
    )
  } else {
    lines.push(
      'On the same ' +
        c.shared +
        ' rows, the ' +
        (ratio ? effectScale(fit).toLowerCase() : 'coefficient') +
        ' for ' +
        current.label +
        ' changed from ' +
        ci(a) +
        ' to ' +
        ci(b) +
        '.',
    )
    const direction = (t: Term) => (t.low > ref ? 1 : t.high < ref ? -1 : 0)
    const was = direction(a),
      now = direction(b)
    const interpretation =
      was && now && was !== now
        ? 'The intervals lie on opposite sides of the null. Verify the adjustment choices and coding.'
        : was && !now
          ? 'The revised interval now includes the null. The direction is less certain.'
          : !was && now
            ? 'Only the revised interval excludes the null. Evidence for a direction is sensitive to adjustment.'
            : !now
              ? 'Both intervals include the null. The direction remains uncertain.'
              : 'Both intervals remain ' + (now > 0 ? 'above' : 'below') + ' the null.'
    lines.push(
      interpretation +
        ' The null is ' +
        (ratio ? 'one.' : 'zero.') +
        ' These are separate intervals, without a test of the change between models.',
    )
    if (c.shared < fit.used || c.shared < c.used)
      lines.push(
        'Missing values changed which records were included. Use the shared rows to assess the adjustment change. The primary estimates use each model’s own complete records.',
      )
  }
  return { title: 'Model comparison', lines }
}

function mixedTerms(m?: Longitudinal | null) {
  if (!m) return []
  const rows: [string, Effect | null | undefined][] = [
    ['Selected trajectory', m.trajectory?.effect],
    ['Multiple imputation', m.trajectory?.pooled?.effect],
    ['Linear · random intercept', m.effect],
    ['Mixed · Within participants', m.within],
    ['Mixed · Between participants', m.between],
    ['Mixed · intact histories', m.complete],
    ['Mixed · same day', m.exact],
    ['Mixed · flags omitted', m.quality?.screened?.effect],
  ]
  for (const w of m.quality?.lab?.windows ?? [])
    if (w.effect && (w.effect.value !== m.effect?.value || w.effect.low !== m.effect?.low))
      rows.push(['Mixed · ' + w.days + '-day window', w.effect])
  return rows.flatMap(([label, t]) => (t ? [{ ...t, label }] : []))
}

function trajectorySections(fit: Fit, m: Longitudinal) {
  const model = m.trajectory
  if (!model) return []
  const choice = model.candidates[model.selected]
  const name = (c: Candidate) =>
    (c.curved ? 'Quadratic' : 'Linear') +
    ' time with ' +
    (c.slope ? 'participant-specific intercepts and slopes' : 'participant-specific intercepts')
  const exposure = fit.terms[0].label
  const summary = [
    name(choice) +
      '. ' +
      (m.time === exposure
        ? 'Average change per ' + m.time + ' across the observed range'
        : 'Estimate per unit of ' + exposure) +
      ' is ' +
      ci(model.effect) +
      '.',
  ]
  const p = model.pooled
  if (p) {
    const a = model.effect,
      b = p.effect
    const interpretation =
      a.value * b.value < 0
        ? 'The estimated direction reverses.'
        : (a.low > 0 || a.high < 0) !== (b.low > 0 || b.high < 0)
          ? 'Whether the interval includes zero depends on imputation.'
          : 'The direction and whether the interval includes zero were unchanged.'
    summary.push(
      'After multiple imputation of ' +
        m.gaps +
        ' missing outcomes, the pooled estimate is ' +
        ci(b) +
        '. ' +
        interpretation,
    )
  } else if (m.gaps) summary.push('The missing-outcome model could not be pooled.')
  if (
    model.effect.value * m.effect!.value >= 0 &&
    (model.effect.low > 0 || model.effect.high < 0) !== (m.effect!.low > 0 || m.effect!.high < 0)
  )
    summary.push(
      'The selected and linear random-intercept intervals disagree about whether zero is plausible.',
    )
  if (model.effect.value * m.effect!.value < 0)
    summary.push('The direction differs from the linear random-intercept model.')
  const lines = [
    'Compared models on the same ' +
      fit.used +
      ' complete visits by maximum likelihood. Prefer the simplest model within two AIC points of the minimum and refit by restricted maximum likelihood. Unstable or unsupported fits are omitted.',
    ...model.candidates.map(
      (c, i) =>
        name(c) + ' · AIC ' + c.aic.toFixed(2) + (i === model.selected ? ' · selected' : ''),
    ),
    'The figure shows estimated means at average covariate values over observed follow-up with pointwise 95% Wald intervals. Intervals omit model selection uncertainty. Sparse times may have little support.' +
      (choice.slope
        ? ' Estimated SD of participant slopes per unit of ' +
          m.time +
          ' is ' +
          fmt(model.slopeSD) +
          '.'
        : ''),
  ]
  if (p)
    lines.push(
      'Assuming outcomes are missing at random given the model, ' +
        p.draws +
        ' draws (seed ' +
        p.seed +
        ') vary residual scale, coefficients, participant effects and observation noise. Each completed dataset uses generalized least squares with fixed covariance ratios. Rubin pooling combines mean within-imputation variance ' +
        fmt(p.within) +
        ' and between-imputation variance ' +
        fmt(p.between) +
        '. Uncertainty in covariance ratios is omitted. Missing predictors and absent visits are not imputed.',
    )
  return [
    { title: 'Selected trajectory', lines: summary },
    { title: 'Model selection and uncertainty', lines },
  ]
}

function updatedSection(fit: Fit, u: NonNullable<Investigation['updated']>) {
  const a = fit.terms[0],
    b = u.effect
  return {
    title: 'Time-updated exposure',
    lines: [
      'The hazard ratio per unit of ' +
        b.label +
        ' is ' +
        ci(b) +
        ' using the latest observed value before each event. The baseline comparison is ' +
        ci(a) +
        '. ' +
        ((a.value - 1) * (b.value - 1) < 0 ? 'The estimates fall on opposite sides of one. ' : '') +
        'These are associations. Changes in health can influence both measurement timing and exposure.',
      fit.used +
        ' participants contributed ' +
        u.intervals +
        ' intervals. ' +
        u.updated +
        ' had updates. ' +
        u.ignored +
        ' records at or after follow-up ended were ignored. ' +
        u.missing +
        ' missing updates retained the previous value.',
      'Each participant enters at time zero with complete baseline data. A new value applies only after its measurement. Adjustments remain fixed. Both Cox fits use Breslow ties. Coefficients, diagnostics and sensitivity checks below refer to the baseline comparison. Check carry-forward assumptions and time-dependent confounding.',
    ],
  }
}

function qualitySections(fit: Fit, m?: Longitudinal | null) {
  const q = m?.quality
  if (!q || !fit.panel) return []
  const main = m.effect
  function compare(check: Sensitivity) {
    const e = check.effect
    if (!e) return 'The remaining observations could not support a stable fit.'
    const result = 'The estimate is ' + ci(e) + '.'
    if (!main) return result
    const difference = e.value - main.value
    const change =
      ' The change from the full linear mixed model is ' +
      (difference > 0 ? '+' : '') +
      fmt(difference) +
      '.'
    const direction = main.value * e.value < 0 ? ' The point estimate reverses direction.' : ''
    const includesZero = (v: Effect) => v.low <= 0 && v.high >= 0
    const interval =
      includesZero(e) === includesZero(main)
        ? ''
        : includesZero(e)
          ? ' The interval now includes zero.'
          : ' The interval now excludes zero.'
    return result + change + direction + interval
  }
  const lines = [
    q.flagged
      ? q.flagged +
        ' of ' +
        fit.panel.matched +
        ' matched visits need review. The primary analysis retains flagged values. Check source units, missing-value codes and whether extreme values are genuine.'
      : 'No matched visits were flagged by the measurement checks. These checks cannot establish clinical plausibility.',
    ...q.fields
      .filter((f) => f.extreme || f.negative)
      .map(
        (f) =>
          f.field +
          ' · ' +
          [
            f.extreme ? f.extreme + ' extreme' : '',
            f.negative ? f.negative + ' negative concentration' : '',
          ]
            .filter(Boolean)
            .join(', ') +
          ' (counts by visit).',
      ),
    'Participant and visit keys were unique within each visit file. The screen checks negative mapped concentrations and values beyond either quartile by more than three interquartile ranges. It uses matched visits, including reused draws, and skips the quartile check for fewer than 12 observations or zero spread between quartiles.',
  ]
  if (q.screened)
    lines.push(
      'Omitting flagged visits leaves ' +
        q.screened.used +
        ' complete visits from ' +
        q.screened.participants +
        ' participants. ' +
        compare(q.screened),
    )
  const sections = [{ title: 'Data quality', lines }]
  const lab = q.lab
  const t = fit.panel.timing
  if (lab && t) {
    const outside = fit.panel.rows[t.anchor] - fit.panel.matched - lab.noPrior - lab.stale
    const alternatives = lab.windows.map((w) => {
      const counts = w.days + '-day window · ' + w.matched + ' matched visits. '
      if (w.invalid)
        return (
          counts + 'Additional records could not be coded consistently. Check the source fields.'
        )
      if (w.matched === fit.panel!.matched) return counts + 'The matched records are unchanged.'
      return (
        counts + w.used + ' complete visits from ' + w.participants + ' participants. ' + compare(w)
      )
    })
    sections.push({
      title: 'Laboratory timing and missing results',
      lines: [
        lab.missing +
          ' matched visits lack a result for ' +
          fit.terms[0].label +
          ' at the latest draw. ' +
          lab.noPrior +
          ' visits preceded the first draw and ' +
          lab.stale +
          ' had only older draws outside the window. ' +
          outside +
          ' visits belonged to participants missing from at least one file.',
        'The latest draw is used even if its value is missing. Later draws never inform earlier visits.',
        'Requested ' +
          t.days +
          '-day window · ' +
          fit.used +
          ' complete visits. ' +
          (main
            ? 'The linear mixed model estimates ' + ci(main) + '.'
            : 'The linear mixed model was unavailable.'),
        ...alternatives,
        'Exploratory checks use half the lookback rounded down and twice the lookback, within 1 to 365 days. All refits use a random intercept and linear time. A change can reflect different participants or visit coverage. The requested window remains primary.',
      ],
    })
  }
  return sections
}

function mixedSections(fit: Fit, m: Longitudinal) {
  const exposure = fit.terms[0].label
  const timing = fit.panel?.timing
  const overview = {
    title: 'Repeated measurements',
    lines: [
      'Gaps between consecutive complete visits ranged from ' +
        fmt(m.minGap) +
        ' to ' +
        fmt(m.maxGap) +
        ' ' +
        m.time
          .toLowerCase()
          .replace(/^visit[ ._-]?/, '')
          .replace(/s$/, '') +
        's' +
        '.',
      'The mixed model uses linear elapsed time and a participant random intercept estimated by restricted maximum likelihood. Intervals are model-based 95% Wald intervals assuming independent participants and Gaussian random intercepts and errors.',
    ],
  }
  const main = m.effect
  if (!main)
    return [
      {
        title: 'Mixed model unavailable',
        lines: [
          'There was too little independent variation or repeated information for a stable fit. The plot shows marginal estimates only.',
        ],
      },
      overview,
    ]
  const different = (a: Effect, b: Effect) =>
    (a.low > 0 || a.high < 0) !== (b.low > 0 || b.high < 0)
  const summary = [
    'The mixed model estimates ' +
      ci(main) +
      ' per unit of ' +
      exposure +
      '. ' +
      (main.low > 0
        ? 'The interval lies above zero.'
        : main.high < 0
          ? 'The interval lies below zero.'
          : 'The direction is uncertain.'),
  ]
  if (main.value * fit.terms[0].value < 0)
    summary.push(
      'The marginal and mixed estimates have opposite signs. Check time adjustment and differences between participants.',
    )
  overview.lines.push(
    'Intraclass correlation ' +
      fmt(m.icc!) +
      ' and residual SD ' +
      fmt(m.residual!) +
      '.' +
      (m.icc === 0 ? ' The random intercept variance is at the zero boundary.' : ''),
  )
  if (m.within && m.between) {
    summary.push(
      'Within a participant, the estimated change is ' +
        ci(m.within) +
        '. Between participants, it is ' +
        ci(m.between) +
        '.',
    )
    overview.lines.push(
      m.changing +
        ' participants had changing exposure. The separate model includes both the deviation from each participant’s complete-visit mean and the mean itself. These describe associations and cannot establish temporal order.',
    )
    const contrast = fit.investigation?.challenge
    if (
      contrast?.kind === 'participants' &&
      contrast.estimates.some(
        (e, i) => e.term && e.term.value * (i ? m.between! : m.within!).value < 0,
      )
    )
      summary.push(
        'The mixed model and separate participant fits disagree on direction. Check how visit times, adjustment variables and repeated observations enter each model before interpreting change.',
      )
    if (m.within.value * m.between.value < 0)
      summary.push(
        'Within-person and between-person estimates point in opposite directions. The combined estimate can obscure this difference.',
      )
  } else if (m.changing)
    overview.lines.push(
      'Only ' +
        m.changing +
        ' participants showed variation or the separate effects were not identifiable. Within-person and between-person estimates are withheld.',
    )
  const lines: string[] = []
  const flags: string[] = []
  if (m.intact < fit.used) {
    lines.push(
      'Restricting to participants with every recorded outcome visit matched and complete retains ' +
        m.intact +
        ' visits. ' +
        (m.complete
          ? 'The estimate is ' + ci(m.complete) + '.'
          : 'Too few informative visits remain for a stable refit.'),
    )
    if (!m.complete) flags.push('The intact-history check was inconclusive.')
    else if (m.complete.value * main.value < 0)
      flags.push('Excluding incomplete histories reverses the estimated direction.')
    else if (different(main, m.complete))
      flags.push('Excluding incomplete histories changes whether the interval includes zero.')
  }
  if (m.gaps) {
    lines.push(
      m.gaps +
        ' linked visits lack an outcome but have all predictors. ' +
        m.trailing +
        ' follow the last complete visit for that participant. Setting those missing outcomes to conditional predictions minus or plus one residual SD gives slopes of ' +
        [m.lower, m.higher].map((x) => (x == null ? 'unavailable' : fmt(x))).join(' and ') +
        ', respectively. These point estimates do not account for imputation uncertainty.',
    )
    if ([m.lower, m.higher].some((x) => x != null && x * main.value < 0))
      flags.push('A missing-outcome scenario reverses the estimated direction.')
    if (m.lower == null || m.higher == null)
      flags.push('At least one missing-outcome refit failed.')
  }
  const exclusion = m.complete
    ? 'Restricting to intact histories changed the estimate from ' +
      fmt(main.value) +
      ' to ' +
      fmt(m.complete.value) +
      '. '
    : ''
  const shifted =
    m.gaps && m.lower != null && m.higher != null
      ? 'Shifting ' +
        m.gaps +
        ' missing outcomes by ±1 residual SD from predicted values gave estimates of ' +
        fmt(m.lower) +
        ' and ' +
        fmt(m.higher) +
        '. '
      : ''
  const conclusion = flags.length
    ? flags.join(' ')
    : m.intact < fit.used || m.gaps
      ? 'These checks showed no sign reversal. Informative dropout is still possible.'
      : 'All recorded outcome visits were complete and matched for participants in the fit. Unrecorded visits cannot be assessed.'
  summary.push(exclusion + shifted + conclusion)
  lines.push(
    'Checks cover recorded visits only. Unrecorded visits and people with no complete visit cannot be assessed by exclusion. Missing exposures are never filled in. Informative dropout remains possible.',
  )
  if (timing && m.sameDay < fit.used) {
    lines.push(
      'Restricting to ' +
        m.sameDay +
        ' complete visits with same-day labs ' +
        (m.exact
          ? 'gives ' + ci(m.exact) + '.'
          : 'leaves insufficient information for a stable fit.'),
    )
    if (!m.exact) summary.push('The same-day comparison was inconclusive.')
    else if (m.exact.value * main.value < 0 || different(main, m.exact))
      summary.push('The conclusion is sensitive to the laboratory time window.')
  }
  return [
    ...trajectorySections(fit, m),
    {
      title: m.trajectory ? 'Mixed-effects analysis · linear comparison' : 'Mixed-effects analysis',
      lines: summary,
    },
    overview,
    { title: 'How do missing visits affect the result?', lines },
  ]
}

// Show only effects on the same exposure scale together.
export function comparisons(fit: Fit) {
  const d = fit.investigation
  if (!d) return fit.terms
  const g = d.interaction
  const c = d.comparison
  return [
    ...(d.updated ? [{ ...d.updated.effect, label: 'Time-updated exposure' }] : []),
    ...mixedTerms(d.longitudinal),
    ...(c
      ? [
          { ...c.estimate, label: 'Previous · n = ' + c.used },
          { ...fit.terms[0], label: 'Revised · n = ' + fit.used },
          ...(c.before && c.after && (c.shared !== fit.used || c.shared !== c.used)
            ? [
                { ...c.before, label: 'Previous · shared n = ' + c.shared },
                { ...c.after, label: 'Revised · shared n = ' + c.shared },
              ]
            : []),
        ]
      : []),
    ...(d.omitted.length && !d.updated
      ? [
          ...(d.available === fit.used && d.longitudinal
            ? []
            : [{ ...d.pair, label: 'Crude · available pairs' }]),
          { ...d.common, label: 'Crude · complete rows' },
        ]
      : []),
    ...(c
      ? []
      : [
          {
            ...fit.terms[0],
            label: d.updated
              ? 'Baseline exposure'
              : d.omitted.length
                ? 'Adjusted · complete rows'
                : 'Unadjusted · complete rows',
          },
        ]),
    ...(d.individual?.flatMap((t) => (t ? [{ ...t, label: 'Add only ' + t.label }] : [])) ?? []),
    ...challengeTerms(d.challenge),
    ...(d.refinement ? refinementTerms(d.refinement) : []),
    ...d.omitted.map((t) => ({ ...t, label: 'Omit ' + t.label })),
    ...(g
      ? [
          { ...g.first, label: 'Group · ' + g.first.label },
          { ...g.second, label: 'Group · ' + g.second.label },
          g.difference,
        ]
      : []),
  ]
}

function siteSection(sites: SiteChecks, main: Term, ratio: boolean) {
  const { rows, heterogeneity: h } = sites
  const local = rows.flatMap(({ local }) => (typeof local === 'string' ? [] : [local]))
  const omissions = rows.flatMap(({ omitted }, i) =>
    typeof omitted === 'string' ? [] : [{ ...omitted, site: i + 1 }],
  )
  const ref = ratio ? 1 : 0
  const lines = [
    local.length +
      ' of ' +
      rows.length +
      ' sites support individual estimates. ' +
      (h
        ? 'Cochran’s Q = ' +
          fmt(h.q) +
          ' (' +
          h.df +
          ' df, ' +
          (h.p < 0.0001 ? 'p < 0.0001' : 'p = ' + fmt(h.p)) +
          '), I² = ' +
          h.i2.toFixed(1) +
          '%. ' +
          (h.p < 0.05
            ? 'Between-site variation warrants investigation.'
            : 'The test does not establish agreement across sites.')
        : 'Heterogeneity cannot be estimated with fewer than two eligible sites.'),
  ]
  if (h && local.length < rows.length)
    lines.push(
      'Heterogeneity describes only the ' +
        local.length +
        ' estimable sites. The other ' +
        (rows.length - local.length) +
        ' may differ.',
    )
  if (local.some((t) => t.value < ref) && local.some((t) => t.value > ref))
    lines.push(
      'Site estimates point in opposite directions. Check precision, measurement differences and case mix before interpreting the overall estimate.',
    )
  if (omissions.length) {
    const shift = (t: Term) =>
      Math.abs(ratio ? Math.log(t.value / main.value) : t.value - main.value)
    const biggest = omissions.reduce((a, b) => (shift(a) >= shift(b) ? a : b))
    const values = omissions.map((t) => t.value)
    const support = (t: Term) => (t.low > ref ? 1 : t.high < ref ? -1 : 0)
    const reversed = omissions.filter((t) => (t.value - ref) * (main.value - ref) < 0)
    const changes = omissions.filter((t) => support(t) !== support(main))
    lines.push(
      'Leaving out one site at a time gave ' +
        omissions.length +
        ' of ' +
        rows.length +
        ' estimates, ranging from ' +
        fmt(Math.min(...values)) +
        ' to ' +
        fmt(Math.max(...values)) +
        '. The largest shift was after omitting Site ' +
        biggest.site +
        ' · ' +
        ci(biggest) +
        ' compared with ' +
        fmt(main.value) +
        ' overall.',
    )
    if (reversed.length)
      lines.push(
        'The point estimate changes direction when omitting ' +
          reversed.map((t) => 'Site ' + t.site).join(', ') +
          ' individually.',
      )
    if (changes.length)
      lines.push(
        'The interval’s position relative to ' +
          ref +
          ' changes in ' +
          changes.length +
          ' omission fits.',
      )
    else
      lines.push(
        'All available omission intervals have the same relationship to ' +
          ref +
          ' as the overall interval.',
      )
  } else lines.push('No leave-one-site-out fit was estimable.')
  lines.push(
    'Each fit uses the same variables and coding. Sites follow the order of first appearance in the input or matched rows. The overall model pools rows without adjusting for site.',
  )
  if (h)
    lines.push(
      'Q uses inverse-variance weights for independent site estimates' +
        (ratio ? ' on the log scale' : '') +
        '. I² can be imprecise with few sites. Omission fits overlap and are excluded from Q.',
    )
  lines.push(
    'Check for shared participants and consistent definitions across sites. These checks assess sensitivity within this dataset. Predictive performance at a new institution remains unknown.',
  )
  return { title: 'Across institutions', lines }
}

export function investigationSections(fit: Fit) {
  const d = fit.investigation
  if (!d) return []
  const main = fit.terms[0],
    exposure = main.label
  const coding = d.coding.map(
    (c) => c.field + ' coded 1 for ' + c.comparison + ' and 0 for ' + c.reference + '.',
  )
  const diag = d.diagnostics
  const diagnostics = diagnosticSection(fit)
  const scale = effectScale(fit)
  const ratio = scale !== 'Estimate'
  const ref = ratio ? 1 : 0
  const reversed = (a: number, b: number) => (a - ref) * (b - ref) < 0
  const change = main.value - d.common.value
  const magnitude = (v: number) => Math.abs(ratio ? Math.log(v / main.value) : v - main.value)
  function scenarioLabel(kind: keyof typeof scenarios) {
    if (kind === 'influence' && diag)
      return (
        'Omitting the ' +
        (diag.family === 'repeated' ? 'participant' : 'record') +
        ' estimated to influence the exposure coefficient most'
      )
    if (diag?.family === 'logistic' && kind === 'low_outcome')
      return 'Missing outcomes treated as non-events'
    if (diag?.family === 'logistic' && kind === 'high_outcome')
      return 'Missing outcomes treated as events'
    return scenarios[kind]
  }
  const largest = d.omitted.reduce<Term | undefined>(
    (best, t) => (!best || magnitude(t.value) > magnitude(best.value) ? t : best),
    undefined,
  )
  const effects = d.omitted.map((t) => 'Omitting ' + t.label + ' gives ' + ci(t) + '.')
  const g = d.interaction
  const direction =
    main.low > ref
      ? 'The adjusted interval lies above ' + (ratio ? 'one.' : 'zero.')
      : main.high < ref
        ? 'The adjusted interval lies below ' + (ratio ? 'one.' : 'zero.')
        : 'The adjusted interval includes ' +
          (ratio ? 'one' : 'zero') +
          ', so the direction remains uncertain.'
  const comparison = modelComparison(fit)
  const review = robustness(fit)
  const mixed = d.longitudinal ? mixedSections(fit, d.longitudinal) : []
  const findings = [
    ...(d.sites ? [siteSection(d.sites, main, ratio)] : []),
    ...(d.updated ? [updatedSection(fit, d.updated)] : []),
    ...mixed.slice(0, 1),
    ...qualitySections(fit, d.longitudinal),
    ...(review
      ? [
          d.updated
            ? { ...review.conclusion, title: 'Baseline model checks' }
            : mixed.length
              ? { ...review.conclusion, title: 'Marginal model checks' }
              : review.conclusion,
        ]
      : []),
    ...(review?.challenge ? [review.challenge] : []),
    ...linkedSections(fit),
    ...mixed.slice(1),
    ...(comparison ? [comparison] : []),
    {
      title: 'Adjustment and selection',
      lines: [
        'The adjusted ' +
          (ratio ? scale.toLowerCase() : d.longitudinal ? 'marginal coefficient' : 'coefficient') +
          ' for ' +
          exposure +
          ' is ' +
          ci(main) +
          '. ' +
          direction,
        'The crude estimate is ' +
          ci(d.pair) +
          ' for ' +
          d.available +
          (diag?.family === 'cox'
            ? ' records with observed time, event status and exposure. On the '
            : ' observed pairs. On the ') +
          fit.used +
          ' complete rows it is ' +
          ci(d.common) +
          '. ' +
          (d.available === fit.used
            ? 'The same records entered both fits.'
            : 'Restricting the sample changes the estimate by ' +
              fmt(d.common.value - d.pair.value) +
              '.'),
        'Adjustment on those same rows changes the estimate by ' +
          fmt(change) +
          '. ' +
          (reversed(main.value, d.common.value)
            ? ratio
              ? 'It crosses one. '
              : 'Its sign reverses. '
            : '') +
          'Changes can reflect confounding, correlated predictors or inappropriate adjustment. Check when each variable was measured.',
        ...(ratio ? ['Adjusted and crude ratios may differ even without confounding.'] : []),
        ...coding,
      ],
    },
    ...(review ? [review.details] : []),
    ...(diagnostics ? [diagnostics] : []),
    {
      title: 'Alternative explanations',
      lines: [
        ...(effects.length > 1 && largest
          ? [
              'Removing ' +
                largest.label +
                ' changes the exposure estimate most on the same rows. This comparison cannot identify a causal confounder.',
            ]
          : []),
        ...effects,
        'All omission models retain the same complete records. Unmeasured differences and measurement error remain possible.',
      ],
    },
    {
      title: 'Missing data and influence',
      lines: [
        'Missing among ' +
          (fit.used + fit.missing) +
          ' eligible records · outcome ' +
          d.missing[0] +
          ', ' +
          fit.terms.map((t, i) => t.label + ' ' + d.missing[i + 1]).join(', ') +
          (diag && diag.family !== 'logistic' ? ', ' + diag.field + ' ' + d.missing.at(-1) : '') +
          '.',
        ...d.scenarios.map(
          (s) =>
            scenarioLabel(s.kind) +
            ' (n = ' +
            s.rows +
            ') · ' +
            (s.slope === null
              ? 'estimate unavailable because the refit was unstable'
              : fmt(s.slope) +
                (reversed(s.slope, main.value)
                  ? ratio
                    ? ' · crossed one'
                    : ' · sign reversed'
                  : '')) +
            '.',
        ),
        ...(fit.missing && diag?.family === 'cox'
          ? [
              'Missing times and event indicators stay excluded. Quartile refits vary missing numeric adjustment fields only and omit imputation uncertainty.',
            ]
          : fit.missing
            ? [
                d.scenarios.length === 1
                  ? 'No missing outcomes or numeric adjustment fields could be varied with the other required fields observed.'
                  : 'These are separate hypothetical refits. Quartiles use eligible records with observed outcome, exposure and categorical fields. Outcome scenarios require every predictor. Exposure and category gaps stay excluded. These point estimates omit imputation uncertainty.',
              ]
            : ['No missing fields required a sensitivity scenario.']),
        diag?.family === 'repeated'
          ? 'The influence check omits one entire participant. The primary fit retains all complete observations.'
          : 'The influence check removes one record for comparison only. The primary fit retains it.',
      ],
    },
  ]
  if (g) {
    const name = d.coding.at(-1)!.field
    findings.push({
      title: 'Subgroup differences',
      lines: [
        'A joint model adds the ' +
          exposure +
          ' interaction with ' +
          name +
          ', keeping the other adjustment slopes common across groups.',
        g.first.label +
          ' (n = ' +
          g.counts[0] +
          ') · ' +
          ci(g.first) +
          '. ' +
          g.second.label +
          ' (n = ' +
          g.counts[1] +
          ') · ' +
          ci(g.second) +
          '.',
        (ratio ? 'Ratio of ' + scale.toLowerCase() + 's (' : 'Slope difference (') +
          g.second.label +
          (ratio ? ' divided by ' : ' minus ') +
          g.first.label +
          ') · ' +
          ci(g.difference) +
          '. ' +
          (g.difference.low <= ref && g.difference.high >= ref
            ? 'The interval includes ' +
              (ratio ? 'one' : 'zero') +
              '. A subgroup difference is unresolved, and equivalence has not been established.'
            : 'The interaction interval excludes ' +
              (ratio ? 'one.' : 'zero.') +
              ' Treat this exploratory contrast as a finding to verify independently.'),
      ],
    })
  } else if (d.withheld) {
    findings.push({
      title: 'Subgroup differences',
      lines: [
        'Interaction withheld. ' +
          {
            sparse: 'A subgroup has too few observations, events or independent participants.',
            variation: 'Exposure does not vary within both groups.',
            unstable: 'The interaction model could not be estimated reliably.',
          }[d.withheld],
      ],
    })
  }
  if (!d.omitted.length) {
    const section = findings.find((s) => s.title === 'Adjustment and selection')!
    section.lines = [
      'Unadjusted ' +
        (ratio ? scale.toLowerCase() : 'coefficient') +
        ' for ' +
        exposure +
        ' · ' +
        ci(main) +
        ' on ' +
        fit.used +
        ' complete rows.',
      ...coding,
    ]
    findings.find((s) => s.title === 'Alternative explanations')!.lines = [
      'This fit includes the exposure alone. Other variables may account for the association.',
    ]
  }
  return findings
}

// Matching, incomplete records and changing the model are distinct selection steps.
function linkedSections(fit: Fit) {
  const d = fit.investigation
  if (!d) return []
  const panel = fit.panel
  if (panel) {
    const diag = d.diagnostics
    const lines = [
      diag?.family === 'repeated'
        ? 'The model uses ' +
          fit.used +
          ' complete visits from ' +
          diag.participants +
          ' participants. Intervals account for repeated observations within each participant.'
        : 'The model uses one outcome for each of ' +
          fit.used +
          ' participants. ' +
          panel.baseline +
          ' had measurements linked at ' +
          panel.visit +
          ' 0 before excluding incomplete rows. Later visits never replace baseline.',
      panel.common +
        ' participants appear in every file. Matching ' +
        panel.key +
        ' and ' +
        panel.visit +
        ' gives ' +
        panel.matched +
        ' visits across ' +
        panel.participants +
        ' participants.',
      ...(panel.timing
        ? [
            'For each visit in file ' +
              (panel.timing.anchor + 1) +
              ', the most recent lab record in file ' +
              (panel.timing.lab + 1) +
              ' on or before that day was eligible within ' +
              panel.timing.days +
              ' days. ' +
              panel.timing.prior +
              ' matches used earlier records. The oldest was ' +
              fmt(panel.timing.oldest) +
              ' days old. ' +
              panel.timing.distinct +
              ' distinct lab records contributed. A record can match multiple visits.',
          ]
        : []),
      ...panel.rows.map(
        (n, i) =>
          'File ' +
          (i + 1) +
          ' · ' +
          panel.people[i] +
          ' participants · ' +
          (panel.many.includes(i)
            ? i === panel.timing?.lab
              ? n + ' lab records, ' + (n - panel.timing.distinct) + ' unused'
              : n + ' visits, ' + (n - panel.matched) + ' unmatched visits'
            : n - panel.participants + ' participants without a matched visit') +
          '.',
      ),
      'Outcome from file ' +
        (panel.origins[0] + 1) +
        '. ' +
        fit.terms.map((t, i) => t.label + ' from file ' + (panel.origins[i + 1] + 1)).join(', ') +
        '.' +
        (diag?.family === 'cox' ? ' Event from file ' + (panel.origins.at(-1)! + 1) + '.' : ''),
      'Check that identifiers refer to the same participants and visit schedules across files. Missing visits and incomplete measurements may change who contributes.',
    ]
    return linkageFindings(fit, lines)
  }
  if (!fit.linkage) return []
  const total = fit.used + fit.missing
  const counts = [fit.left_only, fit.right_only]
  const lines = [
    counts
      .map(
        (n, i) =>
          'File ' +
          (i + 1) +
          ' · ' +
          total +
          ' of ' +
          (total + n) +
          ' matched (' +
          fmt((100 * total) / (total + n)) +
          '%) · ' +
          fit
            .linkage!.filter((f) => f.source === i)
            .map((f) => f.field)
            .join(', '),
      )
      .join('. ') + '.',
    'Of the ' +
      total +
      ' matches, ' +
      fit.missing +
      ' had incomplete model fields. The primary model used ' +
      fit.used +
      ' records.',
  ]
  let largest: { name: string; gap: number } | undefined
  if (counts.some((n) => n > 0)) {
    for (const m of fit.linkage) {
      if (!counts[m.source]) continue
      const a = m.matched,
        b = m.unmatched
      const observed =
        m.field + ' · observed in ' + a.n + ' matches and ' + b.n + ' unmatched records'
      if (a.mean === null || b.mean === null || a.sd === null || b.sd === null) {
        lines.push(observed + '. No mean comparison available.')
        continue
      }
      const scale = Math.hypot(a.sd, b.sd) / Math.SQRT2
      const gap = scale ? (a.mean - b.mean) / scale : undefined
      const standardized = gap !== undefined && Number.isFinite(gap)
      if (standardized && (!largest || Math.abs(gap) > Math.abs(largest.gap)))
        largest = { name: m.field, gap }
      lines.push(
        observed +
          '. Means ' +
          fmt(a.mean) +
          ' and ' +
          fmt(b.mean) +
          (standardized
            ? ' · standardized difference ' + fmt(gap)
            : ' · no estimable standardized difference') +
          '.',
      )
    }
    lines.splice(
      1,
      0,
      (largest && largest.gap !== 0
        ? 'The largest observed standardized gap was for ' +
          largest.name +
          ' (' +
          fmt(largest.gap) +
          '). '
        : '') +
        'Check how records entered each file. Estimates may not generalize to unmatched records.',
    )
    lines.push(
      'Comparisons use each observed numeric field before complete-case exclusions. Differences are matched minus unmatched means divided by the root mean square of the two sample SDs. Means require at least 10 observed values in each group and numeric coding. Differences alone cannot establish selection bias.',
    )
  }
  return linkageFindings(fit, lines)
}
function linkageFindings(fit: Fit, lines: string[]) {
  const d = fit.investigation!
  const sections = [{ title: 'Which records contributed?', lines }]
  if (d.individual) {
    const ratio = effectScale(fit) !== 'Estimate'
    const ref = ratio ? 1 : 0
    const main = fit.terms[0]
    const checks = d.individual.map((t, i) => {
      const name = fit.terms[i + 1].label
      if (!t) return 'Adding ' + name + ' alone produced no stable estimate.'
      const direction = (t.value - ref) * (main.value - ref)
      return (
        'Adding ' +
        name +
        ' alone · ' +
        ci(t) +
        '. ' +
        (direction > 0
          ? 'The point estimate also reverses.'
          : direction < 0
            ? 'The point estimate keeps the crude direction.'
            : 'The estimate reaches the null.') +
        (t.low <= ref && t.high >= ref ? ' The interval includes ' + ref + '.' : '')
      )
    })
    sections.push({
      title: 'Why did the direction change?',
      lines: [
        'On the same ' +
          fit.used +
          ' complete records, adjustment moved the ' +
          effectScale(fit).toLowerCase() +
          ' for ' +
          main.label +
          ' from ' +
          ci(d.common) +
          ' to ' +
          ci(main) +
          '. I checked each adjustment separately, keeping the exposure and records fixed.',
        ...checks,
        'These exploratory fits locate sensitivity to adjustment. Correlated measures and differences in model scale can change estimates. Check timing and the study design before interpreting a variable as a confounder.',
      ],
    })
  }
  return sections
}
