import type { Probes, Assessment } from './splineExplanations.ts'
import { investigateTransfer, type Repair } from './splineTransfer.ts'
import { investigateSpline, type SplineCurve } from './cohortSpline.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile, sum, statistics } from './descriptive.ts'
import { index } from './dataPlans.ts'
import { eventFor, regressionInput } from './regressionPlan.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { checkOverlap, checkCopies, validationInput } from './externalValidation.ts'
import { checkFit } from './checkFit.ts'
import { critical95 } from './studyAnalysis.ts'
import { investigatePatterns, expanded, impute } from './cohortPatterns.ts'
import { isSample, snapshot } from './resultSummary.ts'

export type AdjustedPlan = {
  first: string[]
  second: string[]
  external: string
  binary: boolean
  automatic: boolean
  checks?: number[][][]
  spline?: SplineCurve | 'unavailable'
  reused?: true
  repair?: Repair | 'withheld'
  transport?: string
  probes?: Probes
  assessment?: Assessment
}
const fmt = (x: number) => String(+x.toPrecision(4))
const normal = 1.959963984540054

function design(table: Dataset, keys: string[], binary: boolean) {
  const [outcome, exposure, ...adjust] = keys
  const event = eventFor(profile(table, 'common')[index(outcome)])
  if ((event.event !== undefined) !== binary || !adjust.length)
    throw Error('Check the outcome coding and name at least one adjustment in both files.')
  return regressionInput(table, { outcome, exposure, adjust, ...event })
}

function fit(values: number[][], binary: boolean) {
  const [y, ...xs] = values
  const m = binary ? logisticModel(y, xs) : linearModel(y, xs)
  checkFit(y, xs, m.terms, m)
  const t = m.terms[0]
  const { estimate, lower, upper } = 'hc3' in t ? t.hc3 : t
  const se = 'hc3' in t ? (upper - lower) / (2 * critical95(y.length - values.length)) : t.se
  if (!(
    se > 0 && [estimate, lower, upper, se].every((x) => Number.isFinite(x) && Math.abs(x) <= 1e100)
  ))
    throw Error('Unstable interval. Check the scales and sample size.')
  return {
    estimate,
    lower,
    upper,
    se,
    n: y.length,
    sparse: binary && Math.min(sum(y), y.length - sum(y)) < 10 * xs.length,
    influential: m.cooks.filter((d) => d > 4 / y.length).length,
  }
}

function optional(values: number[][], binary: boolean) {
  try {
    return fit(values, binary)
  } catch {
    return null
  }
}

function correlate(a: number[], b: number[]) {
  const center = (x: number[]) => {
    const mean = sum(x) / x.length
    const d = x.map((v) => v - mean)
    const length = Math.sqrt(sum(d.map((v) => v * v)))
    return d.map((v) => v / length)
  }
  const x = center(a),
    y = center(b)
  return sum(x.map((v, i) => v * y[i]))
}

type Design = ReturnType<typeof design>
function analyze(input: Design, table: Dataset, binary: boolean, range: number[] | null) {
  const { selected, values } = input
  const [y, x, ...z] = values
  const adjusted = fit(values, binary)
  const crude = optional([y, x], binary)
  // Use the coding of the complete-case fit on every eligible pair. Neither
  // missing outcomes nor missing exposures are ever filled.
  const rows = table.rows.filter((row) =>
    selected.slice(0, 2).every((c) => !isMissing(row[c.index], 'common')),
  )
  const counts: number[] = []
  const filled = selected.map((c, j) => {
    const raw = rows.map((row) => {
      const value = row[c.index]
      return isMissing(value, 'common') ? null : c.levels ? c.levels.indexOf(value) : Number(value)
    })
    const measured = raw.filter((v): v is number => v !== null)
    counts.push(rows.length - measured.length)
    const value = c.levels
      ? Number(sum(measured) > measured.length / 2)
      : statistics(measured).median
    return raw.map((v) => v ?? value)
  })
  const available = rows.length === input.n ? crude : optional(filled.slice(0, 2), binary)
  const sensitivity = rows.length === input.n ? null : optional(filled, binary)
  const restricted =
    range && values.map((col) => col.filter((_, i) => x[i] >= range[0] && x[i] <= range[1]))
  const overlap =
    restricted && (restricted[0].length === input.n ? adjusted : optional(restricted, binary))
  const omitted = z.map((v, i) => ({
    exposure: correlate(v, x),
    outcome: correlate(v, y),
    fit:
      z.length === 1
        ? crude
        : optional(
            values.filter((_, j) => j !== i + 2),
            binary,
          ),
    missing: counts[i + 2],
  }))
  return {
    total: table.rows.length,
    pairs: rows.length,
    available,
    crude,
    adjusted,
    sensitivity,
    overlap,
    omitted,
  }
}

