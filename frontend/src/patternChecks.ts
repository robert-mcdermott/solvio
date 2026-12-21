import { sum } from './descriptive.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { checkFit } from './checkFit.ts'
import { chiTail } from './survivalInference.ts'
import type { regressionInput, RegressionPlan } from './regressionPlan.ts'

type Effect = { estimate: number; lower: number; upper: number }
export type Test = Effect & { p: number; holm: number }
type Point = Effect & { at: number; count?: number; level?: string }
type Input = ReturnType<typeof regressionInput>
export const withheld = {
  binary: 'A binary predictor has no separate quadratic term.',
  variation: 'Insufficient distinct values or quartile spread.',
  sparse: 'Too few observations, events or non-events for this check.',
  overlap: 'The groups lack common support for the requested comparison.',
  unstable: 'The extended fit or its numerical check was unstable.',
}
type Reason = keyof typeof withheld
export type PatternCheck = { target: number } & (
  { reason: Reason } | { test: Test; points: Point[]; deletion?: Test }
)

export function targets(mode: NonNullable<RegressionPlan['patterns']>, count: number) {
  return [
    ...(mode === 'interactions' ? [] : [0]),
    ...(mode === 'curvature' ? [] : Array.from({ length: count }, (_, i) => i + 1)),
  ]
}

// Holm step down. Withheld hypotheses retain their slot in the planned family.
export function correct(tests: (Test | undefined)[]) {
  const sorted = tests.filter((t): t is Test => !!t).sort((a, b) => a.p - b.p)
  let previous = 0
  sorted.forEach((test, i) => {
    previous = Math.min(1, Math.max(previous, test.p * (tests.length - i)))
    test.holm = previous
  })
}

function quartiles(v: number[]) {
  const sorted = v.slice().sort((a, b) => a - b)
  return [0.25, 0.75].map((q) => {
    const pos = q * (v.length - 1),
      i = Math.floor(pos)
    return sorted[i] + (sorted[i + 1] - sorted[i]) * (pos - i)
  })
}

function sparse(y: number[], binary: boolean, min: number) {
  const events = binary ? sum(y) : 0
  return y.length < min || (binary && Math.min(events, y.length - events) < 5)
}

// Check design support before examining the added coefficient. For a categorical
// modifier, require support in both groups, including each binary exposure cell.
export function guard(
  values: number[][],
  target: number,
  input: Input,
  binary: boolean,
): Reason | undefined {
  const [y, x] = values
  const predictors = values.slice(1)
  const modifier = predictors[target]
  const binaryX = !!input.selected[1].levels
  if (!target && binaryX) return 'binary'
  if (sparse(y, binary, 30) || (binary && Math.min(sum(y), y.length - sum(y)) < 5 * values.length))
    return 'sparse'
  const grouped = !!input.selected[target + 1].levels
  if (!grouped) {
    const [a, b] = quartiles(modifier)
    if (new Set(modifier).size < 5 || !(b > a)) return 'variation'
  }
  if (target && (binaryX || grouped)) {
    const group = grouped ? modifier : x,
      other = grouped ? x : modifier
    const ranges = []
    for (const level of [0, 1]) {
      const keep = (_: number, i: number) => group[i] === level
      const v = other.filter(keep)
      if (sparse(y.filter(keep), binary, 10)) return 'sparse'
      if (binaryX && grouped) {
        for (const category of [0, 1])
          if (
            sparse(
              y.filter((_, i) => keep(_, i) && other[i] === category),
              binary,
              5,
            )
          )
            return 'sparse'
      } else if (new Set(v).size < 3) return 'variation'
      ranges.push([Math.min(...v), Math.max(...v)])
    }
    const lo = Math.max(...ranges.map((r) => r[0])),
      hi = Math.min(...ranges.map((r) => r[1]))
    if (lo >= hi) return 'overlap'
    // For a binary exposure both groups must support both reported contrasts.
    if (binaryX && !grouped && quartiles(modifier).some((v) => v < lo || v > hi)) return 'overlap'
  }
}

function effect(term: Effect, binary: boolean): Effect {
  const values = [term.estimate, term.lower, term.upper].map((v) => (binary ? Math.log(v) : v))
  if (!values.every((v) => Number.isFinite(v) && Math.abs(v) <= 1e100))
    throw Error('Unstable scale')
  return { estimate: values[0], lower: values[1], upper: values[2] }
}

export function coefficientTest(term: Effect & { se: number; p?: number }): Test {
  const added = effect(term, term.p === undefined)
  const p = term.p ?? chiTail((added.estimate / term.se) ** 2, 1)
  if (!Number.isFinite(p) || p < 0 || p > 1) throw Error('Unstable probability')
  return { ...added, p, holm: 1 }
}

