import {
  diagnosticChecks,
  explanationNotes,
  type Probes,
  type Assessment,
} from './splineExplanations.ts'
import { trainSpline } from './cohortSpline.ts'
import { statistics, sum } from './descriptive.ts'
import { apply, predictor, rescale, shift } from './transport.ts'
import { validationFolds } from './modelRefinement.ts'
import { critical95 } from './studyAnalysis.ts'
import type { regressionInput } from './regressionPlan.ts'

type Input = ReturnType<typeof regressionInput>
type Model = ReturnType<typeof trainSpline>
const labels = {
  line: 'Additive model',
  blend: 'Equal blend of spline and additive predictions',
  offset: 'Spline with intercept adjustment',
  scaled: 'Spline with intercept and slope adjustment',
}
type Method = keyof typeof labels
export type Repair = { method: Method; intercept: number; slope: number; stable: boolean }
const fmt = (v: number) => String(+v.toPrecision(4))
const mean = (v: number[]) => sum(v) / v.length
const loss = (pred: number[], y: number[]) => {
  const values = pred.map((v, i) => (v - y[i]) ** 2)
  if (!values.every((v) => v <= 1e100))
    throw Error('Unstable prediction error. Check the measurement scales.')
  return values
}
function predict(model: Model, [y, x, ...z]: number[][], binary: boolean) {
  const mix = y.map((_, i) => z.map((c) => c[i]))
  const line = mix.map((r, i) => model.line([x[i], ...r]))
  const spline = mix.map((r, i) => model.spline([...model.expand(x[i]), ...r]))
  const blend = line.map((v, i) => (v + spline[i]) / 2)
  return { line, spline, blend, link: spline.map((p) => predictor(p, binary)) }
}
function supported(y: number[], binary: boolean) {
  return y.length >= 30 && (!binary || Math.min(sum(y), y.length - sum(y)) >= 10)
}

// Keep C outside the selection interface. Both fixed candidates were trained
// on A. Every calibration coefficient used to rank candidates excludes its fold.
function propose(p: ReturnType<typeof predict>, y: number[], binary: boolean) {
  const folds = validationFolds(y.length)
  const original = loss(p.spline, y)
  const base = mean(original)
  const candidates: { repair: Repair; error: number; wins: number }[] = []
  const better = (x: number, y: number) => x < y * (1 - 1e-10)
  for (const method of Object.keys(labels) as Method[]) {
    const calibrate = method === 'scaled' ? rescale : method === 'offset' ? shift : null
    const fit = calibrate ? calibrate(p.link, y, binary) : { intercept: 0, slope: 1 }
    if (!fit || Math.max(Math.abs(fit.intercept), fit.slope) > 1e100) continue
    let wins = 0,
      total = 0,
      valid = true
    for (let k = 0; k < 5; k++) {
      const rows = (v: number[], held: boolean) => v.filter((_, i) => (folds[i] === k) === held)
      const trainY = rows(y, false)
      let prediction: number[]
      if (method === 'line' || method === 'blend') prediction = rows(p[method], true)
      else {
        const c = calibrate!(rows(p.link, false), trainY, binary)
        if (!c || (binary && Math.min(sum(trainY), trainY.length - sum(trainY)) < 5)) {
          valid = false
          break
        }
        prediction = apply(c, rows(p.link, true), binary)
      }
      const error = sum(loss(prediction, rows(y, true)))
      total += error
      if (better(error, sum(rows(original, true)))) wins++
    }
    if (valid) {
      const error = total / y.length
      candidates.push({
        repair: { method, ...fit, stable: wins >= 4 && better(error, base) },
        error,
        wins,
      })
    }
  }
  const eligible = candidates.filter((c) => c.repair.stable)
  const best = (eligible.length ? eligible : candidates).reduce((a, b) =>
    better(b.error, a.error) ? b : a,
  )
  return { base, candidates, repair: best.repair }
}

