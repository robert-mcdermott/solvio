import { pooledRegression, type Pool } from './pooledRegression.ts'
import { selectionText, strategyNotes, predictionNotes } from './generalization.ts'
import { checkTestSites, correctionNotes } from './siteCorrection.ts'
import { investigateSites, siteNotes, type SiteComparison } from './siteValidation.ts'
import { investigateTransport, transportNotes, type Transport } from './transport.ts'
import { scoreCohort, validationNotes, type ExternalValidation } from './externalValidation.ts'
import { modelInvestigation, type ModelComparison } from './modelInvestigation.ts'
import { logisticModel } from './logisticModel.ts'
import { linearModel } from './linearModel.ts'
import { checkFit } from './checkFit.ts'
import { regressionInput, type RegressionPlan } from './regressionPlan.ts'
import { isSample, snapshot } from './resultSummary.ts'
import type { Dataset } from './dataset.ts'

type Interval = { label: string; estimate: number; lower: number; upper: number }
export type RegressionFigure = {
  kind: 'regression'
  pool?: Pool
  transport?: Transport
  external?: ExternalValidation
  sites?: SiteComparison
  comparison?: ModelComparison
  pythonJob?: string
  exposure: string
  outcome: string
  n: number
  odds?: { events: number; eventIndex: 0 | 1 }
  intervals: Interval[]
}
export const numberText = (v: number) => String(+v.toPrecision(5))
export function fitSize(f: RegressionFigure, label: string) {
  if (f.pool) return f.n
  if (f.comparison && label.startsWith('All pairs ·')) return f.comparison.available
  return label === 'Omit highest Cook’s D' && (!f.odds || f.comparison) ? f.n - 1 : f.n
}
export const intervalText = (i: Omit<Interval, 'label'>) =>
  numberText(i.estimate) + ' (95% CI ' + numberText(i.lower) + ' to ' + numberText(i.upper) + ')'

