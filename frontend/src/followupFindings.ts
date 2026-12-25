import type { Run } from './LabCompute'
import type { ExploreOutput } from './exploration'

const reasons = {
  cohort: 'the other cohort',
  omission: 'the single-observation omission',
  median: 'the median difference',
  trimmed: 'the trimmed difference',
  rank: 'the rank correlation',
  curvature: 'the quadratic fit',
}
export type Finding = {
  status: 'stable' | 'sparse' | 'planned'
  reasons?: (keyof typeof reasons)[]
  pair?: [number, number]
  contrast?: number
  conflicts?: number
  pivot?: number
}

const fmt = (x: number) => String(+x.toPrecision(4))
const direction = (x: number) => (Math.abs(x) <= 1e-12 ? 0 : Math.sign(x))
export const probability = (output: ExploreOutput) => 0.5 + output.metrics[0][0] / output.n

// Keep the estimate from the full population visible. A local slope or ordering
// answers a different question and must not silently replace the primary result.
export function revision(run: Run, index: number) {
  const step = run.plan.steps[index]
  const { finding, output } = run.results[index]
  if (!finding || step.parent !== undefined) return
  const label = (step.cohort ? 'Cohort ' + step.cohort + ' · ' : '') + step.labels.join(' by ')
  if (finding.status === 'stable')
    return {
      label,
      reason:
        'The initial checks did not trigger a rank or split-range analysis. This does not establish stability outside these data.',
    }
  const disagreements = finding.reasons!.filter((k) => k !== 'curvature').map((k) => reasons[k])
  const conflict = disagreements.length
    ? ' Direction differed from ' + disagreements.join(' and ') + '.'
    : ''
  const checks = run.plan.steps.flatMap((s, k) =>
    s.follow && !s.experiment && s.parent === index ? [run.results[k]?.output] : [],
  )
  if (finding.pair) {
    const [a, b] = finding.pair.map((i) => step.levels[i])
    const mean = output.metrics[finding.contrast!][0]
    const reason =
      a +
      ' − ' +
      b +
      ' had a mean difference of ' +
      fmt(mean) +
      '.' +
      conflict +
      (finding.conflicts! > 1
        ? ' This is one of ' + finding.conflicts + ' conflicting contrasts.'
        : '')
    if (finding.status === 'sparse')
      return {
        label,
        reason,
        verdict:
          'Pairwise ordering needs five observations per group and three distinct values overall. The question remains open.',
      }
    if (!checks[0])
      return { label, reason, pending: 'Checking pairwise ordering with pooled ranks.' }
    const p = probability(checks[0])
    const verdict =
      'Across all observed pairs, ' +
      a +
      ' exceeded ' +
      b +
      ' in ' +
      fmt(100 * p) +
      '% of comparisons counting ties as half. ' +
      (!direction(p - 0.5)
        ? 'Neither group tends to rank higher.'
        : direction(p - 0.5) !== direction(mean)
          ? 'The average and the typical ordering point in opposite directions. A larger mean does not describe most pairs.'
          : 'Pairwise ordering agrees with the original mean direction. The other discrepancies remain unresolved.')
    return { label, reason, verdict }
  }
  const m = output.metrics[0]
  const reason =
    'Overall slope ' +
    fmt(m[3]) +
    '.' +
    conflict +
    (finding.reasons!.includes('curvature')
      ? ' Quadratic leave-one-out RMSE fell from ' + fmt(m[6]) + ' to ' + fmt(m[7]) + '.'
      : '')
  if (finding.status === 'sparse')
    return {
      label,
      reason,
      verdict:
        'Too few observations or distinct values on one side of ' +
        fmt(finding.pivot!) +
        '. Local slopes remain unresolved.',
    }
  const [lower, upper] = checks
  if (!lower || !upper)
    return {
      label,
      reason,
      pending: 'Checking local slopes on each side of ' + fmt(finding.pivot!) + '.',
    }
  const a = lower.metrics[0][3],
    b = upper.metrics[0][3]
  const ranks = [lower.checks?.[2], upper.checks?.[2]]
  const mismatch = [a, b].flatMap((slope, i) =>
    ranks[i] !== undefined && direction(slope) * direction(ranks[i]!) < 0
      ? [i ? 'upper' : 'lower']
      : [],
  )
  const verdict =
    'Slope at or below ' +
    fmt(finding.pivot!) +
    ' was ' +
    fmt(a) +
    ' (n = ' +
    lower.n +
    '). Above it the slope was ' +
    fmt(b) +
    ' (n = ' +
    upper.n +
    '). ' +
    (direction(a) * direction(b) < 0
      ? 'The local slopes reverse. A single direction obscures the observed pattern.'
      : !direction(a) || !direction(b)
        ? 'At least one range has no clear slope.'
        : direction(a) !== direction(m[3])
          ? 'The local slopes do not reproduce the overall direction. Check the distribution across ranges.'
          : 'Both slopes retain the overall direction. This does not establish a constant slope.') +
    (mismatch.length
      ? ' Rank correlation points the other way in the ' +
        mismatch.join(' and ') +
        ' range' +
        (mismatch.length > 1 ? 's' : '') +
        '. Direction depends on the method. Review influential observations before interpreting the slope.'
      : '')
  return { label, reason, verdict }
}
