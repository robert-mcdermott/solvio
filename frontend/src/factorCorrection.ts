import { sum } from './descriptive.ts'
import { validationFolds, type fitPrediction } from './modelRefinement.ts'
import { snapshot } from './resultSummary.ts'
import { apply, predictor, shift, rescale } from './transport.ts'

type Model = ReturnType<typeof fitPrediction>
type Candidate = {
  name: string
  omit?: number
  coefficients?: { intercept: number; slope: number }
  mse: number
  wins: number
}
const mean = (v: number[]) => sum(v) / v.length
const fmt = (x: number) => String(+x.toPrecision(4))
const better = (a: number, b: number) => a < b * (1 - 1e-10)

function loss(y: number[], p: number[]) {
  const result = y.map((v, i) => (v - p[i]) ** 2)
  if (!result.every((v) => Number.isFinite(v) && v <= 1e100))
    throw Error('Unstable predictions. Check the measurement scales in all three files.')
  return result
}

// Compare cross-fitted recalibration against fixed predictions from training.
// The test dataset is deliberately absent from this interface.
function propose(
  names: string[],
  binary: boolean,
  [y, ...fields]: number[][],
  full: Model,
  reduced: Model[],
) {
  const p = full.predictions(fields)
  const link = p.map((v) => predictor(v, binary))
  const original = loss(y, p)
  const mse = mean(original)
  const folds = validationFolds(y.length)
  const options: Candidate[] = []
  function add(candidate: Omit<Candidate, 'wins' | 'mse'>, predictions: number[]) {
    const errors = loss(y, predictions)
    let wins = 0
    for (let k = 0; k < 5; k++) {
      const fold = (v: number[]) => sum(v.filter((_, i) => folds[i] === k))
      if (better(fold(errors), fold(original))) wins++
    }
    options.push({ ...candidate, mse: mean(errors), wins })
  }
  for (const adjust of [shift, rescale]) {
    const coefficients = adjust(link, y, binary)
    if (!coefficients) continue
    const held = Array<number>(y.length)
    let valid = true
    for (let k = 0; k < 5; k++) {
      const train = (v: number[]) => v.filter((_, i) => folds[i] !== k)
      const fitted = adjust(train(link), train(y), binary)
      if (!fitted) {
        valid = false
        break
      }
      const corrected = apply(fitted, link, binary)
      folds.forEach((fold, i) => {
        if (fold === k) held[i] = corrected[i]
      })
    }
    if (valid)
      add(
        {
          name: adjust === shift ? 'Intercept adjustment' : 'Intercept and slope adjustment',
          coefficients,
        },
        held,
      )
  }
  reduced.forEach((model, omit) =>
    add(
      { name: 'Omit ' + names[omit], omit },
      model.predictions(fields.filter((_, j) => j !== omit)),
    ),
  )
  const stable = options.filter((c) => better(c.mse, mse) && c.wins >= 4)
  // Still evaluate the leading alternative if calibration was inconclusive,
  // but never endorse such a proposal on the strength of the test alone.
  const selected = (stable.length ? stable : options).reduce((a, b) =>
    better(b.mse, a.mse) ? b : a,
  )
  return { options, selected, qualified: !!stable.length, mse, bias: mean(p) - mean(y) }
}

function paired(original: number[], corrected: number[]) {
  const delta = original.map((v, i) => v - corrected[i])
  let seed = 871
  const draws = Array.from({ length: 500 }, () => {
    let total = 0
    for (let i = 0; i < delta.length; i++) {
      seed = (seed * 16807) % 2147483647
      total += delta[seed % delta.length]
    }
    return total / delta.length
  }).sort((a, b) => a - b)
  return { gain: mean(delta), lower: draws[12], upper: draws[487] }
}

