import { lockStrategies } from './generalization.ts'
import type { Dataset } from './dataset.ts'
import { sum } from './descriptive.ts'
import { checkCopies, checkOverlap, scoreCohort } from './externalValidation.ts'
import { logisticModel } from './logisticModel.ts'
import {
  fitPrediction,
  validationScores,
  validationFolds,
  type Refinement,
} from './modelRefinement.ts'
import type { regressionInput } from './regressionPlan.ts'

type Correction = { intercept: number; slope: number }
type Scored = ReturnType<typeof scoreCohort>
const mean = (x: number[]) => sum(x) / x.length
const fmt = (x: number) => String(+x.toPrecision(4))
const inverseLogit = (x: number) => 1 / (1 + Math.exp(-x))
export function predictor(p: number, binary: boolean) {
  if (!binary) return p
  const bounded = Math.min(1 - 1e-12, Math.max(1e-12, p))
  return Math.log(bounded / (1 - bounded))
}
export function apply(c: Correction, x: number[], binary: boolean) {
  return x.map((v) => {
    const estimate = c.intercept + c.slope * v
    if (!Number.isFinite(estimate)) throw Error('Unstable recalibration. Check measurement scales.')
    return binary ? inverseLogit(estimate) : estimate
  })
}

export function shift(x: number[], y: number[], binary: boolean): Correction {
  if (!binary) return { slope: 1, intercept: mean(y.map((v, i) => v - x[i])) }
  // The logistic intercept score is monotone. With clipped logits and both
  // outcomes present, these brackets cover all allowed cohort sizes.
  let lo = -60,
    hi = 60
  const events = sum(y)
  for (let i = 0; i < 60; i++) {
    const mid = (lo + hi) / 2
    if (sum(x.map((v) => inverseLogit(v + mid))) < events) lo = mid
    else hi = mid
  }
  return { slope: 1, intercept: (lo + hi) / 2 }
}

export function rescale(x: number[], y: number[], binary: boolean): Correction | undefined {
  if (x.length < 30 || (binary && Math.min(sum(y), y.length - sum(y)) < 10)) return
  const center = mean(x)
  const variation = sum(x.map((v) => (v - center) ** 2))
  if (!(variation > 0) || Math.max(...x) === Math.min(...x)) return
  let slope: number
  if (binary) {
    try {
      slope = Math.log(logisticModel(y, [x]).terms[0].estimate)
    } catch {
      return
    }
  } else {
    const average = mean(y)
    slope = sum(x.map((v, i) => (v - center) * (y[i] - average))) / variation
  }
  if (!(slope > 0 && Number.isFinite(slope))) return
  const scaled = x.map((v) => v * slope)
  if (binary && scaled.some((v) => Math.abs(v) > 40)) return
  const { intercept } = shift(scaled, y, binary)
  if (!Number.isFinite(intercept)) return
  return { slope, intercept }
}

// Only cohort two can influence the challenger. Never replace it with the
// best-looking correction on cohort three, even after a disappointing result.
export function chooseCorrection(predictions: number[], y: number[], binary: boolean) {
  const x = predictions.map((v) => predictor(v, binary))
  const simple = shift(x, y, binary)
  const alternative = rescale(x, y, binary)
  const fallback = { ...simple, method: 'offset' as const }
  if (!alternative) return { ...fallback, comparison: undefined }
  const folds = validationFolds(y.length)
  let offset = 0,
    scaled = 0,
    wins = 0
  const improves = (a: number, b: number) => a < b * (1 - 1e-10)
  for (let k = 0; k < 5; k++) {
    const train = (v: number[]) => v.filter((_, i) => folds[i] !== k)
    const test = (v: number[]) => v.filter((_, i) => folds[i] === k)
    const tx = train(x),
      ty = train(y),
      hx = test(x),
      hy = test(y)
    const candidate = rescale(tx, ty, binary)
    if (!candidate) return { ...fallback, comparison: undefined }
    const loss = (c: Correction) => sum(apply(c, hx, binary).map((p, i) => (p - hy[i]) ** 2))
    const a = loss(shift(tx, ty, binary)),
      b = loss(candidate)
    offset += a
    scaled += b
    if (improves(b, a)) wins++
  }
  const comparison = { offset: offset / y.length, scaled: scaled / y.length, wins }
  return wins >= 4 && improves(scaled, offset)
    ? { ...alternative, method: 'scaled' as const, comparison }
    : { ...fallback, comparison }
}

