import type { Fit } from './storageSummary'
type Term = Fit['terms'][number]
const scenarios = {
  low_covariates: 'Missing numeric covariates at their lower quartiles',
  high_covariates: 'Missing numeric covariates at their upper quartiles',
  low_outcome: 'Missing outcomes one residual SD below predictions',
  high_outcome: 'Missing outcomes one residual SD above predictions',
  influence: 'Without the record with the largest Cook’s distance',
}
export type Investigation = {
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
  scenarios: { kind: keyof typeof scenarios; rows: number; slope: number | null }[]
  interaction: { counts: number[]; first: Term; second: Term; difference: Term } | null
  withheld: 'sparse' | 'variation' | 'unstable' | null
}
const fmt = (n: number) => String(+n.toPrecision(5))
const ci = (t: Term) => fmt(t.value) + ' (95% CI ' + fmt(t.low) + ' to ' + fmt(t.high) + ')'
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

// Show only effects on the same exposure scale together.
export function comparisons(fit: Fit) {
  const d = fit.investigation
  if (!d) return fit.terms
  const g = d.interaction
  return [
    { ...d.pair, label: 'Crude · available pairs' },
    { ...d.common, label: 'Crude · complete rows' },
    { ...fit.terms[0], label: 'Adjusted · complete rows' },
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
  const largest = d.omitted.reduce((best, t) =>
    magnitude(t.value) > magnitude(best.value) ? t : best,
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
  const findings = [
    {
      title: 'Adjustment and selection',
      lines: [
        'The adjusted ' +
          (ratio ? scale.toLowerCase() : 'coefficient') +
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
    ...(diagnostics ? [diagnostics] : []),
    {
      title: 'Alternative explanations',
      lines: [
        ...(effects.length > 1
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
            : 'The interaction interval excludes zero. Treat this exploratory contrast as a finding to verify independently.'),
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
  return findings
}
