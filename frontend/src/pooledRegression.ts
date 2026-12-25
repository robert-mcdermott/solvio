import { isMissing, sum } from './descriptive.ts'
import { variance } from './expressionStats.ts'
import { critical95 } from './studyAnalysis.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { checkFit } from './checkFit.ts'
import { isSample, snapshot } from './resultSummary.ts'
import type { Dataset } from './dataset.ts'
import type { RegressionFigure } from './regression.ts'
import type { regressionInput } from './regressionPlan.ts'

const draws = 20
const mean = (v: number[]) => sum(v) / v.length
const fmt = (n: number) => String(+n.toPrecision(5))
type Input = ReturnType<typeof regressionInput>
export type Pool = {
  draws: number
  complete: number
  excluded: number
  terms: {
    missing: number
    outside: number
    reference: number
    within: number
    between: number
    df: number
  }[]
}

// A repeatable stream for matching the exported base R analysis in input order.
export function normalStream(seed = 2417) {
  let state = seed
  const u = () => (state = (state * 16807) % 2147483647) / 2147483647
  return { u, normal: () => Math.sqrt(-2 * Math.log(u())) * Math.cos(2 * Math.PI * u()) }
}

// Normal regression with a flat coefficient prior and inverse-scale prior on variance.
// Regressing independent unit noise on the observed design gives a draw with
// covariance (X'X)^-1, including intercept uncertainty, without forming that inverse.
function completeColumn(
  cols: number[][],
  j: number,
  previous: number[],
  { normal, u }: ReturnType<typeof normalStream>,
) {
  const y = cols[j]
  const observed = (v: number[]) => v.filter((_, i) => Number.isFinite(y[i]))
  const a = observed(y),
    predictors = previous.map((k) => observed(cols[k]))
  const fit = linearModel(a, predictors)
  const predict = checkFit(a, predictors, fit.terms, fit)
  const chi = sum(Array.from({ length: fit.df }, () => normal() ** 2))
  const sigma = fit.residualSD * Math.sqrt(fit.df / chi)
  const noise = a.map(normal)
  const randomFit = linearModel(noise, predictors)
  const perturb = checkFit(noise, predictors, randomFit.terms, randomFit)
  // Type-1 predictive mean matching. Randomize tied donor scores and select
  // uniformly among the five nearest. Sort once per predictor and completion.
  const donors = a
    .map((value, i) => ({ value, score: predict(predictors.map((col) => col[i])), tie: u() }))
    .sort((a, b) => a.score - b.score || a.tie - b.tie)
  let outside = 0
  for (let i = 0; i < y.length; i++) {
    if (Number.isFinite(y[i])) continue
    const row = previous.map((k) => cols[k][i])
    const target = predict(row) + sigma * perturb(row)
    if (!Number.isFinite(target)) throw Error('Unstable donor match. Check units and missingness.')
    if (target < donors[0].score || target > donors[donors.length - 1].score) outside++
    let left = 0,
      right = donors.length
    while (left < right) {
      const mid = (left + right) >> 1
      if (donors[mid].score < target) left = mid + 1
      else right = mid
    }
    // At each step the next closest candidate borders the chosen window.
    for (let k = 0; k < 5; k++) {
      if (
        left > 0 &&
        (right === donors.length || target - donors[left - 1].score <= donors[right].score - target)
      )
        left--
      else right++
    }
    y[i] = donors[left + Math.floor(u() * 5)].value
  }
  return outside
}

export function poolTerm(
  estimates: number[],
  variances: number[],
  residualDF: number,
  binary: boolean,
) {
  const within = mean(variances),
    between = variance(estimates)
  const total = within + (1 + 1 / estimates.length) * between
  const fraction = 1 - within / total
  const observed = ((1 - fraction) * residualDF * (residualDF + 1)) / (residualDF + 3)
  const df = 1 / (1 / observed + fraction ** 2 / (estimates.length - 1))
  if (!(df >= 1 && Number.isFinite(total) && within > 0))
    throw Error('Too little information to pool these fits reliably.')
  const beta = mean(estimates),
    width = critical95(df) * Math.sqrt(total)
  const transform = (v: number) => (binary ? Math.exp(v) : v)
  const estimate = transform(beta),
    lower = transform(beta - width),
    upper = transform(beta + width)
  if (
    ![estimate, lower, upper].every(Number.isFinite) ||
    !(lower < estimate && estimate < upper) ||
    (binary && (lower < 1e-100 || upper > 1e100))
  )
    throw Error('Pooled interval outside reporting limits. Review predictor scales.')
  return { within, between, df, estimate, lower, upper }
}

function preparePool(table: Dataset, input: Input, event?: 0 | 1) {
  const { values, selected, n: complete } = input
  const binary = event !== undefined
  const eligible = table.rows.filter((row) => !isMissing(row[selected[0].index], 'common'))
  const n = eligible.length,
    excluded = table.rows.length - n
  const data = selected.map((c) =>
    eligible.map((row) => {
      const v = row[c.index]
      return isMissing(v, 'common') ? NaN : (c.levels?.indexOf(v) ?? Number(v))
    }),
  )
  const missing = data.map((col) => col.filter(Number.isNaN).length)
  const order = data.map((_, j) => j).sort((a, b) => missing[a] - missing[b])
  if (n === complete)
    throw Error(
      'No missing predictors among rows with an observed outcome. Fit the ordinary regression instead.',
    )
  if (complete < Math.max(20, 5 * selected.length))
    throw Error(
      'Pooling needs at least 20 complete rows and five per fitted parameter including the intercept.',
    )
  if (binary && Math.min(sum(values[0]), complete - sum(values[0])) < 5 * (selected.length - 1))
    throw Error('Pooling needs five events and five non-events per predictor on complete rows.')
  for (const [i, j] of order.entries()) {
    if (!missing[j]) continue
    if (selected[j].levels)
      throw Error(
        'Missing binary predictors need a categorical imputation model. This analysis fills continuous predictors only.',
      )
    if (data[j].some((v, k) => Number.isFinite(v) && Number.isNaN(data[order[i - 1]][k])))
      throw Error(
        'Overlapping gaps need a different imputation model. The observed sets must be nested after ordering predictors by missing count.',
      )
  }
  return { values, selected, complete, binary, n, excluded, data, missing, order }
}