// Preflight the possible designs once. The worker selects branches from verified R
// results only. No reference estimates are passed to the execution container.
export function modelReferences(
  a: Dataset,
  b: Dataset,
  plan: AdjustedPlan,
  report: ReturnType<typeof adjustedCohorts>['report'],
) {
  const left = design(a, plan.first, plan.binary)
  const right = design(b, plan.second, plan.binary)
  for (const [i, c] of left.selected.entries()) {
    if (c.levels && c.levels[0] !== right.selected[i].levels?.[0])
      right.values[i] = right.values[i].map((x) => 1 - x)
  }
  const reference = (m: Fit | null) => (m ? [row(0, m)] : null)
  return [report.A, report.B].map((r, i) => {
    const input = i ? right : left
    const terms = plan.checks![i].map((v) => v[0])
    const interactions = terms.filter((t) => t > 1 && t < 6)
    return {
      crude: reference(r.crude),
      available: r.pairs > r.adjusted.n ? reference(r.available) : null,
      omissions: r.omitted.map((o) => reference(o.fit)),
      joint: terms.includes(1) ? joint(input, interactions,plan.binary) : null,
    }
  })
}

type Fit = ReturnType<typeof fit>
const interval = (m: Fit | null) =>
  m ? fmt(m.estimate) + ' [' + fmt(m.lower) + ', ' + fmt(m.upper) + ']' : 'withheld'
const point = (m: Fit | null) => (m ? fmt(m.estimate) : 'withheld')
function shift(a: number[], b: number[]) {
  const u = statistics(a),
    v = statistics(b)
  const sd = Math.hypot(u.sampleSD!, v.sampleSD!) / Math.SQRT2
  return sd ? (v.mean - u.mean) / sd : 0
}