// A descriptive reference, never a selection threshold or an in-sample error.
function trainingReference(
  input: ReturnType<typeof regressionInput>,
  binary: boolean,
  refinement?: Refinement,
) {
  if (refinement && 'terms' in refinement) {
    return 'folds' in refinement.validation
      ? validationScores(refinement.validation.folds, binary).joint
      : undefined
  }
  if (input.n < 20) return
  const folds = validationFolds(input.n)
  let total = 0
  try {
    for (let k = 0; k < 5; k++) {
      const training = input.values.map((col) => col.filter((_, i) => folds[i] !== k))
      const held = input.values.map((col) => col.filter((_, i) => folds[i] === k))
      const y = training[0]
      if (
        y.length < 5 * training.length ||
        (binary && Math.min(sum(y), y.length - sum(y)) < 5 * (training.length - 1))
      )
        return
      total += held[0].length * fitPrediction(training, [], binary).loss(held)
    }
    return binary ? total / input.n : Math.sqrt(total / input.n)
  } catch {
    return
  }
}

export type Transport = ReturnType<typeof investigateTransport>['summary']
export function investigateTransport(
  training: Dataset,
  calibration: Dataset,
  test: Dataset,
  input: ReturnType<typeof regressionInput>,
  second: Scored,
  refinement?: Refinement,
  strategies = false,
  predictive = false,
  selectFill = false,
) {
  if (!test.sha256 || test.sha256 === training.sha256 || test.sha256 === calibration.sha256)
    throw Error('Choose an untouched third cohort, separate from both earlier files.')
  const binary = !!input.selected[0].levels
  const reference = trainingReference(input, binary, refinement)
  const correction = chooseCorrection(second.main, second.values[0], binary)
  const evaluate = strategies ? lockStrategies(input, second, refinement, predictive, selectFill ? calibration : undefined) : undefined
  const idsChecked = checkOverlap(calibration, test)
  const third = scoreCohort(training, test, input, refinement, 'Test')
  checkCopies(second.values, third.values, idsChecked)
  const adjusted = apply(
    correction,
    third.main.map((p) => predictor(p, binary)),
    binary,
  )
  const y = third.values[0]
  const losses = y.map((v, i) => (v - adjusted[i]) ** 2)
  const delta = y.map((v, i) => (v - third.main[i]) ** 2 - losses[i])
  const gain = mean(delta)
  const margin =
    1.96 * Math.sqrt(sum(delta.map((v) => (v - gain) ** 2)) / (delta.length * (delta.length - 1)))
  const metric = (e: number[]) => (binary ? mean(e) : Math.sqrt(mean(e)))
  const ranges = third.summary.ranges
    ? {
        inside: metric(losses.filter((_, i) => !third.outside[i])),
        outside: metric(losses.filter((_, i) => third.outside[i])),
      }
    : undefined
  const comparison = evaluate?.(test, third)
  const result = {
    ...(comparison ? { strategies: comparison.summary } : {}),
    correction,
    ...(reference === undefined ? {} : { reference }),
    test: third.summary,
    idsChecked,
    score: metric(losses),
    predicted: mean(adjusted),
    gain,
    margin,
    ...(ranges ? { ranges } : {}),
  }
  const numbers = [
    ...Object.values(result),
    ...Object.values(correction),
    ...Object.values(correction.comparison ?? {}),
    ...Object.values(ranges ?? {}),
  ]
  if (numbers.some((x) => typeof x === 'number' && !(Math.abs(x) <= 1e100)))
    throw Error('Unstable transport estimates. Check measurement scales.')
  // Only summary may be persisted. Row-level values are for in-tab site checks.
  return { summary: result, third, adjusted, alternativeLoss: comparison?.challenger }
}

