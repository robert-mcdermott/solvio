import { checkFit } from './checkFit.ts'
import { sum } from './descriptive.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import {
  coefficientTest,
  correct,
  guard,
  patternName,
  type PatternCheck,
  type Test,
} from './patternChecks.ts'
import type { regressionInput } from './regressionPlan.ts'

type Input = ReturnType<typeof regressionInput>
export type ValidationFold = { n: number; base: number; joint: number; omitted: number[] }
type JointTerm = Test & { target: number }
export type Refinement =
  | { reason: 'support' | 'unstable' }
  | {
      terms: JointTerm[]
      validation: { reason: 'support' | 'unstable' } | { folds: ValidationFold[] }
    }
export const unavailable = {
  support: 'Inadequate sample size, variation or overlap for the planned terms.',
  unstable: 'A fit was unstable. Check separation, redundant terms and measurement scales.',
}

// Fixed shuffle of complete-row positions. No values or fitted results enter the assignment.
// Integer operations are exact in both JS and R. Each observation is held out once.
export function validationFolds(n: number) {
  const order = Array.from({ length: n }, (_, i) => i)
  let seed = 1701
  for (let i = n - 1; i > 0; i--) {
    seed = (seed * 16807) % 2147483647
    const j = seed % (i + 1)
    ;[order[i], order[j]] = [order[j], order[i]]
  }
  const fold = Array<number>(n)
  order.forEach((row, i) => (fold[row] = i % 5))
  return fold
}

function supported(input: Input, values: number[][], targets: number[], binary: boolean) {
  const y = values[0],
    slopes = values.length - 1 + targets.length
  return (
    y.length >= 5 * (slopes + 1) &&
    (!binary || Math.min(sum(y), y.length - sum(y)) >= 5 * slopes) &&
    targets.every((j) => !guard(values, j, input, binary))
  )
}

export function fitPrediction(values: number[][], targets: number[], binary: boolean) {
  const [y, ...main] = values
  const means = main.map((col) => sum(col) / col.length)
  const products = targets.map((j) =>
    main[0].map((x, i) => (x - means[0]) * (main[j][i] - means[j])),
  )
  const design = [...main, ...products]
  const model = binary ? logisticModel(y, design, true) : linearModel(y, design)
  const predict = checkFit(y, design, model.terms, model)
  const terms = targets.map((target, i) => ({
    target,
    ...coefficientTest(model.terms[main.length + i]),
  }))
  function predictions(cols: number[][]) {
    return cols[0].map((_, i) => {
      const row = cols.map((col) => col[i])
      const added = targets.map((j) => (row[0] - means[0]) * (row[j] - means[j]))
      return predict([...row, ...added])
    })
  }
  return {
    terms,
    predictions,
    loss(test: number[][]) {
      const [observed, ...cols] = test
      const predicted = predictions(cols)
      const mse = sum(observed.map((v, i) => (v - predicted[i]) ** 2)) / observed.length
      if (!Number.isFinite(mse) || mse > 1e100) throw Error('Unstable held-out error')
      return mse
    },
  }
}

function validate(input: Input, targets: number[], binary: boolean) {
  const group = validationFolds(input.n)
  const folds: ValidationFold[] = []
  try {
    for (let k = 0; k < 5; k++) {
      const train = input.values.map((v) => v.filter((_, i) => group[i] !== k))
      const test = input.values.map((v) => v.filter((_, i) => group[i] === k))
      if (!supported(input, train, targets, binary)) return { reason: 'support' as const }
      const base = fitPrediction(train, [], binary).loss(test)
      const joint = fitPrediction(train, targets, binary).loss(test)
      const omitted = targets.map((j) =>
        targets.length === 1
          ? base
          : fitPrediction(
              train,
              targets.filter((t) => t !== j),
              binary,
            ).loss(test),
      )
      folds.push({ n: test[0].length, base, joint, omitted })
    }
    return { folds }
  } catch {
    // Never report a pooled score from only the easiest folds.
    return { reason: 'unstable' as const }
  }
}