// Decide on eligibility before fitting. A failed model never triggers a
// second attempt with a more favorable estimate or a smaller adjustment set.
export function chooseMissingMethod(table: Dataset, input: Input, event?: 0 | 1) {
  try {
    const { n, complete } = preparePool(table, input, event)
    return {
      pool: true as const,
      reason:
        'Compare ' +
        complete +
        ' complete cases with ' +
        n +
        ' observed outcomes using multiple imputation. Missing continuous predictors follow a nested pattern.',
    }
  } catch (error) {
    if (!(error instanceof Error)) throw error
    return {
      pool: undefined,
      reason:
        error.message +
        ' Proposed method · complete cases. Check for selection bias before interpreting this fit.',
    }
  }
}

export function poolFits(table: Dataset, input: Input, event?: 0 | 1, seed = 2417) {
  const { values, selected, complete, binary, n, excluded, data, missing, order } = preparePool(
    table,
    input,
    event,
  )
  function fit([y, ...x]: number[][]) {
    const model = binary ? logisticModel(y, x) : linearModel(y, x)
    checkFit(y, x, model.terms, model)
    return model.terms
  }
  const reference = fit(values)
  const normal = normalStream(seed),
    outside = missing.map(() => 0)
  const fits = Array.from({ length: draws }, () => {
    const cols = data.map((col) => col.slice())
    order.forEach((j, i) => {
      if (missing[j]) outside[j] += completeColumn(cols, j, order.slice(0, i), normal)
    })
    return fit(cols)
  })
  const label = (c: Input['selected'][number]) =>
    c.name + (c.levels ? ' (' + c.levels[1] + ' vs ' + c.levels[0] + ')' : '')
  const pool: Pool = { draws, complete, excluded, terms: [] }
  const intervals = reference.map((t, k) => {
    const estimates = fits.map((f) => (binary ? Math.log(f[k].estimate) : f[k].estimate))
    const { within, between, df, ...interval } = poolTerm(
      estimates,
      fits.map((f) => f[k].se ** 2),
      n - selected.length,
      binary,
    )
    pool.terms.push({
      missing: missing[k + 1],
      outside: outside[k + 1],
      reference: t.estimate,
      within,
      between,
      df,
    })
    return { label: label(selected[k + 1]), ...interval }
  })
  const figure: RegressionFigure = {
    kind: 'regression',
    n,
    pool,
    exposure: intervals[0].label,
    outcome: label(selected[0]),
    intervals,
    ...(event !== undefined ? { odds: { eventIndex: event, events: sum(data[0]) } } : {}),
  }
  return { figure, pool, reference, intervals, n, complete, excluded, binary, selected }
}

export function pooledRegression(table: Dataset, input: Input, event?: 0 | 1) {
  const { figure, pool, reference, intervals, n, complete, excluded, binary, selected } = poolFits(
    table,
    input,
    event,
  )
  const primary = intervals[0],
    zero = binary ? 1 : 0
  const metric = binary ? 'odds ratio' : 'coefficient'
  const notes = [
    'Results',
    'Pooled ' +
      metric +
      ' for ' +
      primary.label +
      ' · ' +
      fmt(primary.estimate) +
      ' (95% CI ' +
      fmt(primary.lower) +
      ' to ' +
      fmt(primary.upper) +
      '). ' +
      (primary.lower > zero
        ? 'The interval is above '
        : primary.upper < zero
          ? 'The interval is below '
          : 'The interval includes ') +
      zero +
      '.',
    n +
      ' rows with known outcomes, ' +
      complete +
      ' complete before imputation, ' +
      excluded +
      ' excluded for missing outcomes. Complete-case estimate ' +
      fmt(reference[0].estimate) +
      '.',
    'Diagnostics',
    ...pool.terms.map(
      (t, i) =>
        intervals[i].label +
        ' · ' +
        t.missing +
        (t.missing
          ? ' missing, ' +
            t.outside +
            ' of ' +
            t.missing * draws +
            ' matches beyond the donor score range.' +
            (t.outside ? ' Review support at the extremes.' : '')
          : ' missing.'),
    ),
    'Methods',
    'Twenty completed datasets using sequential predictive mean matching (five nearest observed donors with Bayesian regression draws) in increasing order of missingness. Each includes the observed outcome and preceding predictors. Seed 2417. No outcomes imputed.',
    'Each dataset used additive ' +
      (binary
        ? 'logistic regression. Log odds were pooled before exponentiation.'
        : 'linear regression.') +
      ' Rubin’s rules combine within- and between-fit variance. Pointwise 95% t intervals use Barnard–Rubin degrees of freedom.',
    'Assumes independent rows, missing at random given the included variables and compatible conditional models. Check bounds and distributions. This analysis cannot establish causality.',
  ]
  const summary = snapshot(
    'Multiple imputation · ' + (binary ? 'logistic' : 'linear') + ' regression',
    'Pooled ' + metric + ' for ' + figure.outcome,
    intervals.map((i) => ({ label: i.label, value: i.estimate })),
    notes,
    isSample(table),
  )
  return {
    figure,
    report: { selected, figure },
    snapshot: summary,
    pairs: [] as [number, number][],
  }
}
