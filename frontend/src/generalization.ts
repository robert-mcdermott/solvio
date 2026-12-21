import { selectRidge, imputePredictions, imputations } from './predictionChecks.ts'
import { guard } from './patternChecks.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, sum } from './descriptive.ts'
import type { scoreCohort } from './externalValidation.ts'
import { fitPrediction, type Refinement } from './modelRefinement.ts'
import type { regressionInput } from './regressionPlan.ts'

type Input = ReturnType<typeof regressionInput>
type Scored = ReturnType<typeof scoreCohort>
type Model = 'primary' | 'additive' | 'quadratic' | 'interaction'
export const modelLabels = {
  primary: 'Primary predictor alone',
  additive: 'Additive terms only',
  quadratic: 'Additive + primary squared',
  interaction: 'Additive + primary × first adjustment',
}
const mean = (v: number[]) => sum(v) / v.length
const median = (v: number[]) => {
  const x = [...v].sort((a, b) => a - b)
  return (x[Math.floor((x.length - 1) / 2)] + x[Math.floor(x.length / 2)]) / 2
}
const loss = (y: number[], p: number[]) => y.map((v, i) => (v - p[i]) ** 2)
function paired(before: number[], after: number[]) {
  const delta = before.map((v, i) => v - after[i])
  const gain = mean(delta)
  return {
    gain,
    margin:
      1.96 *
      Math.sqrt(sum(delta.map((v) => (v - gain) ** 2)) / (delta.length * (delta.length - 1))),
  }
}

