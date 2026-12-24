import type { Dataset } from './dataset.ts'
import { isMissing, measurement, profile, sum } from './descriptive.ts'
import { fitPrediction, validationScores, type Refinement } from './modelRefinement.ts'
import { patternName } from './patternChecks.ts'
import type { regressionInput } from './regressionPlan.ts'
import { independentRisk } from './studyAnalysis.ts'

type Input = ReturnType<typeof regressionInput>
const mean = (v: number[]) => sum(v) / v.length
const sd = (v: number[]) => {
  const m = mean(v)
  return Math.sqrt(sum(v.map((x) => (x - m) ** 2)) / (v.length - 1))
}
const fmt = (v: number) => String(+v.toPrecision(4))

// Check identifiers locally, including incomplete rows. A clean check cannot
// establish independence when identifiers are missing or independently assigned.
export function checkOverlap(training: Dataset, test: Dataset) {
  const normal = (s: string) => s.toLowerCase().replace(/[ _-]/g, '')
  let checked = false
  training.columns.forEach((name, j) => {
    const field = normal(name)
    if (
      !/^(?:id|identifier|(?:participant|subject|patient|person|donor|animal|sample)(?:id|identifier|number|key|code)?)$/.test(
        field,
      )
    )
      return
    const ids = new Set(training.rows.map((r) => r[j].toLowerCase()))
    test.columns.forEach((column, k) => {
      if (normal(column) !== field) return
      checked = true
      if (test.rows.some((r) => ids.has(r[k].toLowerCase())))
        throw Error(
          'Overlapping identifiers in ' +
            name +
            '. Supply disjoint cohorts with consistent identifiers.',
        )
    })
  })
  return checked
}

export function validationInput(training: Dataset, test: Dataset, input: Input, role: string) {
  if (!training.sha256 || !test.sha256 || training.sha256 === test.sha256)
    throw Error('Choose a different ' + role.toLowerCase() + ' file with independent observations.')
  const risk = independentRisk(test, profile(test, 'common'))
  if (risk) throw Error(role + ' cohort · ' + risk)
  const idsChecked = checkOverlap(training, test)
  const indices = input.selected.map((c) => {
    const j = test.columns.indexOf(c.name)
    if (j < 0)
      throw Error(
        role + ' table needs the exact column name “' + c.name + '”. Check units and definitions.',
      )
    return j
  })
  const values = indices.map(() => [] as number[])
  const complete: number[] = []
  for (const [i, row] of test.rows.entries()) {
    const mapped = indices.map((k, j) => {
      const value = row[k],
        c = input.selected[j]
      if (isMissing(value, 'common')) return null
      if (c.levels) {
        const level = c.levels.indexOf(value)
        if (level < 0)
          throw Error(
            'Unknown ' +
              role.toLowerCase() +
              ' level in ' +
              c.name +
              '. Expected ' +
              c.levels.join(' or ') +
              '.',
          )
        return level
      }
      const x = measurement(value)
      if (x === null)
        throw Error('Invalid number in ' + role.toLowerCase() + ' column ' + c.name + '.')
      return x
    })
    if (mapped.includes(null)) continue
    complete.push(i)
    mapped.forEach((x, j) => values[j].push(x!))
  }
  const n = values[0].length
  if (n < 20) throw Error(role + ' needs at least 20 complete rows. Found ' + n + '.')
  if (input.selected[0].levels && Math.min(sum(values[0]), n - sum(values[0])) < 5)
    throw Error(role + ' needs at least five complete events and five non-events.')
  checkCopies(input.values, values, idsChecked)
  return { values, n, idsChecked, complete }
}

export function checkCopies(training: number[][], values: number[][], idsChecked: boolean) {
  const n = values[0].length
  // Catch copies and subsets even after row reordering, relabeling IDs or changing delimiters.
  const signatures = (cols: number[][]) => cols[0].map((_, i) => cols.map((c) => c[i]).join('|'))
  const source = signatures(training)
  const target = signatures(values)
  const distinct = new Set(source)
  // Low-cardinality designs can exhaust all possible combinations even in
  // small independent cohorts. Shared values alone cannot detect copied rows.
  if (
    (distinct.size === training[0].length &&
      new Set(target).size === n &&
      target.every((row) => distinct.has(row))) ||
    (n === training[0].length && !idsChecked && source.sort().join(';') === target.sort().join(';'))
  )
    throw Error(
      'All complete validation rows match training observations or a previous cohort. Use a distinct cohort.',
    )
}

