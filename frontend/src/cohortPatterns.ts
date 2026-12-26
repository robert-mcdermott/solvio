import type { Dataset } from './dataset.ts'
import type { regressionInput } from './regressionPlan.ts'
import { isMissing, sum } from './descriptive.ts'
import { checkFit } from './checkFit.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { critical95 } from './studyAnalysis.ts'
import { poolFits } from './pooledRegression.ts'

type Input = ReturnType<typeof regressionInput>
type Estimate = { n: number; estimate: number; lower: number; upper: number; se: number }
const fmt = (x: number) => String(+x.toPrecision(4))
const describe = (m: Estimate) => fmt(m.estimate) + ' [' + fmt(m.lower) + ', ' + fmt(m.upper) + ']'
const center = (v: number[]) => {
  const mean = sum(v) / v.length
  return v.map((x) => x - mean)
}
// Checks are [term, rows, point, lower, upper]. 0 = additive, 1 = exposure
// squared, 2..5 = exposure by adjustment column, 6 = imputed additive.
function row(term: number, m: Estimate) {
  return [term, m.n, m.estimate, m.lower, m.upper]
}

export function expanded(input: Input, term: number, binary: boolean): Estimate {
  const { values, n } = input
  const [y, ...xs] = values
  if (
    n < Math.max(20, 5 * (values.length + 1)) ||
    (binary && Math.min(sum(y), n - sum(y)) < 5 * values.length)
  )
    throw Error('too few observations or events')
  if (term === 1 && new Set(xs[0]).size < 5) throw Error('too few distinct exposures')
  const x = center(xs[0]),
    z = center(values[term])
  const predictors = [x.map((v, i) => v * z[i]), ...xs]
  const model = binary ? logisticModel(y, predictors, true) : linearModel(y, predictors)
  checkFit(y, predictors, model.terms, model)
  const t = model.terms[0]
  const { estimate, lower, upper } = 'hc3' in t ? t.hc3 : t
  const se = 'hc3' in t ? (upper - lower) / (2 * critical95(n - predictors.length - 1)) : t.se
  if (!(
    se > 0 && [estimate, lower, upper, se].every((x) => Number.isFinite(x) && Math.abs(x) <= 1e100)
  ))
    throw Error('unstable interval')
  return { estimate, lower, upper, se, n }
}

export function impute(table: Dataset, input: Input, binary: boolean, seed: number, base: Estimate) {
  const rows = table.rows.filter((r) =>
    input.selected.slice(0, 2).every((c) => !isMissing(r[c.index], 'common')),
  )
  if (rows.length === input.n)
    return { fit: base, note: 'No missing adjustments among eligible pairs.' }
  try {
    const result = poolFits({ ...table, rows }, input, binary ? 1 : undefined, seed)
    const { within, between } = result.pool.terms[0]
    const se = Math.sqrt(within + 1.05 * between)
    const fit = { ...result.intervals[0], n: result.n, se }
    const outside = sum(result.pool.terms.map((t) => t.outside))
    return {
      fit,
      note:
        describe(fit) +
        ' (n=' +
        fit.n +
        '). ' +
        (outside ? outside + ' donor targets outside observed support. Check extrapolation.' : ''),
    }
  } catch (e) {
    return {
      fit: null,
      note: 'Withheld. ' + (e instanceof Error ? e.message : 'Check missingness.'),
    }
  }
}