export function adjustedCohorts(
  a: Dataset,
  plan: AdjustedPlan,
  b?: Dataset,
  test?: Dataset,
  screen = false,
) {
  if (!b || !a.sha256 || b.sha256 !== plan.external || a.sha256 === b.sha256)
    throw Error('Choose two distinct, unchanged datasets.')
  const idsChecked = checkOverlap(a, b)
  const { binary } = plan
  const left = design(a, plan.first, binary),
    right = design(b, plan.second, binary)
  if (left.selected.length !== right.selected.length) throw Error('Adjustment sets must match.')
  // Align binary predictors to the first file even if the rows are reordered.
  // The event is independently resolved from the conventional labels in each file.
  const names = left.selected.map((c, j) => {
    const other = right.selected[j]
    if (c.name !== other.name || !!c.levels !== !!other.levels)
      throw Error('Check field names, units and types in both files.')
    if (!c.levels) return c.name
    const levels = c.levels
    if (!other.levels?.every((v) => levels.includes(v)) || (!j && other.levels[1] !== levels[1]))
      throw Error(
        'Binary labels or event definitions differ for ' + c.name + '. Harmonize them first.',
      )
    if (other.levels[0] !== levels[0]) {
      right.values[j] = right.values[j].map((x) => 1 - x)
      other.levels = levels
    }
    return c.name + ' (' + levels[1] + ' vs ' + levels[0] + ')'
  })
  const x = left.values[1],
    u = right.values[1]
  const lo = Math.max(Math.min(...x), Math.min(...u)),
    hi = Math.min(Math.max(...x), Math.max(...u))
  const trim =
    !left.selected[1].levels &&
    (Math.min(...x) !== Math.min(...u) || Math.max(...x) !== Math.max(...u))
  const range = trim && lo < hi ? [lo, hi] : null
  const prediction =
    plan.spline && !left.selected[1].levels
      ? investigateSpline(left.values, right.values, binary, names)
      : undefined
  if (
    typeof plan.spline === 'object' &&
    (typeof prediction?.curve !== 'object' ||
      prediction.curve.x !== plan.spline.x ||
      prediction.curve.y !== plan.spline.y ||
      JSON.stringify(prediction.curve.points) !== JSON.stringify(plan.spline.points))
  )
    throw Error('The saved prediction curve does not reproduce.')
  if (
    plan.transport &&
    (!test ||
      test.sha256 !== plan.transport ||
      [a.sha256, b.sha256].includes(plan.transport) ||
      typeof plan.repair !== 'object')
  )
    throw Error('Use the unchanged independent third file with the saved correction.')
  if (test && !plan.transport) throw Error('Unexpected third file.')
  const transfer = (() => {
    if (!screen && !plan.repair) return
    if (typeof prediction?.curve !== 'object' || !('all' in prediction)) return
    const locked = typeof plan.repair === 'object' ? plan.repair : undefined
    let third
    if (test) {
      const held = validationInput(a, test, left, 'Test')
      const matches = checkOverlap(b, test)
      checkCopies(right.values, held.values, matches)
      third = {
        values: held.values,
        total: test.rows.length,
        ids: idsChecked && matches && held.idsChecked,
      }
    }
    return investigateTransfer(
      left,
      right,
      [a.rows.length, b.rows.length],
      binary,
      locked,
      third,
      screen || !!plan.probes,
    )
  })()
  if (plan.repair && (!transfer || (plan.repair === 'withheld') !== !transfer.repair))
    throw Error('The saved correction cannot be reproduced.')
  if (
    plan.probes &&
    (!transfer?.probes || JSON.stringify(plan.probes) !== JSON.stringify(transfer.probes))
  )
    throw Error('The saved predictions for the independent checks changed.')
  if (plan.assessment) {
    const actual = transfer?.assessment
    const values = (v: Assessment) =>
      [...v.checks, v.paired, v.reference, v.check].map((t) => (t ? [t.mean, t.low, t.high] : null))
    if (!actual || JSON.stringify(values(actual)) !== JSON.stringify(values(plan.assessment)))
      throw Error('The saved independent checks did not reproduce.')
  }
  const A = analyze(left, a, binary, range),
    B = analyze(right, b, binary, range)
  const scale = (x: number) => (binary ? Math.log(x) : x)
  const display = (x: number) => (binary ? Math.exp(x) : x)
  const gap = (m: Fit, n: Fit) => scale(n.estimate) - scale(m.estimate)
  const delta = gap(A.adjusted, B.adjusted),
    width = normal * Math.hypot(A.adjusted.se, B.adjusted.se)
  const contrast = [delta, delta - width, delta + width].map(display)
  if (contrast.some((v) => !Number.isFinite(v) || (binary && !(v > 0))))
    throw Error('Unstable contrast. Check for separation and rescale predictors.')
  const compare = (m: Fit | null, n: Fit | null) => (m && n ? fmt(display(gap(m, n))) : 'withheld')
  const shifts = left.values.slice(1).map((v, i) => shift(v, right.values[i + 1]))
  const strongest = shifts.reduce((k, v, i) => (Math.abs(v) > Math.abs(shifts[k]) ? i : k), 0)
  const omissions = A.omitted
    .flatMap(({ fit }, i) => {
      const other = B.omitted[i].fit
      return fit && other
        ? [
            {
              name: left.selected[i + 2].name,
              change: Math.abs(gap(fit, other) - delta),
            },
          ]
        : []
    })
    .sort((a, b) => b.change - a.change)
  const explain = (before: number, after: number) => {
    if (Math.abs(before - after) < 1e-9 * Math.max(1, Math.abs(before))) return 'barely changed'
    if (Math.abs(Math.abs(before) - Math.abs(after)) < 1e-9 * Math.max(1, Math.abs(before)))
      return 'reversed direction at similar magnitude'
    const movement = Math.abs(after) < Math.abs(before) ? 'narrowed' : 'widened'
    return before * after < 0 ? movement + ' and reversed direction' : movement
  }
  const crude = A.crude && B.crude ? gap(A.crude, B.crude) : null
  const filledA = A.adjusted.n === A.pairs ? A.adjusted : A.sensitivity
  const filledB = B.adjusted.n === B.pairs ? B.adjusted : B.sensitivity
  const axis = binary ? 'Odds ratio' : 'Linear slope'
  const title = 'Adjusted cohort comparison'
  const contrastName = binary ? 'Ratio of odds ratios (B/A)' : 'Slope difference (B − A)'
  const notes = [
    names[0] +
      ' by ' +
      names[1] +
      ' · ' +
      (plan.automatic ? 'Exploratory baseline candidates' : 'Named adjustments') +
      ' · ' +
      names.slice(2).join(', '),
    (scale(A.adjusted.estimate) * scale(B.adjusted.estimate) < 0
      ? 'Adjusted estimates point in opposite directions. '
      : '') +
      contrastName +
      ' · ' +
      fmt(contrast[0]) +
      ' (approximate 95% CI ' +
      fmt(contrast[1]) +
      ' to ' +
      fmt(contrast[2]) +
      '). ' +
      (Math.abs(delta) <= width
        ? 'The interval includes the null. The data leave a population difference unresolved.'
        : 'The interval excludes the null under the independent-cohort assumptions.'),
    'Results',
    ...[A, B].map(
      (r, i) =>
        (i ? 'B' : 'A') +
        ' · ' +
        r.adjusted.n +
        ' complete of ' +
        r.pairs +
        ' pairs (' +
        r.total +
        ' rows). Adjusted ' +
        interval(r.adjusted) +
        '. Cook’s distance > 4/n for ' +
        r.adjusted.influential +
        ' rows.' +
        (r.adjusted.sparse ? ' Sparse outcome class. Interpret cautiously.' : ''),
    ),
    'Cross-cohort contrast · crude on available pairs ' +
      compare(A.available, B.available) +
      ' → crude on complete rows ' +
      compare(A.crude, B.crude) +
      ' → adjusted on those rows ' +
      fmt(contrast[0]) +
      '.',
    (crude !== null && A.available && B.available
      ? 'After row selection the gap ' +
        explain(gap(A.available, B.available), crude) +
        '. After adjustment it ' +
        explain(crude, delta) +
        '. '
      : '') +
      (binary
        ? 'Gap sizes use log odds ratios. Adjustment can change odds ratios even without confounding.'
        : ''),
    'Population differences',
    'Largest absolute standardized mean difference on complete rows · ' +
      names[strongest + 1] +
      ' (B − A) ' +
      fmt(shifts[strongest]) +
      '.',
    ...(trim
      ? [
          range
            ? 'Refit within shared exposure range ' +
              fmt(lo) +
              ' to ' +
              fmt(hi) +
              ' · A ' +
              point(A.overlap) +
              ' (n=' +
              (A.overlap?.n ?? '–') +
              '), B ' +
              point(B.overlap) +
              ' (n=' +
              (B.overlap?.n ?? '–') +
              '). Contrast ' +
              compare(A.overlap, B.overlap) +
              (A.overlap && B.overlap
                ? '. The gap ' + explain(delta, gap(A.overlap, B.overlap)) + '.'
                : '.')
            : 'No shared exposure interval. Direct slope comparisons may extrapolate.',
        ]
      : []),
    'Potential confounding',
    ...(omissions.length > 1 &&
    omissions[0].change > 1e-8 &&
    omissions[0].change > omissions[1].change + 1e-8
      ? ['Of the estimable omissions, removing ' + omissions[0].name + ' moved the contrast most.']
      : []),
    'Each row shows correlations with exposure and outcome, missing counts among available pairs, and the estimate after omitting that adjustment on the same complete rows.',
    ...A.omitted.map((v, i) => {
      const w = B.omitted[i]
      const detail = (t: typeof v) =>
        'r ' +
        fmt(t.exposure) +
        ' / ' +
        fmt(t.outcome) +
        ', missing ' +
        t.missing +
        ', estimate ' +
        point(t.fit)
      return (
        left.selected[i + 2].name +
        ' · A ' +
        detail(v) +
        ' · B ' +
        detail(w) +
        ' · contrast ' +
        compare(v.fit, w.fit)
      )
    }),
    'Sensitivity',
    ...[A, B].map(
      (r, i) =>
        (i ? 'B' : 'A') +
        ' · ' +
        (r.pairs === r.adjusted.n
          ? 'No additional pairs lost to missing adjustments.'
          : r.pairs -
            r.adjusted.n +
            ' pairs lost to missing adjustments. Median/mode fill estimate ' +
            point(r.sensitivity) +
            (r.sensitivity &&
            Math.sign(scale(r.sensitivity.estimate)) !== Math.sign(scale(r.adjusted.estimate))
              ? ' · direction changed.'
              : '.')),
    ),
    ...(A.pairs > A.adjusted.n || B.pairs > B.adjusted.n
      ? [
          filledA && filledB
            ? 'With missing adjustments filled, the gap ' +
              explain(delta, gap(filledA, filledB)) +
              ' (contrast ' +
              compare(filledA, filledB) +
              ').'
            : 'Fill contrast withheld.',
        ]
      : []),
    'Methods',
    (idsChecked ? 'No overlap detected in matching ID columns.' : 'No matching IDs checked.') +
      ' Confirm that participants are independent across cohorts.',
    'Separate ' +
      (binary
        ? 'logistic fits with Wald intervals'
        : 'linear fits with HC3 standard errors and t intervals') +
      '. The contrast uses independent standard errors and a normal approximation' +
      (binary ? ' on the log scale' : '') +
      '. Single fill is exploratory and ignores imputation uncertainty. Unstable secondary fits are withheld.',
    'Verify common units, coding and timing. Population shifts and coefficient changes cannot identify causes or prove confounding.',
  ]
  const models = [A.adjusted, B.adjusted, A.crude, B.crude, A.available, B.available]
  const labels = ['Adjusted', 'Crude · complete', 'Crude · available']
  const entries = models.flatMap((m, i) =>
    m
      ? [
          {
            label: (i % 2 ? 'B' : 'A') + ' · ' + labels[Math.floor(i / 2)],
            value: m.estimate,
            limits: [m.lower, m.upper],
          },
        ]
      : [],
  )
  const extension = plan.checks
    ? investigatePatterns(a, b, left, right, binary, A.adjusted, B.adjusted)
    : undefined
  if (plan.checks?.length && JSON.stringify(plan.checks) !== JSON.stringify(extension?.checks))
    throw Error('The saved model checks do not reproduce.')
  if (extension) notes.splice(notes.indexOf('Methods'), 0, ...extension.notes)
  if (prediction) {
    if (plan.reused) {
      prediction.notes[0] = 'Prediction on a reused population'
      prediction.notes[1] =
        'Exploratory only. B already appears in this chat. ' + prediction.notes[1]
    }
    notes.splice(2, 0, ...prediction.notes)
  }
  if (transfer) notes.splice(2, 0, ...transfer.notes)
  const snap = snapshot(
    title,
    axis,
    entries,
    notes,
    isSample(a) || isSample(b),
    prediction ? 12000 : extension ? 8000 : 4000,
  )
  snap.chart.bounds = entries.map((e) => e.limits)
  return {
    snapshot: snap,
    figure: undefined,
    report: {
      names,
      A,
      B,
      range,
      contrast,
      shifts,
      ...(prediction ? { prediction } : {}),
      ...(transfer ? { transfer } : {}),
      ...(extension ? { checks: extension.checks } : {}),
    },
  }
}