export type ExternalValidation = ReturnType<typeof scoreCohort>['summary']

export function scoreCohort(
  training: Dataset,
  test: Dataset,
  input: Input,
  refinement?: Refinement,
  role: 'Validation' | 'Calibration' | 'Test' = 'Validation',
) {
  const { values, n, idsChecked, complete } = validationInput(training, test, input, role)
  const [y, ...x] = values
  const binary = !!input.selected[0].levels
  const outside = Array<boolean>(n).fill(false)
  const shifts = x.map((v, j) => {
    const train = input.values[j + 1],
      c = input.selected[j + 1]
    const min = Math.min(...train),
      max = Math.max(...train)
    let beyond = 0
    v.forEach((a, i) => {
      if (a < min || a > max) {
        beyond++
        outside[i] = true
      }
    })
    return {
      name: c.name,
      ...(c.levels ? { level: c.levels[1] } : {}),
      train: mean(train),
      test: mean(v),
      shift: (mean(v) - mean(train)) / sd(train),
      beyond,
    }
  })
  const count = outside.filter(Boolean).length
  const trainMean = mean(input.values[0])
  // The test outcome is never visible to fitting, term choice, centering or prediction.
  const predict = (targets: number[]) => fitPrediction(input.values, targets, binary).predictions(x)
  const targets = refinement && 'terms' in refinement ? refinement.terms.map((t) => t.target) : []
  const additive = predict([])
  const main = targets.length ? predict(targets) : additive
  const errors = (pred: number[]) => y.map((v, i) => (v - pred[i]) ** 2)
  const metric = (e: number[]) => (binary ? mean(e) : Math.sqrt(mean(e)))
  const baseline = errors(Array(n).fill(trainMean))
  const base = errors(additive)
  const losses = errors(main)
  const omitted = targets.map((t) =>
    metric(errors(targets.length === 1 ? additive : predict(targets.filter((k) => k !== t)))),
  )
  const gain = losses.map((v, i) => (targets.length ? base : baseline)[i] - v)
  const result = {
    total: test.rows.length,
    n,
    trainingTotal: training.rows.length,
    idsChecked,
    trainMean,
    observed: mean(y),
    predicted: mean(main),
    shifts,
    outside: count,
    constant: metric(baseline),
    additive: metric(base),
    score: metric(losses),
    omitted,
    gain: mean(gain),
    margin: (1.96 * sd(gain)) / Math.sqrt(n),
    ...(count >= 10 && n - count >= 10
      ? {
          ranges: {
            inside: metric(losses.filter((_, i) => !outside[i])),
            outside: metric(losses.filter((_, i) => outside[i])),
          },
        }
      : {}),
  }
  const all = [
    ...Object.values(result),
    ...omitted,
    ...shifts.flatMap((s) => Object.values(s)),
    ...Object.values(result.ranges ?? {}),
  ]
  if (all.some((v) => typeof v === 'number' && !(Math.abs(v) <= 1e100)))
    throw Error('Unstable validation calculation. Check units and measurement scales.')
  return { summary: result, main, values, outside, complete }
}