export function runRegression(
  table: Dataset,
  plan: RegressionPlan,
  validation?: Dataset,
  test?: Dataset,
) {
  if (
    (plan.transport || test) &&
    (!plan.transport || !plan.external || !test || test.sha256 !== plan.transport)
  )
    throw Error('Choose the unchanged third cohort. Its fingerprint must match the saved run.')
  if (plan.selectFill && !plan.predictive)
    throw Error('Select missing-data strategies on independent calibration data.')
  if (plan.pool) {
    if (
      plan.external ||
      plan.investigation ||
      validation ||
      test ||
      plan.site ||
      plan.transport ||
      plan.strategies ||
      plan.predictive
    )
      throw Error('Use a separate one-table additive analysis for pooled inference.')
    return pooledRegression(table, regressionInput(table, plan), plan.event)
  }
  if (plan.predictive && !plan.strategies)
    throw Error('Prediction checks need a three-cohort comparison.')
  if (plan.strategies && !plan.transport) throw Error('An independent test cohort is required.')
  if (plan.site && !plan.external)
    throw Error('Site comparisons require a separate validation table and a frozen model.')
  if (!plan.external && !validation) return fitTraining(table, plan)
  if (!validation || !plan.external || validation.sha256 !== plan.external)
    throw Error('Choose the unchanged validation table. Its fingerprint must match the saved run.')
  const training = fitTraining(table, plan)
  const input = regressionInput(table, plan)
  const refinement = training.figure.comparison?.refinement
  const second = scoreCohort(
    table,
    validation,
    input,
    refinement,
    test ? 'Calibration' : 'Validation',
  )
  const external = second.summary
  if (test && plan.site) checkTestSites(table, validation, test, plan.site)
  const trial = test
    ? investigateTransport(
        table,
        validation,
        test,
        input,
        second,
        refinement,
        plan.strategies,
        plan.predictive,
        plan.selectFill,
      )
    : undefined
  const transport = trial?.summary
  const sites = plan.site
    ? investigateSites(
        test ?? validation,
        plan.site,
        input,
        trial?.third ?? second,
        trial?.adjusted,
        trial?.alternativeLoss,
      )
    : undefined
  const figure = {
    ...training.figure,
    external,
    ...(sites ? { sites } : {}),
    ...(transport ? { transport } : {}),
  }
  const chart = training.snapshot.chart
  const notes = sites
    ? transport
      ? correctionNotes(sites, transport, external, input)
      : siteNotes(sites, external, input)
    : transport
      ? transportNotes(transport, second, input)
      : validationNotes(external, input, refinement)
  if (transport?.strategies) {
    const additions = strategyNotes(transport.strategies, transport.test, !!figure.odds)
    if (sites && transport.strategies.alternative) {
      const gains = sites.groups.flatMap(({ stats }, i) => {
        if (!stats?.alternative) return []
        const loss = (v: number) => (figure.odds ? v : v * v)
        const gain = loss(stats.score) - loss(stats.alternative.score)
        return [
          'Site ' +
            (i + 1) +
            ' · ' +
            numberText(gain) +
            ' ± ' +
            numberText(3 * stats.alternative.se),
        ]
      })
      const line =
        'Alternative vs original · site MSE reductions ± 3 SE · ' + gains.join(', ') + '.'
      if (notes.join('').length + additions.join('').length + line.length < 3250)
        additions[0] += ' ' + line
    }
    const split = notes.indexOf('Competing explanations')
    notes.splice(split, 0, additions[0], additions[1])
    notes.splice(split + 3, 0, additions[2])
    notes.splice(
      split + 2,
      0,
      ...predictionNotes(transport.strategies, transport.test.score, !!figure.odds),
      ...(transport.strategies.selection
        ? [selectionText(transport.strategies, !!figure.odds)]
        : []),
    )
    notes.push(
      'Training coefficients below describe the original fit only. Test comparisons use separate observations.',
    )
    // Keep the full per-site table in the figure even when the chat text is bounded.
    const reserved =
      chart.axis.length + chart.rows.reduce((n, r) => n + r.label.length + 32, 0) + 100
    if (sites && notes.join('\n').length + reserved > 4000) {
      const start = notes.indexOf('Diagnostics')
      notes.splice(
        start,
        notes.indexOf('Methods') - start,
        'See the saved table for individual site comparisons.',
      )
    }
  }
  return {
    ...training,
    figure,
    report: { ...training.report, figure },
    snapshot: snapshot(
      transport?.strategies
        ? sites
          ? 'Model comparison across independent sites'
          : 'Model comparison on an independent cohort'
        : sites
          ? transport
            ? 'Recalibration across independent sites'
            : 'Site validation and training estimates'
          : transport
            ? 'Recalibration tested on a third cohort'
            : 'External validation',
      'Training · ' + chart.axis,
      chart.rows,
      notes,
      chart.synthetic || isSample(validation) || (!!test && isSample(test)),
    ),
  }
}

