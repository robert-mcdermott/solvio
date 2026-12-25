import { statistics, sum } from './descriptive.ts'
import { twoSidedT } from './expressionStats.ts'

export type Interval = { mean: number; low: number; high: number }
export type Probes = (number | null)[]
export type Assessment = {
  checks: (Interval | null)[]
  paired: Interval
  reference: Interval
  check: Interval | null
}
const names = [
  'Calibration · mean prediction minus observation',
  'Exposure mix · excess spline loss in outer versus middle exposure bands',
  'Curve shape · excess spline loss after centering both models’ errors',
]
const mean = (x: number[]) => sum(x) / x.length
const fmt = (v: number) => String(+v.toPrecision(4))

// Always budget for three two-sided contrasts, including unavailable checks.
// For independent groups min(df) is conservative relative to Welch's df.
function contrast(x: number[], y?: number[]): Interval | null {
  if (x.length < 15 || (y && y.length < 15)) return null
  const variance = (v: number[]) => statistics(v).sampleSD! ** 2 / v.length
  const se = Math.sqrt(variance(x) + (y ? variance(y) : 0))
  if (!(se > 0 && Number.isFinite(se))) return null
  const df = Math.min(x.length, y?.length ?? Infinity) - 1
  let lo = 0,
    hi = 16
  for (let i = 0; i < 55; i++) {
    const t = (lo + hi) / 2
    if (twoSidedT(t, df) > 0.05 / 3) lo = t
    else hi = t
  }
  const value = mean(x) - (y ? mean(y) : 0)
  return { mean: value, low: value - hi * se, high: value + hi * se }
}

export function diagnosticChecks(
  training: number[],
  [y, x]: number[][],
  p: { spline: number[]; line: number[] },
) {
  const residual = (v: number[]) => v.map((r, i) => r - y[i])
  const spline = residual(p.spline),
    line = residual(p.line)
  const { q1, q3, min, max } = statistics(training)
  const edge: number[] = [],
    middle: number[] = []
  spline.forEach((r, i) => {
    const v = x[i]
    if (v < min || v > max || q1 === q3) return
    const bucket = v <= q1 || v > q3 ? edge : middle
    bucket.push(r * r - line[i] ** 2)
  })
  const s = mean(spline),
    l = mean(line)
  const centered = spline.map((r, i) => (r - s) ** 2 - (line[i] - l) ** 2)
  return [contrast(spline), contrast(edge, middle), contrast(centered)]
}

export function explanationNotes(probes: Probes, assessment?: Assessment) {
  const notes = probes.map((v, i) => {
    const label = names[i]
    if (!v) return label + ' · No directional prediction from B.'
    const expected = v > 0 ? 'positive' : 'negative'
    const plan = label + ' · B ' + fmt(v) + ' · expect ' + expected + ' in C.'
    if (!assessment) return plan
    const test = assessment.checks[i]
    if (!test) return plan + ' Unavailable in C.'
    const status =
      test.low <= 0 && test.high >= 0 ? 'Inconclusive' : test.mean * v > 0 ? 'Recurred' : 'Reversed'
    return (
      plan +
      ' ' +
      status +
      ' · C ' +
      fmt(test.mean) +
      ' [' +
      fmt(test.low) +
      ', ' +
      fmt(test.high) +
      '].'
    )
  })
  return [
    'Competing explanations',
    ...notes,
    assessment
      ? 'Approximate paired and independent-group t intervals target 95% family coverage for three checks, conditional on A and B. Repeated patterns can coexist and cannot identify a cause.'
      : 'Directions are fixed before testing C. Outer bands use A’s exposure quartiles within its range. Positive excess loss favors the additive fit.',
  ]
}

export function explanationSummary(probes: Probes, assessment?: Assessment) {
  const labels = ['Average prediction', 'Exposure range', 'Curve shape']
  return probes.map((sign, i) => {
    const label = labels[i]
    if (!sign) return label + ' · Too little evidence in B to predict a direction.'
    const check = assessment?.checks[i]
    if (assessment && !check) return label + ' · Too little information in C to test this.'
    if (check && check.low <= 0 && check.high >= 0)
      return label + ' · The interval in C includes zero. The direction remains uncertain.'
    const positive = (check?.mean ?? sign) > 0
    const prefix = !check ? 'Expected in C' : sign > 0 === positive ? 'Recurred' : 'Reversed'
    const finding = [
      positive ? 'The spline overpredicts on average.' : 'The spline underpredicts on average.',
      'The spline fares worse relative to the simpler model near the ' +
        (positive ? 'edges' : 'middle') +
        ' of the exposure range.',
      'After removing average errors, the ' +
        (positive ? 'simpler model' : 'spline') +
        ' has less variable errors.',
    ][i]
    return prefix + ' · ' + finding
  })
}