export type Strategies = ReturnType<ReturnType<typeof lockStrategies>>['summary']
// Freeze the entire candidate list, contrast, grouping rule and imputation values
// before seeing any values from the independent test file.
export function lockStrategies(
  input: Input,
  cal: Scored,
  refinement?: Refinement,
  predictive = false,
  calibration?: Dataset,
) {
  const binary = !!input.selected[0].levels
  const [trainY, ...trainX] = input.values
  const metric = (errors: number[]) => (binary ? mean(errors) : Math.sqrt(mean(errors)))
  const supported = (y: number[]) =>
    y.length >= 20 && (!binary || Math.min(sum(y), y.length - sum(y)) >= 5)
  const targets = refinement && 'terms' in refinement ? refinement.terms.map((t) => t.target) : []
  const candidates: { model: Model; score: number; predict: (x: number[][]) => number[] }[] = []
  const unavailable: Model[] = []
  function add(model: Model, target?: number) {
    const values = model === 'primary' ? input.values.slice(0, 2) : input.values
    const slopes = values.length - 1 + Number(target !== undefined)
    if (
      (target !== undefined && guard(input.values, target, input, binary)) ||
      input.n < 5 * (slopes + 1) ||
      (binary && Math.min(sum(trainY), input.n - sum(trainY)) < 5 * slopes)
    ) {
      unavailable.push(model)
      return
    }
    try {
      const fit = fitPrediction(values, target === undefined ? [] : [target], binary)
      const predict = (x: number[][]) => fit.predictions(model === 'primary' ? x.slice(0, 1) : x)
      const score = metric(loss(cal.values[0], predict(cal.values.slice(1))))
      if (!Number.isFinite(score) || score > 1e100) throw Error('Unstable candidate.')
      candidates.push({ model, score, predict })
    } catch {
      unavailable.push(model)
    }
  }
  if (trainX.length > 1) add('primary')
  if (targets.length) add('additive')
  if (!input.selected[1].levels && !(targets.length === 1 && targets[0] === 0)) add('quadratic', 0)
  if (trainX.length > 1 && !(targets.length === 1 && targets[0] === 1)) add('interaction', 1)
  const chosen = candidates.length
    ? candidates.reduce((a, b) => (b.score < a.score * (1 - 1e-10) ? b : a))
    : undefined
  const shifts = cal.summary.shifts
  const j = shifts.reduce((a, s, i) => (Math.abs(s.shift) > Math.abs(shifts[a].shift) ? i : a), 0)
  const cut = input.selected[j + 1].levels ? 0.5 : median(trainX[j])
  // Standardize the original model's test MSE to calibration group proportions.
  // This describes the mix of a single variable, not an explanation of causality.
  function strata(c: Scored) {
    const y = c.values[0]
    const split = c.values[j + 1].map((v) => v > cut)
    const errors = loss(y, c.main)
    const group = (high: boolean) => {
      const rows = (_: number, i: number) => split[i] === high
      const values = y.filter(rows)
      return supported(values) ? { n: values.length, mse: mean(errors.filter(rows)) } : undefined
    }
    const low = group(false),
      high = group(true)
    if (low && high) return { low, high }
  }
  const origin = strata(cal)
  const fill = trainX.map((v, k) =>
    input.selected[k + 1].levels
      ? [Number(mean(v) > 0.5), Number(mean(v) > 0.5)]
      : [median(v), mean(v)],
  )
  const regularized = predictive ? selectRidge(input.values, cal.values, binary) : undefined
  const additive = fitPrediction(input.values, [], binary)
  const extra = (data: Dataset) => {
    // scoreCohort has already validated all numeric values and category levels.
    const indices = input.selected.map((c) => data.columns.indexOf(c.name))
    const rows = data.rows.filter(
      (r) =>
        !isMissing(r[indices[0]], 'common') &&
        indices.slice(1).some((i) => isMissing(r[i], 'common')),
    )
    const value = (row: string[], k: number) => {
      const raw = row[indices[k]]
      return input.selected[k].levels?.indexOf(raw) ?? Number(raw)
    }
    const y = rows.map((r) => value(r, 0))
    if (!supported(y)) return { n: y.length }
    const errors = (method: number) =>
      loss(
        y,
        additive.predictions(
          fill.map((pair, k) =>
            rows.map((r) =>
              isMissing(r[indices[k + 1]], 'common') ? pair[method] : value(r, k + 1),
            ),
          ),
        ),
      )
    const pooled = predictive
      ? imputePredictions(
          trainX,
          trainX.map((v, i) => (input.selected[i + 1].levels ? 0.5 : median(v))),
          rows.map((row) =>
            trainX.map((_, j) =>
              isMissing(row[indices[j + 1]], 'common') ? null : value(row, j + 1),
            ),
          ),
          additive.predictions,
        )
      : undefined
    const mi = pooled && loss(y, pooled)
    const med = errors(0),
      avg = errors(1)
    const constant = loss(y, Array(y.length).fill(cal.summary.trainMean))
    return {
      losses: { mean: avg, median: med, multiple: mi, constant },
      n: y.length,
      scores: {
        ...(mi ? { multiple: { draws: imputations, score: metric(mi), ...paired(avg, mi) } } : {}),
        median: metric(med),
        mean: metric(avg),
        constant: metric(constant),
        ...paired(avg, med),
      },
    }
  }
  // Lock the fill rule before touching any test rows. Compare only within the
  // additional rows with measured outcomes, never against complete-row losses.
  const choose = (data: Dataset) => {
    const { n, scores } = extra(data)
    if (!scores) return { n }
    const methods = [
      { method: 'mean' as const, score: scores.mean },
      { method: 'median' as const, score: scores.median },
      ...(scores.multiple ? [{ method: 'multiple' as const, score: scores.multiple.score }] : []),
    ]
    const best = methods.reduce((a, b) => (b.score < a.score * (1 - 1e-10) ? b : a))
    return { n, methods, constant: scores.constant, selected: best.method }
  }
  const locked = calibration ? choose(calibration) : undefined
  return (data: Dataset, test: Scored) => {
    const { losses, ...missing } = extra(data)
    const chosenLoss = locked?.selected && losses?.[locked.selected]
    const y = test.values[0]
    const challenger = chosen && loss(y, chosen.predict(test.values.slice(1)))
    const ridgeLoss = regularized && loss(y, regularized.predict(test.values.slice(1)))
    const destination = strata(test)
    const result = {
      ...(regularized && ridgeLoss
        ? {
            ridge: {
              penalty: regularized.lambda,
              calibration: regularized.scores,
              score: metric(ridgeLoss),
              ...paired(loss(y, test.main), ridgeLoss),
            },
          }
        : {}),
      candidates: candidates.map(({ model, score }) => ({ model, score })),
      unavailable,
      ...(chosen && challenger
        ? {
            alternative: {
              model: chosen.model,
              score: metric(challenger),
              ...paired(loss(y, test.main), challenger),
            },
          }
        : {}),
      predictor: j,
      ...(origin && destination
        ? { population: { cut, calibration: origin, test: destination } }
        : {}),
      missing,
      ...(locked
        ? {
            selection: {
              ...locked,
              ...(chosenLoss && losses
                ? { test: { score: metric(chosenLoss), ...paired(losses.constant, chosenLoss) } }
                : {}),
            },
          }
        : {}),
    }
    const verify = (v: unknown) => {
      if (typeof v === 'number' && !(Math.abs(v) <= 1e100))
        throw Error('Unstable model comparison. Check scales before reporting.')
      if (v && typeof v === 'object') Object.values(v).forEach(verify)
    }
    verify(result)
    return { summary: result, challenger }
  }
}