function fitTraining(table: Dataset, plan: RegressionPlan) {
  const { values, selected, n } = regressionInput(table, plan)
  if (plan.investigation) return modelInvestigation(table, plan, { values, selected, n })
  const [y, ...x] = values
  const [outcome, exposure, ...covariates] = selected
  if (plan.event !== undefined) return runLogistic(table, { selected, values, n }, plan.event)
  const full = linearModel(y, x)
  checkFit(y, x, full.terms, full)
  const adjusted = full.terms[0]
  const intervals: Interval[] = []
  function add(label: string, { estimate, lower, upper }: Omit<Interval, 'label'>) {
    intervals.push({ label, estimate, lower, upper })
  }
  add('Adjusted', adjusted)
  const crude = linearModel(y, [x[0]]).terms[0]
  add('Unadjusted', crude)
  add('Adjusted · HC3', adjusted.hc3)
  for (const [i, c] of covariates.entries()) {
    const reduced =
      covariates.length === 1
        ? crude
        : linearModel(
            y,
            x.filter((_, j) => j !== i + 1),
          ).terms[0]
    add('Omit ' + c.name, reduced)
  }
  const maxCook = Math.max(...full.cooks)
  const influential = full.cooks.indexOf(maxCook)
  const omit = (col: number[]) => col.filter((_, i) => i !== influential)
  let deletion = ''
  try {
    add('Omit highest Cook’s D', linearModel(omit(y), x.map(omit)).terms[0])
  } catch {
    deletion = 'The highest-influence deletion fit was unstable and is omitted.'
  }
  const contrast = exposure.levels
    ? exposure.name + ' (' + exposure.levels[1] + ' vs ' + exposure.levels[0] + ')'
    : exposure.name
  const figure: RegressionFigure = {
    kind: 'regression',
    exposure: contrast,
    outcome: outcome.name,
    n,
    intervals,
  }
  const fmt = numberText
  const counts = selected.map((c) => c.name + ' ' + c.missing).join(', ')
  const binary = selected.flatMap((c) =>
    c.levels
      ? [c.name + ' coded 1 for “' + c.levels[1] + '” and 0 for “' + c.levels[0] + '”.']
      : [],
  )
  const adjustment = covariates.map((c) => c.name).join(', ')
  const maxLeverage = Math.max(...full.leverage)
  const flagged = full.cooks.filter((v) => v > 4 / n).length
  const maxVif = Math.max(...full.terms.map((t) => t.vif))
  const sensitivity = intervals.slice(3)
  const changed = sensitivity.some((i) => i.estimate * adjusted.estimate < 0)
  const shift = adjusted.estimate - crude.estimate
  const omitted = sensitivity.slice(0, covariates.length)
  const mostChanged = omitted.reduce((a, b) =>
    Math.abs(a.estimate - adjusted.estimate) >= Math.abs(b.estimate - adjusted.estimate) ? a : b,
  )
  const excluded = table.rows.length - n
  const notes = [
    'Results',
    'Among ' +
      n +
      ' of ' +
      table.rows.length +
      ' rows, the adjusted difference in ' +
      outcome.name +
      (exposure.levels ? ' for ' + contrast : ' per one-unit increase in ' + exposure.name) +
      ' was ' +
      intervalText(intervals[0]) +
      ' (two-sided p ' +
      (adjusted.p < 1e-15 ? '< 1e-15' : '= ' + fmt(adjusted.p)) +
      ').',
    'On the same rows the unadjusted estimate was ' +
      intervalText(intervals[1]) +
      '. Adjustment changed the estimate by ' +
      fmt(shift) +
      '. This change alone cannot identify confounding or establish causation.',
    'Sensitivity',
    intervals
      .slice(2)
      .map((i) => i.label + ' · ' + intervalText(i))
      .join('. ') + '.',
    covariates.length > 1
      ? 'Omitting ' +
        mostChanged.label.slice(5) +
        ' changed the adjusted estimate the most (' +
        fmt(mostChanged.estimate - adjusted.estimate) +
        ' units).'
      : '',
    changed
      ? 'At least one deletion reversed the direction of the primary estimate. Review model dependence.'
      : '',
    deletion,
    'Diagnostics',
    'R² ' +
      fmt(full.r2) +
      ' · adjusted R² ' +
      fmt(full.adjustedR2) +
      ' · residual SD ' +
      fmt(full.residualSD) +
      ' · ' +
      full.df +
      ' residual degrees of freedom.',
    'Maximum leverage ' +
      fmt(maxLeverage) +
      ' · maximum Cook’s D ' +
      fmt(maxCook) +
      ' · ' +
      flagged +
      ' above 4/n (screening heuristic). No rows were removed from the primary fit.',
    ...full.terms.map(
      (t, i) =>
        selected[i + 1].name +
        ' · slope ' +
        fmt(t.estimate) +
        ' · SE ' +
        fmt(t.se) +
        ' · VIF ' +
        fmt(t.vif),
    ),
    maxVif > 5
      ? 'Elevated variance inflation. Check correlated predictors and estimate stability.'
      : '',
    'Methods',
    'An additive ordinary least squares model with an intercept related ' +
      outcome.name +
      ' to ' +
      exposure.name +
      ', adjusting for ' +
      adjustment +
      '.',
    ...binary,
    'Complete-case analysis excluded ' +
      excluded +
      (excluded === 1 ? ' row' : ' rows') +
      '. Missing per column (overlap possible) · ' +
      counts +
      '. Blanks, NA, N/A and NULL were treated as missing. No imputation.',
    'We used two-sided t intervals with residual degrees of freedom and conventional standard errors. We checked sensitivity with HC3 robust standard errors (approximate t interval), then omitted each adjustment variable in turn on the same rows. A separate check omitted the row with the largest Cook’s distance.',
    'Interpretation assumes independent observations and an appropriate linear mean model. Check residual patterns, unequal variance and small samples. Missingness, omitted variables and adjustment for mediators or colliders can bias estimates.',
  ].filter(Boolean)
  const summary = snapshot(
    'Adjusted linear regression',
    'Coefficient of ' + exposure.name + ' for ' + outcome.name,
    intervals.map((i) => ({ label: i.label, value: i.estimate })),
    notes,
    isSample(table),
  )
  // The fitted values and residuals stay in the local view, including on replay.
  const pairs: [number, number][] = full.residuals.map((e, i) => [y[i] - e, e])
  const report = {
    selected,
    figure,
    terms: full.terms,
    df: full.df,
    r2: full.r2,
    adjustedR2: full.adjustedR2,
    residualSD: full.residualSD,
    maxLeverage,
    maxCook,
    flagged,
  }
  return { report, figure, snapshot: summary, pairs }
}