function clues(a: Input, b: Input, totals: number[], p: ReturnType<typeof predict>) {
  const [y, x] = b.values
  const bias = mean(p.spline) - mean(y)
  const notes = [
    'Mean spline prediction minus observed mean in B · ' +
      fmt(bias) +
      '. A consistent offset can reflect baseline risk, measurement or case mix.',
  ]
  const gaps = a.selected.map((c, j) => ({
    name: c.name,
    a: c.missing / totals[0],
    b: b.selected[j].missing / totals[1],
  }))
  const gap = gaps.sort((l, r) => Math.abs(r.b - r.a) - Math.abs(l.b - l.a))[0]
  if (Math.abs(gap.a - gap.b) > 0.0001)
    notes.push(
      'Largest missingness gap · ' +
        gap.name +
        ' ' +
        fmt(100 * gap.a) +
        '% in A vs ' +
        fmt(100 * gap.b) +
        '% in B. Complete cases may represent different populations.',
    )
  const first = statistics(a.values[1])
  const bounds = [first.q1, first.median, first.q3]
  const bin = (v: number) => bounds.filter((c) => v > c).length
  const delta = loss(p.spline, y).map((v, i) => v - (p.line[i] - y[i]) ** 2)
  // MSE equals squared mean residual plus mean squared centered residual.
  // This descriptive split never changes the predictions used for scoring.
  const offsetGap = bias ** 2 - (mean(p.line) - mean(y)) ** 2
  const centeredGap = mean(delta) - offsetGap
  notes.push(
    'Spline − additive loss in B · ' +
      fmt(mean(delta)) +
      ' = ' +
      fmt(offsetGap) +
      ' from squared mean error + ' +
      fmt(centeredGap) +
      ' from residual variation. ' +
      (mean(delta) > 0 && centeredGap <= 0
        ? 'The spline disadvantage disappears after centering the errors. Check for a systematic offset.'
        : centeredGap > 0
          ? 'Even after removing average errors, the spline has more variable residuals.'
          : 'The spline has no excess residual variation after centering.'),
  )
  const overlap = (i: number) => x[i] >= first.min && x[i] <= first.max
  const shared = delta.filter((_, i) => overlap(i))
  const buckets = [0, 1, 2, 3].map((k) => {
    const inB = delta.filter((_, i) => overlap(i) && bin(x[i]) === k)
    return {
      weight: a.values[1].filter((v) => bin(v) === k).length / a.n,
      n: inB.length,
      gap: inB.length ? mean(inB) : 0,
    }
  })
  if (buckets.every((t) => t.n >= 5 && t.weight > 0)) {
    const raw = mean(shared),
      standardized = sum(buckets.map((t) => t.weight * t.gap))
    const worst = buckets.reduce((j, t, i) => (t.gap > buckets[j].gap ? i : j), 0)
    notes.push(
      'Within A’s exposure range (n=' +
        shared.length +
        '), weighting B to A’s exposure quartile mix changes the spline − additive loss gap from ' +
        fmt(raw) +
        ' to ' +
        fmt(standardized) +
        '. ' +
        (raw * standardized < 0
          ? 'The ranking reverses with the exposure mix. '
          : 'The ranking did not reverse. ') +
        'Largest gap in quartile ' +
        (worst + 1) +
        ' (n=' +
        buckets[worst].n +
        ', gap ' +
        fmt(buckets[worst].gap) +
        ').',
    )
  } else
    notes.push(
      'Too few observations in shared exposure bands to isolate the effect of population mix.',
    )
  const measurement: string[] = []
  for (const [j, c] of a.selected.entries()) {
    if (c.levels) continue
    const u = a.values[j],
      v = b.values[j]
    const ratio = statistics(v).sampleSD! / statistics(u).sampleSD!
    const whole = (z: number[]) => z.filter(Number.isInteger).length / z.length
    if (ratio >= 2 || ratio <= 0.5) measurement.push(c.name + ' SD ratio B/A ' + fmt(ratio))
    if (Math.abs(whole(u) - whole(v)) >= 0.25)
      measurement.push(
        c.name + ' whole values ' + fmt(100 * whole(u)) + '% → ' + fmt(100 * whole(v)) + '%',
      )
  }
  notes.push(
    (measurement.length
      ? 'Check scale or rounding · ' + measurement.join(', ') + '.'
      : 'No large spread or rounding shift flagged.') +
      ' Check units, assay and collection timing. Distribution shifts alone cannot identify a measurement change.',
  )
  return notes
}

function interval(change: number[]) {
  const s = statistics(change)
  const half = (critical95(change.length - 1) * s.sampleSD!) / Math.sqrt(change.length)
  return { mean: s.mean, low: s.mean - half, high: s.mean + half }
}
function describe(t: ReturnType<typeof interval>) {
  return fmt(t.mean) + ' [' + fmt(t.low) + ', ' + fmt(t.high) + ']'
}