function row(term: number, m: { n: number; estimate: number; lower: number; upper: number }) {
  return [term, m.n, m.estimate, m.lower, m.upper]
}
function joint(input: ReturnType<typeof design>, interactions: number[], binary: boolean) {
  if (!interactions.length || input.values.length >= 6) return null
  const x = input.values[1]
  const mean = x.reduce((v, t) => v + t, 0) / x.length
  const square = x.map((v) => (v - mean) * (v - mean))
  if (square.some((v) => v > 1e12)) return null
  const values = [...input.values, square]
  try {
    return [
      row(0, fit(values, binary)),
      ...interactions.map((t) => row(t, expanded({ ...input, values }, t, binary))),
    ]
  } catch {
    return null
  }
}

export function validationReferences(
  a: Dataset,
  b: Dataset,
  c: Dataset,
  plan: AdjustedPlan,
  hypotheses: { term: number; test: string }[],
) {
  const left = design(a, plan.first, plan.binary)
  const right = design(b, plan.second, plan.binary)
  const held = validationInput(a, c, left, 'Independent')
  validationInput(b, c, right, 'Independent')
  const input = { ...left, ...held }
  const terms = [...new Set([0, ...hypotheses.map((h) => h.term)])].sort((x, y) => x - y)
  const model = terms.map((t) =>
    row(t, t ? expanded(input, t, plan.binary) : fit(held.values, plan.binary)),
  )
  const crude = hypotheses.some((h) => h.test === 'crude')
    ? [row(0, fit(held.values.slice(0, 2), plan.binary))]
    : null
  const interactions = terms.filter((t) => t > 1)
  const combined = joint(input, interactions, plan.binary)
  if (interactions.length && !combined)
    throw Error(
      'The interaction could not be checked alongside curvature. The test remains unresolved.',
    )
  return { model, crude, ...(combined ? { joint: combined } : {}) }
}