function runLogistic(
  table: Dataset,
  { selected, values, n }: ReturnType<typeof regressionInput>,
  eventIndex: 0 | 1,
) {
  const [y, ...x] = values
  const [outcome, ...predictors] = selected
  const label = (c: typeof outcome) =>
    c.levels ? c.name + ' (' + c.levels[1] + ' vs ' + c.levels[0] + ')' : c.name
  if (predictors.some((c) => label(c).length > 140))
    throw Error('Shorten the variable and category labels to fit the odds ratio chart.')
  const { terms, events, prob, leverage, cooks, deviance, brier } = logisticModel(y, x)
  checkFit(y, x, terms, { prob })
  const intervals = terms.map(({ estimate, lower, upper }, i) => ({
    estimate,
    lower,
    upper,
    label: label(predictors[i]),
  }))
  const primary = intervals[0]
  const figure: RegressionFigure = {
    kind: 'regression',
    n,
    exposure: primary.label,
    outcome: label(outcome),
    odds: { events, eventIndex },
    intervals,
  }
  const crude = x.length > 1 ? logisticModel(y, [x[0]]).terms[0] : undefined
  const maxCook = Math.max(...cooks),
    maxLeverage = Math.max(...leverage),
    maxVif = Math.max(...terms.map((t) => t.vif))
  const flagged = cooks.filter((d) => d > 4 / n).length
  const drop = cooks.indexOf(maxCook)
  const omit = (col: number[]) => col.filter((_, i) => i !== drop)
  let deletion
  try {
    deletion = logisticModel(omit(y), x.map(omit)).terms[0]
  } catch {
    // Keep the complete fit, but make a failed sensitivity check visible.
  }
  const baseline = (events / n) * (1 - events / n)
  const small = Math.min(events, n - events) < 10 * x.length
  const adjusted = x.length > 1
  const notes = [
    'Results',
    figure.outcome +
      ' · ' +
      events +
      ' events in ' +
      n +
      ' complete observations. ' +
      primary.label +
      (predictors[0].levels ? '' : ' per unit increase') +
      ' had ' +
      (adjusted ? 'an adjusted' : 'an unadjusted') +
      ' odds ratio of ' +
      intervalText(primary) +
      '.',
    primary.lower <= 1 && primary.upper >= 1
      ? 'The interval includes equal odds. The direction remains uncertain.'
      : 'The interval lies entirely ' +
        (primary.lower > 1 ? 'above' : 'below') +
        ' one, consistent with ' +
        (primary.lower > 1 ? 'higher' : 'lower') +
        ' event odds under this model.',
    'These are associations on the odds scale. They do not establish causality or absolute risk.',
    'Sensitivity',
    crude
      ? 'Without adjustment on the same rows, the primary odds ratio was ' +
        intervalText({ ...primary, ...crude }) +
        '. A change after adjustment can also reflect non-collapsibility of odds ratios.'
      : '',
    deletion
      ? 'Omitting the observation with the largest Cook’s distance gave ' +
        intervalText({ ...primary, ...deletion }) +
        '. ' +
        ((primary.estimate - 1) * (deletion.estimate - 1) < 0
          ? 'The estimate crossed one. Its direction is sensitive to this observation.'
          : 'Review influential observations before drawing conclusions.')
      : 'The deletion refit was unstable. Check sparse categories and dependence on individual observations.',
    'Diagnostics',
    small
      ? 'Fewer than ten observations in the smaller outcome class per slope. This screening rule flags possible sparse-data bias and unreliable Wald intervals.'
      : '',
    'Maximum predictor VIF ' +
      numberText(maxVif) +
      '. ' +
      (maxVif > 5
        ? 'Correlated predictors may inflate uncertainty. Review redundant terms.'
        : 'No VIF exceeded five.'),
    'Maximum leverage ' +
      numberText(maxLeverage) +
      (maxLeverage > (2 * (x.length + 1)) / n
        ? ' exceeds twice the average. Check unusual predictor combinations.'
        : '. ') +
      ' Maximum Cook’s distance ' +
      numberText(maxCook) +
      '. ' +
      flagged +
      ' above 4/n. These flags do not justify automatic removal.',
    'Residual deviance ' +
      numberText(deviance) +
      '. In-sample Brier score ' +
      numberText(brier) +
      ' versus ' +
      numberText(baseline) +
      ' for constant prevalence. ' +
      (brier < baseline
        ? 'Fitted probabilities had lower mean squared error on these rows.'
        : 'No improvement in mean squared error over constant prevalence.') +
      ' External performance is unknown.',
    'Methods',
    'We fit an additive binary logistic regression by maximum likelihood with an intercept' +
      (adjusted ? ', adjusting for ' + predictors.slice(1).map(label).join(', ') : '') +
      '. Two-sided 95% Wald intervals were exponentiated. Binary contrasts list the reference second. Numeric effects assume a linear change in log odds per unit and observations must be independent.',
    'We excluded ' +
      (table.rows.length - n) +
      ' incomplete rows without imputation. Missing per field (counts can overlap) · ' +
      selected.map((c) => c.name + ' ' + c.missing).join(', ') +
      '. Missingness can bias the estimates.',
  ].filter(Boolean)
  const summary = snapshot(
    'Binary logistic regression',
    (adjusted ? 'Adjusted odds ratios' : 'Odds ratio') + ' for ' + figure.outcome,
    intervals.map((i) => ({ label: i.label, value: i.estimate })),
    notes,
    isSample(table),
  )
  const pairs: [number, number][] = prob.map((p, i) => [p, (y[i] - p) / Math.sqrt(p * (1 - p))])
  return {
    figure,
    snapshot: summary,
    pairs,
    report: {
      figure,
      selected,
      terms,
      deviance,
      brier,
      maxCook,
      maxLeverage,
      maxVif,
      flagged,
      crude,
      deletion,
    },
  }
}