export function transportNotes(
  t: Transport,
  second: Scored,
  input: ReturnType<typeof regressionInput>,
) {
  const { test, correction: c } = t,
    cal = second.summary
  const binary = !!input.selected[0].levels
  const metric = binary ? 'Brier score' : 'RMSE'
  const low = t.gain - t.margin,
    high = t.gain + t.margin
  const changed = test.shifts.map((s, i) => ({
    name: s.name,
    difference: s.shift - cal.shifts[i].shift,
  }))
  const largest = changed.reduce((a, b) =>
    Math.abs(a.difference) >= Math.abs(b.difference) ? a : b,
  )
  const offset = (p: number, o: number) => fmt(p - o)
  const model = test.omitted.length ? 'joint' : 'additive'
  return [
    'Results',
    (low > 0
      ? 'Recalibration reduced prediction error in the third cohort.'
      : high < 0
        ? 'Recalibration increased prediction error in the third cohort. Retain the original model for comparison.'
        : 'The third cohort did not establish a reliable improvement.') +
      ' ' +
      metric +
      ' changed from ' +
      fmt(test.score) +
      ' to ' +
      fmt(t.score) +
      ' on ' +
      test.n +
      ' complete rows. Lower is better.',
    ...(test.outside > 0
      ? [
          'Extrapolation · ' +
            test.outside +
            ' of ' +
            test.n +
            ' test rows fall outside at least one training range.' +
            (test.outside === test.n
              ? ' No test rows were inside every training range. Check measurement units and population differences before applying this model.'
              : ' Check whether those observations represent the intended population.'),
        ]
      : []),
    'Mean squared error reduction ' +
      fmt(t.gain) +
      ' (approximate paired 95% interval ' +
      fmt(low) +
      ' to ' +
      fmt(high) +
      '). A constant training mean scored ' +
      fmt(test.constant) +
      (t.score >= test.constant
        ? '. Even after correction the model did not beat that baseline.'
        : '.'),
    t.reference === undefined
      ? 'A stable five-fold training reference was unavailable. Recovery of earlier performance cannot be assessed.'
      : 'Five-fold training ' +
        metric +
        ' was ' +
        fmt(t.reference) +
        '. ' +
        (t.score > t.reference
          ? 'Test error remains above that reference.'
          : 'Test error was at or below that reference.') +
        ' This cross-population comparison is descriptive.',
    'Average prediction minus observation · cohort two ' +
      offset(cal.predicted, cal.observed) +
      ', cohort three before ' +
      offset(test.predicted, test.observed) +
      ', after ' +
      offset(t.predicted, test.observed) +
      '. ' +
      (Math.abs(test.observed - t.predicted) > Math.abs(test.observed - test.predicted)
        ? 'The average offset grew. Check changes in baseline outcomes and coding.'
        : 'Compare the remaining offset with the error in individual predictions.'),
    'Competing explanations',
    'Largest shift from calibration to test · ' +
      largest.name +
      ' (' +
      fmt(largest.difference) +
      ' training SD).' +
      (t.ranges && test.ranges
        ? ' ' +
          metric +
          ' inside ' +
          fmt(test.ranges.inside) +
          ' to ' +
          fmt(t.ranges.inside) +
          ', outside ' +
          fmt(test.ranges.outside) +
          ' to ' +
          fmt(t.ranges.outside) +
          '.'
        : ''),
    'Methods',
    input.selected[0].name +
      (binary ? ' (event ' + input.selected[0].levels![1] + ')' : '') +
      ' on ' +
      input.selected
        .slice(1)
        .map((s) => s.name)
        .join(', ') +
      '. Frozen ' +
      model +
      ' model. Complete rows · training ' +
      input.n +
      '/' +
      cal.trainingTotal +
      ', calibration ' +
      cal.n +
      '/' +
      cal.total +
      ', test ' +
      test.n +
      '/' +
      test.total +
      '.',
    'Cohort two alone set the ' +
      (binary ? 'log-odds' : 'prediction') +
      ' correction · intercept ' +
      fmt(c.intercept) +
      ', slope ' +
      fmt(c.slope) +
      '. ' +
      (c.comparison
        ? 'Fitting a slope improved ' +
          c.comparison.wins +
          ' of five calibration folds. It required lower pooled error and at least four wins.'
        : 'Insufficient support for stable positive slope comparisons. Only the intercept changed.'),
    'The interval covers test sampling only. Small samples and extreme errors can distort it. Improvement here cannot prove recovery of training performance or transfer to other populations.',
    (cal.idsChecked && test.idsChecked && t.idsChecked
      ? 'No shared identifiers detected in checked fields.'
      : 'Identifier checks incomplete.') +
      ' Independence and comparable measurements rely on researcher confirmation. Use fresh data after further changes.',
  ]
}