// Preflight eligible specifications in the browser. The coordinator only
// releases a new numeric projection after R verifies the preceding estimate.
export function singleReferences(table:Dataset, plan:import('./regressionPlan').RegressionPlan){
  const input=regressionInput(table, plan)
  const binary=plan.event!==undefined
  const report=analyze(input,table,binary,null)
  if (!report.crude || report.adjusted.sparse || input.n<Math.max(20,5*input.values.length))
    throw Error('Too few complete observations or events for the project follow-ups. The browser fit stays in chat.')
  const checks=[row(0,report.adjusted)]
  const interactions:number[]=[]
  for (let t=1;t<input.values.length;t++){
    try{
      const estimate=expanded(input,t,binary)
      checks.push(row(t,estimate))
      if(t>1)interactions.push(t)
    }catch{
      // Sparse and rank-deficient designs are not eligible for dispatch.
    }
  }
  const missing=report.pairs>input.n
  if(missing){
    const pooled=impute(table,input,binary,2417,report.adjusted).fit
    if(pooled)checks.push(row(6,pooled))
  }
  const reference=(m:Fit|null)=>m?[row(0,m)]:null
  return {
    checks,
    alternatives:{
      crude:reference(report.crude),
      available:missing?reference(report.available):null,
      omissions:report.omitted.map(o=>reference(o.fit)),
      joint:checks.some(r=>r[0]===1)?joint(input,interactions,binary):null,
    },
  }
}