export function validationNotes(v: ExternalValidation, input: Input, refinement?: Refinement) {
  const [outcome, primary, ...adjust] = input.selected
  const binary = !!outcome.levels
  const metric = binary ? 'Brier score' : 'RMSE'
  const joint = v.omitted.length > 0
  const model = joint ? 'Joint model' : 'Additive model'
  const ref = joint ? 'additive model' : 'training mean'
  const low = v.gain - v.margin,
    high = v.gain + v.margin
  const strongest = v.shifts.reduce((a, b) => (Math.abs(a.shift) >= Math.abs(b.shift) ? a : b))
  const internal =
    refinement && 'terms' in refinement && 'folds' in refinement.validation
      ? validationScores(refinement.validation.folds, binary)
      : undefined
  const error = binary ? v.score : v.score ** 2
  const bias = v.predicted - v.observed
  const offsetShare = error ? Math.min(1, bias ** 2 / error) : 0
  const undelivered = internal?.base.improved && v.score >= v.additive
  const lost =
    internal?.omitted.flatMap((s, i) =>
      s.improved && v.omitted[i] <= v.score && refinement && 'terms' in refinement
        ? [patternName(refinement.terms[i].target, adjust)]
        : [],
    ) ?? []
  return [
    'Results',
    (undelivered ? 'The internal predictive gain did not replicate. ' : '') +
      model +
      ' · external ' +
      metric +
      ' ' +
      fmt(v.score) +
      ' vs ' +
      fmt(joint ? v.additive : v.constant) +
      ' for the ' +
      ref +
      '. Lower is better.',
    (v.gain < 0 ? 'Mean squared error increased by ' : 'Mean squared error reduction ') +
      fmt(Math.abs(v.gain)) +
      ' (approximate paired 95% interval ' +
      fmt(v.gain < 0 ? -high : low) +
      ' to ' +
      fmt(v.gain < 0 ? -low : high) +
      '). ' +
      (low > 0
        ? 'Lower error in this cohort.'
        : high < 0
          ? 'Higher error in this cohort.'
          : 'The comparison is inconclusive.') +
      (v.score >= v.constant ? ' The model did not beat a constant prediction from training.' : ''),
    ...(internal
      ? [
          'Internal five-fold ' +
            metric +
            ' · additive ' +
            fmt(internal.base.reference) +
            ', joint ' +
            fmt(internal.joint) +
            '. The full training fits were then scored on the separate cohort.',
        ]
      : []),
    ...(error
      ? [
          'On average, predictions ' +
            (bias > 0
              ? 'exceeded observations by '
              : bias < 0
                ? 'fell below observations by '
                : 'matched observations with a difference of ') +
            fmt(Math.abs(bias)) +
            '. This offset accounts for ' +
            fmt(100 * offsetShare) +
            '% of squared error.' +
            (offsetShare >= 0.5
              ? ' Check baseline outcome differences and systematic measurement offsets before revising predictors.'
              : ' Most error reflects variation around the average difference.'),
        ]
      : []),
    'Competing explanations',
    'Largest predictor shift · ' +
      strongest.name +
      ' (' +
      fmt(strongest.shift) +
      ' training SD). ' +
      v.outside +
      ' of ' +
      v.n +
      ' rows fall outside at least one training range.' +
      (v.ranges
        ? ' ' +
          metric +
          ' inside ' +
          fmt(v.ranges.inside) +
          ' vs outside ' +
          fmt(v.ranges.outside) +
          '.'
        : ''),
    (binary ? 'Event rate for ' + outcome.levels![1] : 'Mean outcome') +
      ' · training ' +
      fmt(v.trainMean) +
      ', validation ' +
      fmt(v.observed) +
      ', predicted ' +
      fmt(v.predicted) +
      '. Check outcome definitions and case mix.',
    ...(input.n !== v.trainingTotal || v.n !== v.total
      ? [
          'Excluded for missing values · ' +
            fmt(100 * (1 - input.n / v.trainingTotal)) +
            '% in training vs ' +
            fmt(100 * (1 - v.n / v.total)) +
            '% in validation. Check whether exclusions changed the populations compared.',
        ]
      : []),
    ...(lost.length
      ? [
          'Terms that reduced internal error but failed to reduce external error when compared with omission · ' +
            lost.join(', ') +
            '.',
        ]
      : []),
    ...(refinement && !joint
      ? ['Joint fit unavailable. Only the additive model was evaluated.']
      : []),
    'Methods',
    outcome.name +
      ' on ' +
      primary.name +
      (adjust.length ? ' adjusted for ' + adjust.map((c) => c.name).join(', ') : '') +
      '. Complete cases · training ' +
      input.n +
      '/' +
      v.trainingTotal +
      ', validation ' +
      v.n +
      '/' +
      v.total +
      '.',
    'Training coefficients, coding and centering were frozen. The normal interval covers validation sampling only. Small samples or extreme errors can make it unreliable. These diagnostics cannot establish a cause or confirm an effect.',
    (v.idsChecked ? 'No overlap detected in shared ID fields.' : 'No common ID field checked.') +
      ' Independence and comparable measurements rely on researcher confirmation. Use fresh observations after any model changes.',
  ]
}
