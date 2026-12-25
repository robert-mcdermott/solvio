import type { Fit } from './storageSummary'

type Term = Fit['terms'][number]
export type Refinement = {
  kind: 'hc3' | 'score' | 'balanced'
  alternative: Term | null
  controls: string[]
  adjusted: Term | null
  shape: {
    quartiles: number[]
    lower: Term
    upper: Term
    difference: Term
  } | null
  skipped: 'binary' | 'support' | 'unstable' | null
}

const labels = {
  hc3: 'HC3 interval',
  score: 'Score sandwich interval',
  balanced: 'Equal participant weight',
}
const fmt = (x: number) => String(+x.toPrecision(5))
const ci = (t: Term) => fmt(t.value) + ' (95% CI ' + fmt(t.low) + ' to ' + fmt(t.high) + ')'

export function refinementTerms(r: Refinement) {
  return [
    ...(r.alternative ? [{ ...r.alternative, label: labels[r.kind] }] : []),
    ...(r.adjusted ? [{ ...r.adjusted, label: 'Quadratic adjustments' }] : []),
    ...(r.shape ? [r.shape.lower, r.shape.upper] : []),
  ]
}

// Compare directions and interval support separately. A sensitivity scenario supplies
// only a point estimate and can never establish support for a direction.
export function robustness(fit: Fit) {
  const d = fit.investigation
  const r = d?.refinement
  if (!d || !r) return
  const main = fit.terms[0]
  const diag = d.diagnostics
  const ratio = diag?.family === 'cox' || diag?.family === 'logistic'
  const ref = ratio ? 1 : 0
  const side = (n: number) => Math.sign(n - ref)
  const supported = (t: Term) => (t.low > ref ? 1 : t.high < ref ? -1 : 0)
  const direction = supported(main)
  const shape = r.shape
  const warnings: string[] = []
  const checks = refinementTerms(r)
  const challenge = challengeSection(fit, ref)
  if (challenge && d.challenge) {
    checks.push(...challengeTerms(d.challenge))
    if (d.challenge.estimates.some((t) => !t.term))
      warnings.push('Limited support or instability prevented a complete comparison.')
  }
  const omitted = d.omitted.map((t) => ({ ...t, label: 'Omit ' + t.label }))
  if (d.comparison?.before && d.comparison.after)
    checks.push(
      { ...d.comparison.before, label: 'Previous on shared rows' },
      { ...d.comparison.after, label: 'Revised on shared rows' },
    )
  if (d.interaction)
    checks.push(
      ...[d.interaction.first, d.interaction.second].map((t) => ({
        ...t,
        label: 'Group ' + t.label,
      })),
    )
  if (d.sites) {
    d.sites.rows.forEach(({ local, omitted }, i) => {
      if (typeof local !== 'string') checks.push({ ...local, label: 'Site ' + (i + 1) })
      if (typeof omitted !== 'string') checks.push({ ...omitted, label: 'Omit Site ' + (i + 1) })
    })
    if (d.sites.rows.some((r) => typeof r.local === 'string' || typeof r.omitted === 'string'))
      warnings.push(
        'Some sites could not be assessed individually or by omission. Review site coverage.',
      )
    if (d.sites.heterogeneity && d.sites.heterogeneity.p < 0.05)
      warnings.push(
        'Site estimates vary beyond what the common-effect test would typically predict.',
      )
  }
  for (const t of d.individual ?? []) {
    if (t) checks.push({ ...t, label: 'Add only ' + t.label })
    else warnings.push('An individual adjustment model could not be estimated.')
  }
  checks.push(...omitted)
  if (d.comparison) checks.push({ ...d.comparison.estimate, label: 'Previous model' })
  if (d.available > fit.used && side(d.pair.value) * side(d.common.value) < 0)
    warnings.push(
      'The crude estimate reverses direction when restricting to complete records. Investigate why observations are missing.',
    )
  if (side(main.value) * side(d.common.value) < 0)
    warnings.push(
      'Adjustment reverses the crude direction on the same records. Check covariate timing and possible confounding.',
    )
  const opposite = checks.filter((t) => side(t.value) * side(main.value) < 0)
  const uncertain = checks.filter((t) => !supported(t))
  const list = (terms: Term[]) => terms.map((t) => t.label).join(', ')
  const reversed = d.scenarios.filter(
    (s) => s.slope !== null && side(s.slope) * side(main.value) < 0,
  )
  if (shape && supported(shape.difference))
    warnings.push(
      'The quadratic fit suggests the association changes across the exposure range. Review the two estimates before relying on one constant effect.',
    )
  if (diag?.family === 'cox' && (diag.ph === null || diag.ph < 0.05))
    warnings.push(
      diag.ph === null
        ? 'Proportional hazards could not be checked for the exposure.'
        : 'A time trend calls a constant hazard ratio into question. Review time-specific effects.',
    )
  if (diag?.family === 'repeated' && diag.participants < 30)
    warnings.push(
      'Few participants contribute independent information. Clustered intervals may be unreliable.',
    )
  if (
    (diag?.family === 'cox' || diag?.family === 'logistic') &&
    Math.min(diag.events, diag.family === 'logistic' ? fit.used - diag.events : Infinity) <
      10 * (fit.terms.length + Math.max(r.controls.length, shape || d.interaction ? 1 : 0))
  )
    warnings.push('Sparse outcomes relative to the largest model make its estimates uncertain.')
  if (d.interaction && supported(d.interaction.difference))
    warnings.push(
      'The interaction suggests subgroup differences. Check the group estimates separately.',
    )
  if (opposite.length)
    warnings.push('Point estimates reverse direction under these checks · ' + list(opposite) + '.')
  if (direction && uncertain.length)
    warnings.push(
      'These 95% intervals include ' + (ratio ? 'one' : 'zero') + ' · ' + list(uncertain) + '.',
    )
  if (direction && d.scenarios.some((s) => s.slope === ref))
    warnings.push(
      'A sensitivity estimate reaches the null. Review the missing data and influence checks.',
    )
  if (reversed.length)
    warnings.push(
      'Direction reverses in the ' +
        [
          ...new Set(reversed.map((s) => (s.kind === 'influence' ? 'influence' : 'missing-data'))),
        ].join(' and ') +
        ' sensitivity checks.',
    )
  if (
    d.scenarios.some((s) => s.slope === null) ||
    !r.alternative ||
    (r.controls.length && !r.adjusted) ||
    (r.skipped && r.skipped !== 'binary') ||
    d.withheld ||
    (d.comparison && !d.comparison.before)
  )
    warnings.push('Some checks could not be estimated. Their absence leaves uncertainty.')
  const consistency =
    side(main.value) * side(d.common.value) >= 0 &&
    side(main.value) * side(d.pair.value) >= 0 &&
    direction &&
    !opposite.length &&
    !reversed.length &&
    checks.every((t) => side(t.value) === direction) &&
    d.scenarios.every((s) => s.slope !== null && side(s.slope) === direction)
      ? ' The available alternative fits and sensitivity estimates agree on direction.'
      : ''
  const scope = !direction
    ? 'The primary interval includes ' +
      (ratio ? 'one' : 'zero') +
      '. The direction remains unresolved even if an alternative looks more conclusive.'
    : warnings.length
      ? 'The primary interval lies ' +
        (direction > 0 ? 'above ' : 'below ') +
        ref +
        '.' +
        consistency +
        ' Interpret this result cautiously.'
      : 'The primary and tested alternative exposure intervals all lie ' +
        (direction > 0 ? 'above ' : 'below ') +
        ref +
        '. Sensitivity estimates agree on direction. This does not establish the size of the effect.'
  const conclusion = {
    title: 'How robust is the finding?',
    lines: [
      main.label +
        ' · ' +
        (diag?.family === 'cox'
          ? 'hazard ratio'
          : diag?.family === 'logistic'
            ? 'odds ratio'
            : 'coefficient') +
        ' ' +
        ci(main) +
        '. ' +
        scope,
      ...(challenge ? [challenge.verdict] : []),
      ...warnings,
    ],
  }
  const lines = [
    'All alternatives below retain the same ' +
      fit.used +
      ' complete rows and the original exposure. The requested model remains primary.',
    (r.kind === 'balanced'
      ? 'Giving each participant equal total weight checks whether frequent visits dominate the estimate. Each visit receives the inverse of its participant’s complete visit count.'
      : r.kind === 'hc3'
        ? 'HC3 allows unequal error variance and accounts for leverage. It changes the uncertainty calculation only.'
        : 'The sandwich interval uses individual score contributions. It changes the uncertainty calculation only and still assumes independent records.') +
      ' ' +
      labels[r.kind] +
      ' · ' +
      (r.alternative ? ci(r.alternative) : 'unavailable') +
      '.',
  ]
  if (r.controls.length)
    lines.push(
      'Adding squared terms together for ' +
        r.controls.join(', ') +
        ' checks the linear adjustment assumption. Exposure estimate · ' +
        (r.adjusted ? ci(r.adjusted) : 'unavailable because the expanded fit was unstable') +
        '.',
    )
  if (shape) {
    const [a, b, c] = shape.quartiles.map(fmt)
    lines.push(
      'A separate quadratic model checks the shape of the association with ' +
        main.label +
        '. ' +
        (ratio
          ? 'Each ratio summarizes the average change per unit on the log scale, converted back to a ratio.'
          : 'Each slope is the fitted change per unit across that range.'),
      a +
        ' to ' +
        b +
        ' · ' +
        ci(shape.lower) +
        '. ' +
        b +
        ' to ' +
        c +
        ' · ' +
        ci(shape.upper) +
        '.',
      (ratio ? 'Upper divided by lower ratio' : 'Upper minus lower slope') +
        ' · ' +
        ci(shape.difference) +
        '. ' +
        (supported(shape.difference)
          ? 'The interval excludes ' + ref + '. Check for curvature.'
          : 'The interval includes ' + ref + '. A linear relationship remains possible.'),
    )
  } else
    lines.push(
      r.skipped === 'binary'
        ? 'A two-level exposure has no intermediate values for a curvature check.'
        : r.skipped === 'support'
          ? 'There is too little exposure variation on both sides of the median to check curvature.'
          : 'The quadratic exposure model was unstable.',
    )
  lines.push(
    'These exploratory checks cannot establish causation, rule out unmeasured bias or demonstrate performance on new data. No correction for multiple comparisons was applied.',
  )
  return {
    conclusion,
    challenge,
    details: { title: 'Alternative model checks', lines },
  }
}