function evaluate(
  model: Model,
  repair: Repair,
  a: Input,
  test: number[][],
  binary: boolean,
  total: number,
  ids: boolean,
) {
  const y = test[0]
  if (!supported(y, binary))
    throw Error('Use at least 30 complete test rows and ten observations per binary outcome class.')
  const p = predict(model, test, binary)
  const fixed =
    repair.method === 'line' || repair.method === 'blend'
      ? p[repair.method]
      : apply(repair, p.link, binary)
  const before = loss(p.spline, y),
    after = loss(fixed, y)
  const trainingMean = mean(a.values[0])
  const baseline = loss(
    y.map(() => trainingMean),
    y,
  )
  const delta = after.map((v, i) => v - before[i])
  const paired = interval(delta)
  const reference = interval(after.map((v, i) => v - baseline[i]))
  const limits = a.values.slice(1).map((c) => [Math.min(...c), Math.max(...c)])
  const inRange = y.map((_, i) =>
    limits.every(([l, h], j) => test[j + 1][i] >= l && test[j + 1][i] <= h),
  )
  const restrict = (v: number[]) => v.filter((_, i) => inRange[i])
  const inside = restrict(y)
  const check = supported(inside, binary) ? interval(restrict(delta)) : null
  const verdict =
    paired.low > 0
      ? 'The correction increased error in C. Reject the change.'
      : paired.high >= 0
        ? 'The correction did not clearly improve prediction in C.'
        : !repair.stable
          ? 'Error fell in C, but the proposal was unstable in B. Treat the gain as exploratory.'
          : !check || check.high >= 0
            ? 'Error fell in C, but improvement within the training ranges remains unresolved.'
            : reference.high >= 0
              ? 'The correction lowered error but did not clearly beat the training mean.'
              : 'The correction reduced error in C and beat the training mean. Validate again before adopting it.'
  const relative =
    mean(before) > 0 ? ' Relative change ' + fmt((100 * paired.mean) / mean(before)) + '%.' : ''
  const notes = [
    'Test in cohort C',
    verdict,
    labels[repair.method] +
      ' · ' +
      y.length +
      ' complete of ' +
      total +
      '. ' +
      (binary ? 'Brier score' : 'Mean squared error') +
      ' · original spline ' +
      fmt(mean(before)) +
      ', corrected ' +
      fmt(mean(after)) +
      '. Paired change (95% CI) ' +
      describe(paired) +
      '.' +
      relative +
      ' Judge the size of this change against the study objective.',
    'Corrected minus training-mean loss ' +
      describe(reference) +
      '. Within all A predictor ranges (n=' +
      inside.length +
      ') · change vs spline ' +
      (check ? describe(check) : 'withheld') +
      '.',
    (ids ? 'No overlapping IDs detected.' : 'Matching IDs unavailable for at least one pair.') +
      ' Confirm independent sampling and prior non-use. C never selects a model. Paired t intervals condition on the fixed fits.',
  ]
  return { paired, reference, check, notes }
}

export function investigateTransfer(
  a: Input,
  b: Input,
  totals: number[],
  binary: boolean,
  locked?: Repair,
  test?: { values: number[][]; total: number; ids: boolean },
  explain = false,
): {
  notes: string[]
  repair?: Repair
  candidates?: ReturnType<typeof propose>['candidates']
  evaluation?: ReturnType<typeof evaluate>
  probes?: Probes
  assessment?: Assessment
} {
  const model = trainSpline(a.values, binary)
  const p = predict(model, b.values, binary)
  const notes = ['Why performance changed', ...clues(a, b, totals, p)]
  if (!supported(b.values[0], binary)) {
    if (locked) throw Error('Insufficient calibration support to reproduce the proposal.')
    return { notes: [...notes, 'Correction withheld because B lacks complete rows or events.'] }
  }
  const { base, candidates, repair } = propose(p, b.values[0], binary)
  if (
    locked &&
    (locked.method !== repair.method ||
      locked.stable !== repair.stable ||
      locked.intercept !== repair.intercept ||
      locked.slope !== repair.slope)
  )
    throw Error('The selected correction changed. Reopen the original comparison.')
  const evidence = repair.stable
    ? 'Consistent improvement in B.'
    : 'Exploratory only. No alternative consistently improved on the spline in B.'
  const choice = labels[repair.method]
  const interpretation = {
    line: 'Dropping curvature helped in B. The extra bends may depend on the training population.',
    blend:
      'Reducing the influence of curvature helped in B. Check how well the exposure tails are represented.',
    offset:
      'Shifting the predictions helped in B. Check for a difference in the baseline outcome level.',
    scaled:
      'Changing the level and spread of predictions helped in B. Check calibration and measurement scales.',
  }
  notes.push(
    'Proposed correction',
    choice + '. ' + evidence + (repair.stable ? ' ' + interpretation[repair.method] : ''),
    'B · five-fold ' +
      (binary ? 'Brier score' : 'mean squared error') +
      ' vs frozen spline ' +
      fmt(base) +
      '. Prefer lower error and wins in at least four folds. B selects the change and cannot confirm it.',
    ...candidates.map(
      (c) => labels[c.repair.method] + ' · ' + fmt(c.error) + ' · ' + c.wins + '/5 folds improved.',
    ),
  )
  if (repair.method === 'offset' || repair.method === 'scaled')
    notes.push(
      'Recalibration fitted on all B after selection · intercept ' +
        fmt(repair.intercept) +
        ', slope ' +
        fmt(repair.slope) +
        (binary ? ' on log odds.' : ' on the outcome scale.'),
    )
  const evaluation = test && evaluate(model, repair, a, test.values, binary, test.total, test.ids)
  if (evaluation) notes.unshift(...evaluation.notes)
  else
    notes.push('To test the saved choice, ask “Test the correction on” followed by a fresh @file.')
  if (!explain) return { repair, candidates, evaluation, notes }
  const probes = diagnosticChecks(a.values[1], b.values, p).map((t) => t?.mean || null)
  const assessment =
    test && evaluation
      ? {
          checks: diagnosticChecks(a.values[1], test.values, predict(model, test.values, binary)),
          paired: evaluation.paired,
          reference: evaluation.reference,
          check: evaluation.check,
        }
      : undefined
  notes.push(...explanationNotes(probes, assessment))
  return { repair, candidates, evaluation, notes, probes, ...(assessment ? { assessment } : {}) }
}