// Keep all main effects. Recenter the added term to recover the primary slope
// and its full covariance-based interval at each anchor via the same model.
function evaluate(input: Input, values: number[][], target: number, binary: boolean): PatternCheck {
  const reason = guard(values, target, input, binary)
  if (reason) return { target, reason }
  const [y, ...main] = values
  const x = main[0],
    m = main[target]
  const labels = input.selected[target + 1].levels
  const anchors = labels ? [0, 1] : quartiles(m)
  const center = sum(x) / x.length
  function fit(at: number) {
    const term = x.map((v, i) => (target ? (v - center) * (m[i] - at) : (v - at) ** 2))
    const design = [...main, term]
    const model = binary ? logisticModel(y, design, true) : linearModel(y, design)
    checkFit(y, design, model.terms, model)
    const point = effect(model.terms[0], binary)
    const test = coefficientTest(model.terms[main.length])
    return {
      point: {
        ...point,
        at,
        ...(labels ? { level: labels[at], count: m.filter((v) => v === at).length } : {}),
      },
      test,
    }
  }
  try {
    const [a, b] = anchors.map(fit)
    const change = a.test.estimate * (b.point.at - a.point.at) * (target ? 1 : 2)
    if (
      Math.abs(b.point.estimate - a.point.estimate - change) >
      Math.max(1e-7, 1e-6 * Math.abs(change))
    )
      return { target, reason: 'unstable' }
    return { target, test: a.test, points: [a.point, b.point] }
  } catch {
    return { target, reason: 'unstable' }
  }
}

export function patternChecks(input: Input, plan: RegressionPlan, omit: number) {
  const binary = plan.event !== undefined
  const reduced = input.values.map((v) => v.filter((_, i) => i !== omit))
  const checks = targets(plan.patterns!, plan.adjust.length).map((target) => {
    const row = evaluate(input, input.values, target, binary)
    if ('test' in row) {
      const refit = evaluate(input, reduced, target, binary)
      if ('test' in refit) row.deletion = refit.test
    }
    return row
  })
  for (const key of ['test', 'deletion'] as const)
    correct(checks.map((c) => ('test' in c ? c[key] : undefined)))
  return checks
}

export function conclusion(row: PatternCheck) {
  if ('reason' in row) return withheld[row.reason]
  if (row.test.holm > 0.05)
    return row.test.p <= 0.05
      ? 'Meets the 0.05 threshold before correction only.'
      : 'Inconclusive after correction.'
  if (!row.deletion) return 'Signal with unresolved influence.'
  return row.deletion.holm <= 0.05 && row.deletion.estimate * row.test.estimate > 0
    ? 'Signal persists after deletion.'
    : 'Signal sensitive to deletion.'
}

export function patternName(target: number, adjust: { name: string }[]) {
  return target ? 'Interaction with ' + adjust[target - 1].name : 'Primary curvature'
}
export function patternSummary(rows: PatternCheck[], adjust: { name: string }[]) {
  const hits = rows.filter(
    (c): c is Extract<PatternCheck, { test: Test }> => 'test' in c && c.test.holm <= 0.05,
  )
  const nominal = rows.some((c) => 'test' in c && c.test.p <= 0.05 && c.test.holm > 0.05)
  const missing = rows.filter((c) => 'reason' in c).length
  const headline =
    (hits.length
      ? 'A single additive estimate may hide variation. ' +
        hits
          .map((c) => {
            const [a, b] = c.points
            const direction = b.estimate > a.estimate ? 'higher' : 'lower'
            const contrast =
              a.level !== undefined ? 'in ' + b.level + ' than in ' + a.level : 'at Q3 than at Q1'
            return (
              patternName(c.target, adjust) +
              ' · The estimated association is ' +
              direction +
              ' ' +
              contrast +
              '. ' +
              conclusion(c)
            )
          })
          .join(' ') +
        (hits.length > 1
          ? ' Separate signals may reflect the same underlying pattern. Their independent contributions remain unresolved.'
          : '')
      : missing === rows.length
        ? 'All exploratory checks were withheld. The additive assumption remains untested.'
        : 'No tested extension cleared Holm correction. This cannot establish linearity or equal effects.') +
    (nominal ? ' At least one nominal finding did not survive correction.' : '') +
    (missing && missing < rows.length
      ? ' ' + missing + (missing === 1 ? ' check withheld.' : ' checks withheld.')
      : '')
  const fmt = (v: number) => String(+v.toPrecision(4))
  const details = rows.map((c) => {
    const label = patternName(c.target, adjust)
    if ('reason' in c) return label + ' · ' + withheld[c.reason]
    const t = c.test
    return (
      label +
      ' · ' +
      fmt(t.estimate) +
      ' (' +
      fmt(t.lower) +
      ' to ' +
      fmt(t.upper) +
      '), Holm p ' +
      fmt(t.holm) +
      ' · conditional estimates ' +
      c.points
        .map((pt, i) => (pt.level ?? (i ? 'Q3' : 'Q1')) + ' = ' + fmt(pt.estimate))
        .join(', ') +
      '.'
    )
  })
  return { headline, details }
}
