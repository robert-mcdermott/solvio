import { linearModel } from './linearModel.ts'
import { regressionInput, type RegressionPlan } from './regressionPlan.ts'
import { isSample, snapshot } from './resultSummary.ts'
import type { Dataset } from './dataset.ts'

type Interval = { label: string; estimate: number; lower: number; upper: number }
export type RegressionFigure = {
  kind: 'regression'
  exposure: string
  outcome: string
  n: number
  intervals: Interval[]
}
export const numberText = (v: number) => String(+v.toPrecision(5))
export const intervalText = (i: Interval) =>
  numberText(i.estimate) + ' (95% CI ' + numberText(i.lower) + ' to ' + numberText(i.upper) + ')'

export function runRegression(table: Dataset, plan: RegressionPlan) {
  const { values, selected, n } = regressionInput(table, plan)
  const [y, ...x] = values
  const [outcome, exposure, ...covariates] = selected
  const full = linearModel(y, x)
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
    c.levels ? [c.name + ' coded 1 for “' + c.levels[1] + '” and 0 for “' + c.levels[0] + '”.'] : [],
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
    maxVif > 5 ? 'Elevated variance inflation. Check correlated predictors and estimate stability.' : '',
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