export function refineModel(input: Input, checks: PatternCheck[], binary: boolean): Refinement {
  // One fixed candidate, without screening on full-sample p-values. A binary
  // predictor's square is identical to its main effect and cannot enter.
  const targets = checks.map((c) => c.target).filter((t) => t !== 0 || !input.selected[1].levels)
  if (!targets.length || !supported(input, input.values, targets, binary))
    return { reason: 'support' }
  try {
    const { terms } = fitPrediction(input.values, targets, binary)
    correct(checks.map((c) => terms.find((t) => t.target === c.target)))
    return { terms, validation: validate(input, targets, binary) }
  } catch {
    return { reason: 'unstable' }
  }
}

const fmt = (n: number) => String(+n.toPrecision(4))
const beats = (a: number, b: number) => a < b - 1e-10 * Math.max(a, b)
export function validationScores(folds: ValidationFold[], binary: boolean) {
  const metric = binary ? 'Brier score' : 'RMSE'
  const scale = (v: number) => (binary ? v : Math.sqrt(v))
  const n = sum(folds.map((f) => f.n))
  const pool = (value: (f: ValidationFold) => number) =>
    scale(sum(folds.map((f) => f.n * value(f))) / n)
  const joint = pool((f) => f.joint)
  const comparison = (key: (f: ValidationFold) => number) => {
    const reference = pool(key)
    const wins = folds.filter((f) => beats(f.joint, key(f))).length
    const improved = beats(joint, reference)
    return { reference, wins, improved, consistent: improved && wins >= 4 }
  }
  return {
    metric,
    scale,
    n,
    joint,
    base: comparison((f) => f.base),
    omitted: folds[0].omitted.map((_, i) => comparison((f) => f.omitted[i])),
  }
}

function describeScores(folds: ValidationFold[], binary: boolean) {
  const scores = validationScores(folds, binary)
  const summary =
    'Held-out ' +
    scores.metric +
    ' · additive ' +
    fmt(scores.base.reference) +
    ', joint ' +
    fmt(scores.joint) +
    '. Lower is better. The joint model improved ' +
    scores.base.wins +
    ' of 5 folds. ' +
    (!scores.base.improved
      ? 'No overall gain. Retain the additive model as the reference.'
      : !scores.base.consistent
        ? 'The gain varied across folds. Keep the additive reference.'
        : 'The joint model is a candidate for external validation.')
  return [scores, summary] as const
}

export function refinementReading(
  result: Refinement,
  checks: PatternCheck[],
  adjust: { name: string }[],
  binary: boolean,
) {
  if ('reason' in result)
    return {
      headline:
        'Joint comparison withheld. ' +
        unavailable[result.reason] +
        ' Separate findings remain exploratory.',
      details: [],
    }
  const { terms, validation } = result
  const [scores, headline] =
    'reason' in validation
      ? ([undefined, 'Held-out comparison withheld. ' + unavailable[validation.reason]] as const)
      : describeScores(validation.folds, binary)
  const details = terms.map((t, i) => {
    const single = checks.find((c) => c.target === t.target)!
    const contribution = scores?.omitted[i]
    let message
    if ('reason' in single) message = 'Separate check unavailable.'
    else if (t.holm > 0.05)
      message =
        single.test.holm <= 0.05
          ? 'Separate signal lost support in the joint fit.'
          : 'Inconclusive in the joint fit.'
    else if (single.test.holm > 0.05) message = 'Emerges only in the joint fit. Confirm separately.'
    else if (t.estimate * single.test.estimate <= 0) message = 'Direction changed in the joint fit.'
    else if (
      !single.deletion ||
      single.deletion.holm > 0.05 ||
      single.deletion.estimate * t.estimate <= 0
    )
      message = 'Sensitive to influence or unresolved.'
    else if (!contribution) message = 'Predictive contribution unverified.'
    else if (!contribution.improved)
      message = 'No held-out gain from this term. Downgrade the finding.'
    else if (!contribution.consistent || !scores?.base.consistent)
      message = 'Held-out support was inconsistent.'
    else message = 'Retained in joint and internal prediction checks. Seek replication.'
    return patternName(t.target, adjust) + ' · ' + message
  })
  return { headline, details }
}
