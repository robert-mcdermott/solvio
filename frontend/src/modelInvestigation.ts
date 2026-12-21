import { refineModel, refinementReading, type Refinement } from './modelRefinement.ts'
import { patternChecks, patternSummary, type PatternCheck } from './patternChecks.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, sum } from './descriptive.ts'
import { checkFit } from './checkFit.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import type { regressionInput, RegressionPlan } from './regressionPlan.ts'
import type { RegressionFigure } from './regression.ts'
import { isSample, snapshot } from './resultSummary.ts'

type Input = ReturnType<typeof regressionInput>
type Estimate = { estimate: number; lower: number; upper: number }
export type ModelComparison = {
  checks?: PatternCheck[]
  refinement?: Refinement
  available: number
  deltaAic: number[]
  candidates: { name: string; exposureR: number; outcomeR: number; omitted: Estimate }[]
}
const fmt = (v: number) => String(+v.toPrecision(5))
const bounds = ({ estimate, lower, upper }: Estimate) => ({ estimate, lower, upper })
const ci = (e: Estimate) =>
  fmt(e.estimate) + ' (95% CI ' + fmt(e.lower) + ' to ' + fmt(e.upper) + ')'

function association(a: number[], b: number[]) {
  function unit(v: number[]) {
    const diffs = v.map((x) => x - v[0])
    const mean = sum(diffs) / v.length
    const centered = diffs.map((x) => x - mean)
    const norm = Math.sqrt(sum(centered.map((x) => x * x)))
    if (!Number.isFinite(norm) || !norm)
      throw Error('Check measurement scales and variation on the common rows.')
    return centered.map((x) => x / norm)
  }
  const u = unit(a),
    v = unit(b)
  return Math.max(-1, Math.min(1, sum(u.map((x, i) => x * v[i]))))
}

// AIC differences cancel the common intercept, variance parameter and constants.
// Never compare AIC on different samples or select the adjustment set by fit.
function fit(y: number[], x: number[][], binary: boolean) {
  const model = binary ? logisticModel(y, x) : linearModel(y, x)
  checkFit(y, x, model.terms, model)
  const score =
    'deviance' in model
      ? model.deviance
      : y.length * Math.log(sum(model.residuals.map((e) => e * e)) / y.length)
  const aic = score + 2 * x.length
  const effect = bounds(model.terms[0])
  if (
    ![...Object.values(effect), aic, ...model.cooks].every(
      (v) => Number.isFinite(v) && Math.abs(v) <= 1e100,
    )
  )
    throw Error('The comparison is numerically unstable. Check measurement scales and coding.')
  return { model, aic, effect }
}

// Preserve coding from the original table even if complete cases lose the first level.
function availablePairs(table: Dataset, selected: Input['selected']) {
  const pair = selected.slice(0, 2)
  const values: number[][] = [[], []]
  for (const row of table.rows) {
    if (pair.some((c) => isMissing(row[c.index], 'common'))) continue
    pair.forEach((c, i) =>
      values[i].push(c.levels ? c.levels.indexOf(row[c.index]) : Number(row[c.index])),
    )
  }
  return values
}

