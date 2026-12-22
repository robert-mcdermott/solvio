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
const reversed = (a: number, b: number) => a * b < 0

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
  const change = main.value - d.common.value
  const largest = d.omitted.reduce((best, t) =>
    Math.abs(t.value - main.value) > Math.abs(best.value - main.value) ? t : best,
  )
  const effects = d.omitted.map((t) => 'Omitting ' + t.label + ' gives ' + ci(t) + '.')
  const g = d.interaction
  const direction =
    main.low > 0
      ? 'The adjusted interval lies above zero.'
      : main.high < 0
        ? 'The adjusted interval lies below zero.'
        : 'The adjusted interval includes zero, so the direction remains uncertain.'
  const findings = [
    {
      title: 'Adjustment and selection',
      lines: [
        'The adjusted coefficient for ' + exposure + ' is ' + ci(main) + '. ' + direction,
        'The crude estimate is ' +
          ci(d.pair) +
          ' for ' +
          d.available +
          ' observed pairs. On the ' +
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
          (reversed(main.value, d.common.value) ? 'Its sign reverses. ' : '') +
          'Changes can reflect confounding, correlated predictors or inappropriate adjustment. Check when each variable was measured.',
        ...coding,
      ],
    },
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
          '.',
        ...d.scenarios.map(
          (s) =>
            scenarios[s.kind] +
            ' (n = ' +
            s.rows +
            ') · ' +
            (s.slope === null
              ? 'estimate unavailable because the refit was unstable'
              : fmt(s.slope) + (reversed(s.slope, main.value) ? ' · sign reversed' : '')) +
            '.',
        ),
        ...(fit.missing
          ? [
              d.scenarios.length === 1
                ? 'No missing outcomes or numeric adjustment fields could be varied with the other required fields observed.'
                : 'These are separate hypothetical refits. Quartiles use eligible records with observed outcome, exposure and categorical fields. Outcome shifts use the complete-record model and require every predictor. Exposure and category gaps stay excluded. These point estimates omit imputation uncertainty.',
            ]
          : ['No missing fields required a sensitivity scenario.']),
        'The influence check removes one record for comparison only. The primary fit retains it.',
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
        'Slope difference (' +
          g.second.label +
          ' minus ' +
          g.first.label +
          ') · ' +
          ci(g.difference) +
          '. ' +
          (g.difference.low <= 0 && g.difference.high >= 0
            ? 'The interval includes zero. A subgroup difference is unresolved, and equivalence has not been established.'
            : 'The interaction interval excludes zero. Treat this exploratory contrast as a finding to verify independently.'),
      ],
    })
  } else if (d.withheld) {
    findings.push({
      title: 'Subgroup differences',
      lines: [
        'Interaction withheld. ' +
          {
            sparse: 'A subgroup has fewer than five complete observations.',
            variation: 'Exposure does not vary within both groups.',
            unstable: 'The interaction model could not be estimated reliably.',
          }[d.withheld],
      ],
    })
  }
  return findings
}