const fmt = (v: number) => String(+v.toPrecision(5))
export function mixEffect(p: NonNullable<Strategies['population']>) {
  const { calibration: c, test: t } = p
  const weight = (a: typeof c) => a.high.n / (a.low.n + a.high.n)
  const mix = (weight(t) - weight(c)) * (t.high.mse - t.low.mse)
  const within = weight(c) * (t.high.mse - c.high.mse) + (1 - weight(c)) * (t.low.mse - c.low.mse)
  return { mix, within }
}
export const fillLabels = {
  mean: 'Mean fill',
  median: 'Median fill',
  multiple: 'Multiple imputation',
}
export function selectionText(s: Strategies, binary: boolean) {
  const choice = s.selection
  if (!choice) return ''
  const intro = choice.n + ' calibration rows with observed outcomes and missing predictors. '
  if (!choice.selected)
    return intro + 'Insufficient support to select a method. Test scores are descriptive only.'
  const selected = fillLabels[choice.selected]
  const test = choice.test
  const verdict = !test
    ? 'Insufficient test rows or donor support. No substitute selected.'
    : 'On ' +
      s.missing.n +
      ' independent incomplete test rows, ' +
      (binary ? 'Brier score ' : 'RMSE ') +
      fmt(test.score) +
      ' vs ' +
      fmt(s.missing.scores!.constant) +
      ' for the training mean. Paired MSE reduction ' +
      fmt(test.gain) +
      ' (approx. 95% interval ' +
      fmt(test.gain - test.margin) +
      ' to ' +
      fmt(test.gain + test.margin) +
      '). ' +
      (test.margin > 0 && Math.abs(test.gain) > test.margin
        ? test.gain > 0
          ? 'Lower error than the constant.'
          : 'Higher error than the constant.'
        : 'Difference uncertain.')
  return intro + selected + ' selected before testing. ' + verdict
}
export function strategyNotes(s: Strategies, v: Scored['summary'], binary: boolean) {
  const a = s.alternative,
    m = s.missing,
    p = s.population
  const pairedText = ({ gain, margin }: { gain: number; margin: number }) =>
    'MSE reduction ' +
    fmt(gain) +
    ' (approx. paired 95% interval ' +
    fmt(gain - margin) +
    ' to ' +
    fmt(gain + margin) +
    ')'
  const metric = binary ? 'Brier' : 'RMSE'
  const verdict = (gain: number, margin: number) =>
    margin > 0 && Math.abs(gain) > margin
      ? gain > 0
        ? 'lower error'
        : 'higher error'
      : 'uncertain change'
  const name = v.shifts[s.predictor].name
  const mix = p && mixEffect(p)
  const effect =
    m.scores && m.scores.margin > 0 && Math.abs(m.scores.gain) > m.scores.margin
      ? (m.scores.gain > 0 ? 'Median' : 'Mean') + ' filling had lower error on these rows.'
      : 'No clear difference between filling strategies.'
  const spec =
    a?.model === 'quadratic'
      ? 'Adding a squared term for ' + v.shifts[0].name
      : a?.model === 'interaction'
        ? 'Adding ' + v.shifts[0].name + ' × ' + v.shifts[1].name
        : a
          ? modelLabels[a.model]
          : ''

  return [
    a
      ? spec +
        ' was selected on calibration, tested separately from recalibration. Test ' +
        metric +
        ' ' +
        fmt(a.score) +
        ' vs original ' +
        fmt(v.score) +
        ' on ' +
        v.n +
        ' complete rows, ' +
        pairedText(a) +
        ', ' +
        verdict(a.gain, a.margin) +
        '.'
      : 'No stable alternative specification available.',
    m.scores
      ? 'Separate test subset · ' +
        m.n +
        ' additional rows with missing predictors. ' +
        effect +
        ' Additive ' +
        metric +
        ' with training means ' +
        fmt(m.scores.mean) +
        ', medians ' +
        fmt(m.scores.median) +
        ', constant ' +
        fmt(m.scores.constant) +
        '. Binary mode for both. ' +
        (m.scores.gain < 0
          ? 'Mean vs median ' + pairedText({ gain: -m.scores.gain, margin: m.scores.margin })
          : 'Median vs mean ' + pairedText(m.scores)) +
        (m.scores.constant <= Math.min(m.scores.median, m.scores.mean)
          ? '. Neither beat the training mean on this subset.'
          : '. No complete-case comparison on this subset.')
      : m.n
        ? m.n +
          ' additional rows with missing predictors. Insufficient support for separate scores.'
        : 'No additional rows with observed outcomes and missing predictors.',
    mix
      ? 'Original model MSE change from calibration to test · ' +
        name +
        ' mix ' +
        fmt(mix.mix) +
        ', within groups ' +
        fmt(mix.within) +
        '. Descriptive only.'
      : 'Limited overlap or sparse groups for ' + name + '. Population decomposition withheld.',
  ]
}