export function modelInvestigation(table: Dataset, plan: RegressionPlan, input: Input) {
  const { values, n, selected } = input
  const [y, x, ...z] = values
  const [outcome, exposure, ...adjust] = selected
  const binary = plan.event !== undefined
  const scale = binary ? Math.log : (x: number) => x
  const label = (c: typeof outcome) =>
    c.name + (c.levels ? ' (' + c.levels[1] + ' vs ' + c.levels[0] + ')' : '')
  const full = fit(y, [x, ...z], binary)
  const base = fit(y, [x], binary)
  const intervals: RegressionFigure['intervals'] = []
  const deltaAic: number[] = []
  function add(label: string, m: typeof full, common = true) {
    intervals.push({ label, ...m.effect })
    if (common) deltaAic.push(m.aic - full.aic)
  }
  add('Adjusted', full)
  add('Unadjusted', base)
  const single = z.length > 1 ? z.map((c) => fit(y, [x, c], binary)) : [full]
  if (z.length > 1) single.forEach((m, i) => add('Add ' + adjust[i].name, m))
  const candidates = adjust.map((c, i) => {
    const without =
      z.length === 1
        ? base
        : z.length === 2
          ? single[1 - i]
          : fit(y, [x, ...z.filter((_, j) => j !== i)], binary)
    return {
      name: c.name,
      exposureR: association(x, z[i]),
      outcomeR: association(y, z[i]),
      omitted: without.effect,
    }
  })
  const shift = (a: Estimate, b: Estimate) => scale(a.estimate) - scale(b.estimate)
  const largest = candidates.reduce((a, b) =>
    Math.abs(shift(a.omitted, full.effect)) >= Math.abs(shift(b.omitted, full.effect)) ? a : b,
  )
  const logScale = binary ? 'log odds ratio' : 'coefficient'
  const size = Math.abs(shift(largest.omitted, full.effect))
  const explanation =
    (size < 1e-10
      ? 'No single omission appreciably changed the point estimate.'
      : 'Omitting ' +
        largest.name +
        (candidates.length === 1 ? ' changed the ' : ' gave the largest absolute change in the ') +
        logScale +
        ' (' +
        fmt(size) +
        '). The resulting ' +
        (binary ? 'odds ratio' : 'coefficient') +
        ' was ' +
        ci(largest.omitted) +
        '.') + (binary ? ' Odds ratios can also change through non-collapsibility.' : '')
  const opposing = adjust.filter(
    (_, i) => shift(single[i].effect, base.effect) * shift(full.effect, base.effect) < 0,
  )
  const [ay, ax] = availablePairs(table, selected)
  const available = ay.length
  let sampleCheck = ''
  let coverage = 'All observed outcome and predictor pairs were retained after adjustment.'
  if (available > n) {
    try {
      const wider = fit(ay, [ax], binary)
      add('All pairs · n=' + available, wider, false)
      const sampleShift = Math.abs(shift(base.effect, wider.effect))
      const adjustmentShift = Math.abs(shift(full.effect, base.effect))
      sampleCheck =
        ' On the ' +
        logScale +
        ' scale, restricting the sample changed the estimate by ' +
        fmt(sampleShift) +
        ' in absolute terms and adjustment changed it by ' +
        fmt(adjustmentShift) +
        '.'
      coverage =
        'The unadjusted estimate was ' +
        fmt(wider.effect.estimate) +
        ' on ' +
        available +
        ' available pairs and ' +
        fmt(base.effect.estimate) +
        ' on the ' +
        n +
        ' complete rows. This shift reflects the change in sample alone.'
    } catch {
      coverage =
        'Unadjusted fit on all ' +
        available +
        ' observed pairs was unstable. The impact of sample restriction remains unresolved.'
    }
  }
  const model = full.model
  const maxCook = Math.max(...model.cooks)
  const index = model.cooks.indexOf(maxCook)
  const remove = (col: number[]) => col.filter((_, i) => i !== index)
  const nullValue = binary ? 1 : 0
  const includesNull = (t: Estimate) => t.lower <= nullValue && t.upper >= nullValue
  const wide = includesNull(full.effect)
  let caution = ''
  let influence
  try {
    const deletion = fit(remove(y), [x, ...z].map(remove), binary)
    add('Omit highest Cook’s D', deletion, false)
    if (scale(deletion.effect.estimate) * scale(full.effect.estimate) < 0)
      caution = ' The direction reverses when the most influential observation is omitted.'
    else if (includesNull(deletion.effect) !== wide)
      caution =
        ' Omitting the most influential observation changes whether the interval includes ' +
        nullValue +
        '. Interpret the result cautiously.'
    influence =
      'Omitting the highest-influence row gave ' +
      ci(deletion.effect) +
      '. Check that observation against the source data before considering any exclusion.'
  } catch {
    influence =
      'The highest-influence deletion was unstable. Dependence on that observation remains unresolved.'
  }
  const checks = plan.patterns ? patternChecks(input, plan, index) : undefined
  const extensions = checks ? patternSummary(checks, adjust) : undefined
  const refinement = plan.refine && checks ? refineModel(input, checks, binary) : undefined
  const revised =
    refinement && checks ? refinementReading(refinement, checks, adjust, binary) : undefined
  const figure: RegressionFigure = {
    kind: 'regression',
    outcome: label(outcome),
    exposure: label(exposure),
    n,
    intervals,
    ...('events' in model && plan.event !== undefined
      ? { odds: { events: model.events, eventIndex: plan.event } }
      : {}),
    comparison: {
      available,
      deltaAic,
      candidates,
      ...(checks ? { checks } : {}),
      ...(refinement ? { refinement } : {}),
    },
  }
  const reversed = scale(full.effect.estimate) * scale(base.effect.estimate) < 0
  const shiftText =
    Math.abs(shift(full.effect, base.effect)) < 1e-10
      ? 'The estimates were nearly identical.'
      : reversed
        ? 'Adjustment reversed the estimated direction.'
        : 'The adjusted estimate moved ' +
          (Math.abs(scale(full.effect.estimate)) < Math.abs(scale(base.effect.estimate))
            ? 'toward'
            : 'away from') +
          ' the null.'
  const maxVif = Math.max(...model.terms.map((t) => t.vif))
  const diagnostics =
    'events' in model
      ? model.events +
        ' events. In-sample Brier score ' +
        fmt(model.brier) +
        '.' +
        (Math.min(model.events, n - model.events) < 10 * model.terms.length
          ? ' Sparse outcome relative to model size. Wald intervals may be unreliable.'
          : '')
      : 'Adjusted R² ' +
        fmt(model.adjustedR2) +
        '. HC3 robust check · ' +
        ci(model.terms[0].hc3) +
        '.' +
        (wide !== (model.terms[0].hc3.lower <= 0 && model.terms[0].hc3.upper >= 0)
          ? ' Whether the interval includes zero depends on the uncertainty method.'
          : '')
  const notes = [
    'Results',
    figure.outcome +
      ' · ' +
      figure.exposure +
      (exposure.levels ? '' : ' per unit') +
      ' · ' +
      n +
      ' of ' +
      table.rows.length +
      ' rows.',
    'Adjusted ' +
      (binary ? 'odds ratio ' : 'coefficient ') +
      ci(full.effect) +
      '. Unadjusted on the same rows · ' +
      ci(base.effect) +
      '. ' +
      shiftText +
      (wide
        ? ' The adjusted interval includes ' + nullValue + '. Direction remains uncertain.'
        : ' The adjusted interval excludes ' + nullValue + ' under this model.') +
      caution +
      sampleCheck,
    ...(revised
      ? [
          ...(checks!.some((c) => 'test' in c && c.test.holm <= 0.05)
            ? []
            : [extensions!.headline]),
          revised.headline,
          ...revised.details,
          'Internal validation only. External replication remains open.',
        ]
      : extensions
        ? [extensions.headline]
        : []),
    'Competing explanations',
    coverage,
    explanation,
    ...(opposing.length
      ? [
          'Adjusting separately for ' +
            opposing.map((c) => c.name).join(', ') +
            ' moved the estimate in the opposite direction to joint adjustment. Check predictor overlap.',
        ]
      : []),
    'Unadjusted minus adjusted AIC · ' +
      fmt(deltaAic[1]) +
      '. Lower AIC favors penalized fit on these rows. It does not identify confounders.',
    ...(extensions
      ? [
          'Exploratory checks',
          binary
            ? 'Conditional estimates and added terms use log odds.'
            : 'Conditional estimates use outcome units.',
          ...(revised
            ? checks!.map((c) => {
                const name = c.target ? adjust[c.target - 1].name : 'Quadratic'
                return (
                  name +
                  ' · separate ' +
                  ('reason' in c ? 'withheld (' + c.reason + ')' : 'Holm p ' + fmt(c.test.holm))
                )
              })
            : extensions.details),
        ]
      : candidates.map(
          (c, i) =>
            c.name +
            ' · r with predictor ' +
            fmt(c.exposureR) +
            ', with outcome ' +
            fmt(c.outcomeR) +
            ' · adjusted for this alone ' +
            fmt(single[i].effect.estimate) +
            ' · omitting this ' +
            fmt(c.omitted.estimate) +
            '.',
        )),
    'Sensitivity',
    influence,
    'Diagnostics',
    diagnostics,
    'Maximum VIF ' +
      fmt(maxVif) +
      (maxVif > 5 ? ' suggests predictor overlap.' : '.') +
      ' Maximum Cook’s D ' +
      fmt(maxCook) +
      ' · ' +
      model.cooks.filter((v) => v > 4 / n).length +
      ' above 4/n. All complete rows retained in the primary fit.',
    'Methods',
    (binary
      ? 'Additive logistic regression with Wald odds ratio intervals'
      : 'Ordinary least squares with t intervals') +
      ' and an intercept. Adjusted for ' +
      adjust.map(label).join(', ') +
      '. For binary fields the second level shown is the reference.',
    'Complete cases, no imputation. Missing per field (blank, NA, N/A or NULL) · ' +
      selected.map((c) => c.name + ' ' + c.missing).join(', ') +
      '.',
    ...(revised
      ? [
          'Jointly fit the planned terms, preserving main effects. Five-fold cross-validation on complete rows with training-only centering. Compare errors with the additive fit and each term omitted. Fold wins describe consistency, without a significance test.',
        ]
      : []),
    ...(checks
      ? [
          'Separate extensions of the full model on the same independent rows. ' +
            (binary
              ? 'Log-odds coefficients and two-sided Wald tests. '
              : 'Coefficients and two-sided t tests. ') +
            'Holm correction across ' +
            checks.length +
            ' planned tests including withheld terms, repeated after removing the highest Cook’s D row. Pointwise 95% intervals. Conditional slopes use observed levels or quartiles. Correction covers this family only. Seek independent replication. No causal inference.',
        ]
      : [
          'Pearson correlations and changes in estimates flag possible explanations. They cannot establish timing, confounding or causality. Consider selection bias, unmeasured factors, mediators and colliders. Assume independent rows and linear predictor terms. These exploratory intervals are unadjusted for multiple comparisons.',
        ]),
  ]
  // The attachment has a 4,000-character narrative budget. Preserve the
  // decisions and coding, leaving the complete estimate tables in the figure.
  const longReport =
    revised &&
    notes.join('\n').length + intervals.reduce((n, t) => n + t.label.length + 25, 100) > 4000
  const compact = longReport
    ? [
        ...notes.slice(0, notes.indexOf('Competing explanations') + 1),
        explanation,
        'Sensitivity',
        influence,
        'Diagnostics',
        diagnostics,
        'Maximum VIF ' + fmt(maxVif) + ' · maximum Cook’s D ' + fmt(maxCook) + '.',
        'Methods',
        notes[notes.indexOf('Methods') + 1],
        'Complete cases. Missing counts in model order (outcome first) · ' +
          selected.map((c) => c.missing).join(', ') +
          '.',
        'Separate and joint extensions. Holm correction within each family of ' +
          checks!.length +
          ' planned checks. Pointwise 95% intervals. Sensitivity omits the highest Cook’s D row. Five-fold internal comparison with training-only centering. No causal inference.',
      ]
    : notes
  const summary = snapshot(
    'Multivariable investigation',
    binary ? 'Primary odds ratio' : 'Primary coefficient',
    intervals.map((t) => ({ label: t.label, value: t.estimate })),
    compact,
    isSample(table),
  )
  const pairs: [number, number][] =
    'prob' in model
      ? model.prob.map((p, i) => [p, (y[i] - p) / Math.sqrt(p * (1 - p))])
      : model.residuals.map((r, i) => [y[i] - r, r])
  return {
    snapshot: summary,
    figure,
    pairs,
    report: { figure, selected, terms: model.terms, maxCook, maxVif },
  }
}