export function investigatePatterns(
  a: Dataset,
  b: Dataset,
  left: Input,
  right: Input,
  binary: boolean,
  A: Estimate,
  B: Estimate,
) {
  const checks = [[row(0, A)], [row(0, B)]]
  const notes = ['Interactions and curvature']
  if (left.selected[1].levels) notes.push('A two-level exposure has no separate quadratic effect.')
  const ids = left.selected.map((_, i) => i).slice(left.selected[1].levels ? 2 : 1)
  // Two-sided Bonferroni critical values for the whole planned family, even
  // if some fits are inestimable. Never choose the smallest p-value.
  const z = [0, 1.959964, 2.241403, 2.39398, 2.497706, 2.57583][ids.length]
  const scale = binary ? Math.log : (v: number) => v
  const show = binary ? Math.exp : (v: number) => v
  function contrast(m: Estimate, n: Estimate, critical: number) {
    const delta = scale(n.estimate) - scale(m.estimate)
    const width = critical * Math.hypot(m.se, n.se)
    return {
      detail:
        fmt(show(delta)) + ' [' + fmt(show(delta - width)) + ', ' + fmt(show(delta + width)) + ']',
      signal: Math.abs(delta) > width,
    }
  }
  const signals: string[] = []
  for (const term of ids) {
    const label = term === 1 ? 'Exposure²' : 'Exposure × ' + left.selected[term].name
    try {
      const first = expanded(left, term, binary),
        second = expanded(right, term, binary)
      const difference = contrast(first, second, z)
      checks[0].push(row(term, first))
      checks[1].push(row(term, second))
      notes.push(
        label +
          ' · A ' +
          describe(first) +
          ' · B ' +
          describe(second) +
          ' · contrast ' +
          difference.detail,
      )
      if (difference.signal) signals.push(label)
    } catch {
      notes.push(
        label +
          ' · withheld in both cohorts. Check sample size, event counts, variation and collinearity.',
      )
    }
  }
  const tested = checks[0].length - 1
  notes.push(
    tested
      ? signals.length
        ? 'Exploratory population differences to follow up · ' + signals.join(', ') + '.'
        : 'No clear population difference in the ' +
          tested +
          ' estimable pattern contrasts. Similar effects remain unproven.'
      : 'No paired pattern was estimable.',
  )
  notes.push(
    'Each model adds one centered product to the complete-row model. ' +
      (binary
        ? 'Odds ratios for added terms. Compare B/A on the log scale.'
        : 'Coefficients for added terms. Compare B − A.') +
      ' Cohort intervals are pointwise 95%. Approximate 95% contrast intervals use Bonferroni correction for ' +
      ids.length +
      ' planned comparisons. The additive model remains primary.',
  )
  notes.push('Multiple imputation')
  const m = impute(a, left, binary, 2417, A),
    n = impute(b, right, binary, 9767, B)
  notes.push('A · ' + m.note, 'B · ' + n.note)
  if (m.fit && m.fit !== A) checks[0].push(row(6, m.fit))
  if (n.fit && n.fit !== B) checks[1].push(row(6, n.fit))
  if (checks.some((set) => set.at(-1)![0] === 6)) {
    if (m.fit && n.fit) {
      const pooled = contrast(m.fit, n.fit, 1.959964)
      const complete = contrast(A, B, 1.959964)
      const before = scale(B.estimate) - scale(A.estimate)
      const after = scale(n.fit.estimate) - scale(m.fit.estimate)
      const movement =
        before * after < 0
          ? 'The gap reversed direction.'
          : Math.abs(Math.abs(after) - Math.abs(before)) < 1e-9
            ? 'The gap stayed similar.'
            : Math.abs(after) < Math.abs(before)
              ? 'The gap narrowed.'
              : 'The gap widened.'
      const uncertain = pooled.signal
        ? 'The approximate 95% interval excludes the null.'
        : 'The approximate 95% interval includes the null.'
      notes.push(
        'Sensitivity contrast ' +
          pooled.detail +
          '. ' +
          movement +
          ' ' +
          uncertain +
          (pooled.signal !== complete.signal
            ? ' Inference is sensitive to the missing-data strategy.'
            : ''),
      )
    } else notes.push('No pooled cross-cohort comparison because one fit was withheld.')
    notes.push(
      'Additive models only. Twenty predictive mean matching draws with five donors for nested continuous adjustment gaps, assuming missing at random. Observed outcomes and exposures only. Rubin pooling with model-based variances and small-sample t intervals. Cohorts without gaps retain their original fit. The contrast uses independent normal errors.',
    )
  }
  return { checks, notes }
}