export function predictionNotes(s: Strategies, original: number, binary: boolean) {
  const r = s.ridge
  if (!r) return []
  const metric = binary ? 'Brier' : 'RMSE'
  const summary = (score: number, base: number, gain: number, margin: number) =>
    metric +
    ' ' +
    fmt(score) +
    ' vs ' +
    fmt(base) +
    '. MSE reduction ' +
    fmt(gain) +
    ' (approx. paired 95% interval ' +
    fmt(gain - margin) +
    ' to ' +
    fmt(gain + margin) +
    '). ' +
    (margin > 0 && Math.abs(gain) > margin
      ? gain > 0
        ? 'Lower error.'
        : 'Higher error.'
      : 'Difference uncertain.')
  const m = s.missing.scores,
    mi = m?.multiple
  return [
    'Ridge vs original on complete test rows · λ ' +
      r.penalty +
      ' selected on calibration. ' +
      summary(r.score, original, r.gain, r.margin),
    ...(m
      ? [
          mi
            ? 'Multiple imputation vs mean filling on ' +
              s.missing.n +
              ' separate test rows · ' +
              mi.draws +
              ' draws. ' +
              summary(mi.score, m.mean, mi.gain, mi.margin) +
              (mi.score >= m.constant ? ' No gain over the constant baseline.' : '')
            : 'Multiple imputation withheld. At least one row had fewer than five matching training donors.',
        ]
      : ['Multiple imputation needs enough test rows with known outcomes and missing predictors.']),
  ]
}