export type Challenge = {
  kind: 'participants' | 'periods' | 'bend'
  pivot?: number | null
  events?: number[] | null
  field?: string | null
  changing?: number | null
  estimates: { label: string; rows: number; term: Term | null }[]
}

export function challengeTerms(check?: Challenge | null) {
  return check?.estimates.flatMap((e) => (e.term ? [e.term] : [])) ?? []
}

function challengeSection(fit: Fit, ref: number) {
  const check = fit.investigation?.challenge
  if (!check) return
  if (!check.estimates.length)
    return {
      title: 'Competing explanations',
      verdict: 'No eligible continuous adjustment field was available for a flexible refit.',
      lines: [
        'A flexible adjustment needs at least one numeric adjustment field with five distinct values. The primary exposure estimate and interval passed the numerical check.',
      ],
    }
  const [a, b] = check.estimates
  const primary = fit.terms[0]
  const side = (t: Term) => Math.sign(t.value - ref)
  const uncertain = (t: Term) => t.low <= ref && ref <= t.high
  const terms = challengeTerms(check)
  const reversed = terms.some((t) => side(t) * side(primary) < 0)
  const split = a.term && b?.term && side(a.term) * side(b.term) < 0
  const lines: string[] = []
  let verdict: string
  if (check.kind === 'periods') {
    lines.push(
      'Could a single hazard ratio hide changes over time? The baseline Cox model was refit through the median observed event time (' +
        fmt(check.pivot!) +
        ') with administrative censoring. The later fit includes only people still observed and event-free after that point. Events at the split count as early.',
      check.events![0] +
        ' early and ' +
        check.events![1] +
        ' later events. The risk set changes over time. Separate intervals cannot test a difference between periods.',
    )
    verdict = split
      ? 'Early and later hazard ratios point in opposite directions. Avoid assuming one direction throughout follow-up.'
      : reversed
        ? 'A period-specific hazard ratio changes direction relative to the overall fit.'
        : !a.term || !b.term
          ? 'The data could not support both periods. A constant hazard ratio remains unverified.'
          : 'The period checks found no reversal. Proportional hazards still require assessment.'
  } else if (check.kind === 'participants') {
    lines.push(
      'Could differences between people explain the marginal association? ' +
        check.changing +
        ' participants varied in ' +
        primary.label +
        '. The within-person fit removes participant means and excludes single visits. It uses participant-clustered intervals. The between-person fit regresses participant averages with one row per person. Each fit omits invariant predictors.',
      'The two estimates answer different questions. Neither resolves time-varying confounding or informative dropout.',
    )
    verdict = !a.term
      ? 'Within-person change remains unresolved. Avoid interpreting the marginal association as change within a person.'
      : split
        ? 'Within-person and between-person estimates point in opposite directions. Report them separately.'
        : side(a.term) * side(primary) < 0
          ? 'The within-person direction reverses the marginal estimate. The overall association can obscure individual change.'
          : !b.term
            ? 'The within-person estimate is available. Between-person differences could not be assessed.'
            : 'The within-person and between-person checks found no opposing directions.'
  } else {
    lines.push(
      'Could the shape of the adjustment for ' +
        check.field +
        ' explain the association? Among eligible numeric covariates, omitting this one changed the exposure coefficient most on the fitted scale. The new fit allows its slope to change at the median (' +
        fmt(check.pivot!) +
        ') while retaining all adjustments and complete records.',
      'The covariate was chosen using these data. Its influence does not establish confounding.',
    )
    verdict = !a.term
      ? 'The flexible adjustment was unstable or lacked coverage. The original adjustment remains provisional.'
      : reversed
        ? 'Allowing a bend in ' +
          check.field +
          ' reverses the estimated direction. The conclusion depends on the adjustment model.'
        : 'Allowing a bend in ' + check.field + ' did not reverse the estimated direction.'
    if (a.term)
      verdict +=
        ' The estimated ' +
        (ref ? 'odds ratio' : 'slope') +
        ' was ' +
        fmt(primary.value) +
        ' in the primary model and ' +
        fmt(a.term.value) +
        ' with flexible adjustment.'
  }
  if (terms.some(uncertain)) verdict += ' At least one alternative interval includes ' + ref + '.'
  if (uncertain(primary)) verdict += ' The primary direction remains uncertain.'
  if (terms.length < check.estimates.length && !verdict.includes('unresolved'))
    verdict += ' Some checks were unavailable.'
  for (const item of check.estimates)
    lines.push(
      item.label +
        ' (n = ' +
        item.rows +
        ') · ' +
        (item.term ? ci(item.term) : 'unavailable due to limited support or an unstable fit') +
        '.',
    )
  lines.push(
    'Separate numerical checks reproduced the primary and available follow-up exposure estimates and intervals on the same data. These exploratory comparisons require independent replication.',
  )
  return {
    title: 'Competing explanations',
    verdict,
    lines: [verdict, ...lines],
  }
}