export function correctFactors(
  label: string,
  names: string[],
  binary: boolean,
  training: number[][],
  calibration: number[][],
  full: Model,
  reduced: Model[],
  openTest: () => number[][],
  totals: number[],
) {
  const proposal = propose(names, binary, calibration, full, reduced)
  const { selected, qualified } = proposal
  const [y, ...fields] = openTest()
  const original = full.predictions(fields)
  const corrected = selected.coefficients
    ? apply(
        selected.coefficients,
        original.map((v) => predictor(v, binary)),
        binary,
      )
    : reduced[selected.omit!].predictions(fields.filter((_, j) => j !== selected.omit))
  const center = mean(training[0])
  const baseline = (target: number[]) =>
    loss(
      target,
      target.map(() => center),
    )
  const first = loss(y, original),
    next = loss(y, corrected),
    constant = baseline(y)
  const change = paired(first, next),
    reference = paired(constant, next)
  const metric = binary ? 'Brier score' : 'RMSE'
  const score = (mse: number) => (binary ? mse : Math.sqrt(mse))
  const before = [proposal.mse, selected.mse, mean(baseline(calibration[0]))].map(score)
  const after = [mean(first), mean(next), mean(constant)].map(score)
  const verdict =
    change.upper < 0
      ? 'worse'
      : change.lower <= 0
        ? 'uncertain'
        : !qualified
          ? 'exploratory'
          : reference.lower <= 0
            ? 'baseline'
            : 'improved'
  const advice = {
    worse: 'The correction increased test error. Reject the change.',
    uncertain:
      'The test did not establish an improvement. Keep the original model as the reference.',
    exploratory:
      'The test favored this change, but calibration was inconsistent. Seek independent confirmation.',
    baseline:
      'The correction helped relative to the original but did not clearly beat the training mean.',
    improved:
      'The correction reduced error on the third cohort and beat the training mean. It merits further validation.',
  }[verdict]
  const originalBias = mean(original) - mean(y)
  const proposedBias = mean(corrected) - mean(y)
  const opposite =
    proposal.bias * originalBias < 0 && Math.abs(proposedBias) > Math.abs(originalBias)
  const explanation =
    opposite && verdict === 'worse'
      ? ' The original model ' +
        (proposal.bias > 0 ? 'overpredicted' : 'underpredicted') +
        ' on average in calibration and ' +
        (originalBias > 0 ? 'overpredicted' : 'underpredicted') +
        ' in the test cohort. The change widened that test gap.'
      : ''
  const interval = (d: typeof change) =>
    fmt(d.gain) + ' [' + fmt(d.lower) + ', ' + fmt(d.upper) + ']'
  const terms = selected.coefficients
  const rows = ['Original model', 'Proposed change', 'Training mean']
  const notes = [
    selected.name +
      ' · ' +
      (qualified ? 'Selected on calibration. ' : 'Exploratory comparison only. ') +
      advice +
      explanation,
    metric +
      ' · original → proposed on calibration ' +
      fmt(before[0]) +
      ' → ' +
      fmt(before[1]) +
      ', then on test ' +
      fmt(after[0]) +
      ' → ' +
      fmt(after[1]) +
      '. Lower is better.',
    'Calibration → test · ' +
      metric +
      '. Both models use the same complete rows, including for omission checks.',
    ...rows.map(
      (r, i) =>
        r +
        ' · ' +
        fmt(before[i]) +
        ' → ' +
        fmt(after[i]) +
        '. ' +
        (i === 0
          ? 'Frozen training fit.'
          : i === 1
            ? selected.name + '.'
            : 'Constant forecast from training.'),
    ),
    'Reduction in test mean squared error [paired 95% bootstrap interval] versus original ' +
      interval(change) +
      ' and versus training mean ' +
      interval(reference) +
      '. Positive favors the proposed change.',
    'Mean predicted minus observed · original on calibration ' +
      fmt(proposal.bias) +
      ', original on test ' +
      fmt(originalBias) +
      ', proposed on test ' +
      fmt(proposedBias) +
      '.',
    'Calibration candidates · ' +
      metric +
      ' and folds better than the original. ' +
      proposal.options
        .map((c) => c.name + ' ' + fmt(score(c.mse)) + ' (' + c.wins + '/5)')
        .join(', ') +
      '.',
    ...(proposal.options.some((c) => c.name === 'Intercept and slope adjustment')
      ? []
      : ['Slope adjustment unavailable because of limited data or unstable scaling.']),
    terms
      ? 'Correction on the ' +
        (binary ? 'log odds' : 'outcome') +
        ' scale · intercept ' +
        fmt(terms.intercept) +
        ', slope ' +
        fmt(terms.slope) +
        '.'
      : 'The omission model was fit on training rows only.',
    'Complete rows · training ' +
      training[0].length +
      '/' +
      totals[0] +
      ', calibration ' +
      calibration[0].length +
      '/' +
      totals[1] +
      ', test ' +
      y.length +
      '/' +
      totals[2] +
      '.',
    'Solvio compared frozen omission models and five-fold recalibration on cohort two. Lowest error among candidates improving overall and in at least four folds wins. If none qualify the lowest error is exploratory. Only the chosen alternative was tested. No tuning used cohort three.',
    'Intervals resample paired test observations 500 times with fixed predictions. They omit training and selection uncertainty. Check independence, sampling and units. Reusing test results to revise the model requires a fresh cohort.',
  ]
  const result = snapshot(
    'Correction test · ' + label,
    metric + ' · lower is better',
    rows.map((label, i) => ({ label, value: after[i] })),
    notes,
    false,
  )
  result.chart.training = before
  return {
    figure: undefined,
    snapshot: result,
    report: {
      proposal,
      change,
      reference,
      verdict,
      before,
      after,
      n: y.length,
      meanObserved: mean(y),
      meanOriginal: mean(original),
      meanCorrected: mean(corrected),
    },
  }
}
