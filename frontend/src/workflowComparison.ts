import { workflowFields, type Alias } from './workflowColumns.ts'
import { index } from './dataPlans.ts'
import { sum } from './descriptive.ts'
import type { Dataset } from './dataset.ts'
import { isSample, snapshot } from './resultSummary.ts'
import {
  groupCodeNote,
  runWorkflow,
  type WorkflowPlan,
  type WorkflowResults,
} from './tableWorkflow.ts'
import { sharedObservations } from './workflowSensitivity.ts'

export type ComparisonPlan = {
  investigation?: 'auto' | 'browser' | 'verify' | 'unavailable'
  first: WorkflowPlan
  second: WorkflowPlan
  external: string
  standardize?: 'pooled'
}

export function asksToCompareWorkflows(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?(?:now )?(?:compare (?:these|those|the|both|my)(?: (?:last |previous )?two)? (?:workflows|results|runs|cohorts|datasets|analyses)(?: side by side)?|how (?:do|did) (?:these|the|both)(?: two)? (?:workflows|results|runs|cohorts) (?:compare|differ))[?.!]?$/i.test(
    text.trim().replace(/\s+/g, ' '),
  )
}

function checkFields(a: Dataset, b: Dataset, plan: ComparisonPlan, aliases: Alias[]) {
  const left = workflowFields(a, plan.first, aliases, 'A'),
    right = workflowFields(b, plan.second, aliases, 'B')
  const { first, second } = plan
  const mismatch = () =>
    Error(
      'Compare workflows with the same steps, column names, types and units in the same step order.',
    )
  if (first.steps.length !== second.steps.length) throw mismatch()
  first.steps.forEach((s, i) => {
    const t = second.steps[i]
    if (
      s.operation !== t.operation ||
      s.operation === 'followup' ||
      s.missing !== 'common' ||
      t.missing !== 'common' ||
      s.unit ||
      t.unit ||
      s.yUnit ||
      t.yUnit
    )
      throw mismatch()
    for (const key of ['x', 'y'] as const) {
      const x = s[key],
        y = t[key]
      if (!x && !y) continue
      if (!x || !y) throw mismatch()
      const f = left[index(x)],
        g = right[index(y)]
      if (!f || !g || f.label !== g.label || f.kind !== g.kind) throw mismatch()
    }
  })
}

type Report = WorkflowResults[number]['report']
const fmt = (v: number | null) => (v === null ? 'unavailable' : String(+v.toPrecision(5)))
function difference(a: number | null, b: number | null) {
  return a === null || b === null ? null : b - a
}

function pair(a: number | null, b: number | null, correlation = false) {
  const change = difference(a, b)
  const sign =
    correlation &&
    a !== null &&
    b !== null &&
    Math.min(Math.abs(a), Math.abs(b)) > 1e-12 &&
    a * b < 0
  return (
    fmt(a) +
    ' → ' +
    fmt(b) +
    (change === null ? '' : ' (Δ ' + fmt(change) + ')') +
    (sign ? ' · opposite signs' : '')
  )
}
function categories(r: Report) {
  const values = new Map<string | null, { n: number; value: number | null }>()
  if ('groups' in r) {
    for (const g of r.groups)
      values.set(g.value, { n: g.observed, value: g.statistics?.mean ?? null })
  } else if ('distribution' in r) {
    for (const d of r.distribution) {
      if (d.kind !== 'category') continue
      values.set(d.value, { n: d.count, value: (100 * d.count) / r.observed })
    }
    if ([...values.values()].reduce((n, c) => n + c.n, 0) !== r.observed)
      throw Error('Some categories are combined. Use a column with fewer distinct labels.')
  }
  return values
}
function metrics(r: Report): Map<string | null, number | null> {
  if ('pearson' in r)
    return new Map([
      ['pearson', r.pearson],
      ['spearman', r.spearman],
    ])
  if ('statistics' in r && r.statistics)
    return new Map([
      ['mean', r.statistics.mean],
      ['median', r.statistics.median],
    ])
  return new Map([...categories(r)].map(([label, c]) => [label, c.value]))
}

// Match by the actual category label, including null for missing groups. No
// difference is available when either file lacks the estimate or category.
export function workflowDifferences(a: WorkflowResults, b: WorkflowResults) {
  return a.map(({ report }, i) => {
    const left = metrics(report),
      right = metrics(b[i].report)
    return [...new Set([...left.keys(), ...right.keys()])].map((label) => ({
      metric_or_label: label,
      b_minus_a: difference(left.get(label) ?? null, right.get(label) ?? null),
    }))
  })
}

// Separate restriction to measured, shared groups from the effect of
// reweighting. A label with no observed outcomes cannot contribute a mean.
function standardize(a: Report, b: Report) {
  if (!('groups' in a) || !('groups' in b)) return null
  const cells = a.groups.flatMap((g) => {
    const other = b.groups.find((h) => h.value === g.value)
    if (g.value === null || !g.statistics || !other?.statistics) return []
    return [
      {
        label: g.value,
        nA: g.observed,
        nB: other.observed,
        left: g.statistics.mean,
        right: other.statistics.mean,
      },
    ]
  })
  const nA = cells.reduce((n, c) => n + c.nA, 0)
  const nB = cells.reduce((n, c) => n + c.nB, 0)
  function contrast(pooled: boolean) {
    const left =
      sum(cells.map((c) => c.left * (pooled ? c.nA + c.nB : c.nA))) / (pooled ? nA + nB : nA)
    const right =
      sum(cells.map((c) => c.right * (pooled ? c.nA + c.nB : c.nB))) / (pooled ? nA + nB : nB)
    return { leftMean: left, rightMean: right, b_minus_a: right - left }
  }
  return {
    nA,
    nB,
    excludedA: a.observed - nA,
    excludedB: b.observed - nB,
    weights: cells.map(({ label, nA, nB }) => ({ label, nA, nB })),
    observed: cells.length ? contrast(false) : null,
    pooled: cells.length >= 2 ? contrast(true) : null,
  }
}

function mixNotes(mix: ReturnType<typeof standardize>) {
  if (!mix) return []
  const { observed, pooled, nA, nB, excludedA, excludedB, weights } = mix
  if (!observed)
    return ['No named group has measured values in both files. A common mix cannot be estimated.']
  const lines = [
    'Shared groups · A ' +
      nA +
      ', B ' +
      nB +
      ' measured' +
      (excludedA || excludedB
        ? ' · excluded ' +
          excludedA +
          ' and ' +
          excludedB +
          ' without a measured group in both files'
        : '') +
      ' · means ' +
      pair(observed.leftMean, observed.rightMean),
  ]
  if (!pooled)
    lines.push(
      'Only one named group has values in both files. A change in group mix cannot be assessed.',
    )
  else {
    lines.push(
      'Same group mix (pooled observed counts) · ' + pair(pooled.leftMean, pooled.rightMean),
    )
    const scale = Math.max(
      ...[pooled, observed].flatMap((x) => [Math.abs(x.leftMean), Math.abs(x.rightMean)]),
    )
    if (
      observed.b_minus_a * pooled.b_minus_a < 0 &&
      Math.min(Math.abs(observed.b_minus_a), Math.abs(pooled.b_minus_a)) > scale * 1e-12
    )
      lines.push(
        'Among the shared groups, the difference between files reverses direction after reweighting. Interpret the overall comparison with care.',
      )
    if (weights.some((w) => Math.min(w.nA, w.nB) < 5))
      lines.push(
        'At least one shared group has fewer than five measurements in a file. Its mean can be unstable.',
      )
  }
  return lines
}

function findings(a: Report, b: Report) {
  const name = a.column.name
  if ('pearson' in a && 'pearson' in b)
    return [
      name + ' versus ' + a.yColumn.name,
      'Pearson r ' + pair(a.pearson, b.pearson, true),
      'Spearman ρ ' + pair(a.spearman, b.spearman, true),
      ...(Math.min(a.observed, b.observed) <= 2
        ? ['Too few pairs to interpret a correlation.']
        : []),
    ]
  if ('statistics' in a && a.statistics && 'statistics' in b && b.statistics)
    return [
      name,
      'Mean ' + pair(a.statistics.mean, b.statistics.mean),
      'Median ' + pair(a.statistics.median, b.statistics.median),
    ]
  const left = categories(a),
    right = categories(b)
  const grouped = 'groups' in a
  const title = grouped
    ? name + ' by ' + a.groupBy.name + ' · means'
    : name + ' · observed shares (%) · Δ in percentage points'
  const lines = [title]
  if (
    grouped &&
    [...left.keys(), ...right.keys()].some((label) => !left.has(label) || !right.has(label))
  )
    lines.push(
      'The group mix differs. Overall means can differ even if the means within shared groups are similar.',
    )
  for (const label of new Set([...left.keys(), ...right.keys()])) {
    const l = left.get(label),
      r = right.get(label)
    const value =
      !l || !r
        ? !l
          ? 'absent → ' + fmt(r!.value)
          : fmt(l.value) + ' → absent'
        : pair(l.value, r.value)
    lines.push(
      (label === null ? 'Missing label' : JSON.stringify(label)) +
        ' (n = ' +
        (l?.n ?? '–') +
        ' → ' +
        (r?.n ?? '–') +
        ') · ' +
        value,
    )
  }
  return lines
}

// The decision uses observations available to the browser. The model never
// receives estimates, category values, file paths or access to the worker.
export function projectCheck(
  report: {
    first: Report[]
    second: Report[]
    sizes: number[]
    composition?: ReturnType<typeof standardize>[]
  },
  policy: NonNullable<ComparisonPlan['investigation']>,
) {
  const a = report.first[1],
    b = report.second[1]
  const signals: string[] = []
  let conclusion: string,
    compatible = true
  const opposite = (x: number, y: number) => x * y < 0 && Math.min(Math.abs(x), Math.abs(y)) > 1e-12
  if ('pearson' in a && 'pearson' in b) {
    const x = a.pearson,
      y = b.pearson
    if (x === null || y === null || a.spearman === null || b.spearman === null)
      throw Error('Both files need variable measurements and complete pairs for a correlation.')
    const conflict = opposite(x, y)
    if (conflict) signals.push('opposite Pearson directions')
    if (opposite(a.spearman, b.spearman)) signals.push('opposite rank directions')
    if (opposite(x, a.spearman) || opposite(y, b.spearman))
      signals.push('rank and linear directions differ')
    compatible = Math.min(a.observed, b.observed) >= 12
    conclusion =
      'Pearson association · ' +
      pair(x, y, true) +
      '. Check Spearman ranks for sensitivity to scale and extreme values.'
  } else if ('groups' in a && 'groups' in b) {
    const left = categories(a),
      right = categories(b)
    const common = [...left.keys()].filter(
      (k) => k !== null && left.get(k)?.value != null && right.get(k)?.value != null,
    )
    compatible =
      common.length >= 2 &&
      common.length <= 8 &&
      common.length === left.size - Number(left.has(null)) &&
      common.length === right.size - Number(right.has(null)) &&
      common.every((k) => Math.min(left.get(k)!.n, right.get(k)!.n) >= 2)
    let flips = 0
    for (const [i, k] of common.entries())
      for (const j of common.slice(i + 1))
        if (
          opposite(
            left.get(k)!.value! - left.get(j)!.value!,
            right.get(k)!.value! - right.get(j)!.value!,
          )
        )
          flips++
    if (flips) signals.push('reversed group differences')
    const mix = report.composition?.[1]
    if (mix?.pooled && mix.observed && opposite(mix.observed.b_minus_a, mix.pooled.b_minus_a))
      signals.push('reversal after standardizing the group mix')
    conclusion =
      common.length < 2
        ? 'Too few shared groups to compare contrasts.'
        : flips +
          ' of ' +
          (common.length * (common.length - 1)) / 2 +
          ' differences between shared groups reversed direction. Compare the observed and standardized means below.'
  } else throw Error('Choose matching comparisons in both cohorts.')
  if (
    a.observed < report.sizes[0] ||
    b.observed < report.sizes[1] ||
    ('groups' in a && 'groups' in b && (categories(a).has(null) || categories(b).has(null)))
  )
    signals.push('incomplete observations')
  if (report.sizes.some((n) => n >= 1000)) signals.push('a cohort with at least 1,000 rows')
  const review = compatible && (policy === 'verify' || (policy === 'auto' && !!signals.length))
  const choice =
    policy === 'browser'
      ? 'Browser analysis requested.'
      : !compatible
        ? 'The project check needs matching groups with at least two observations each or at least 12 complete pairs and five distinct predictor values per curve.'
        : review
          ? 'Recommended next step · verify both cohorts with isolated R and Python. A project run requires separate approval.'
          : policy === 'unavailable'
            ? 'Shared verification is unavailable here.'
            : 'Browser comparison sufficient for this descriptive screen.'
  return {
    review,
    notes: [
      conclusion,
      ...(signals.length ? ['Screening flagged ' + signals.join(', ') + '.'] : []),
      choice,
    ],
  }
}

export function compareWorkflows(
  a: Dataset,
  plan: ComparisonPlan,
  b?: Dataset,
  aliases: Alias[] = [],
) {
  if (!b || !a.sha256 || b.sha256 !== plan.external || a.sha256 === b.sha256)
    throw Error('Use two different library datasets with the original file fingerprints.')
  checkFields(a, b, plan, aliases)
  const first = runWorkflow(a, plan.first),
    second = runWorkflow(b, plan.second)
  const shared = [sharedObservations(a, first).length, sharedObservations(b, second).length]
  const sizes = [a.rows.length, b.rows.length]
  // Older comparisons retain their original report and fingerprint.
  const composition =
    plan.standardize === 'pooled'
      ? first.map(({ report }, i) => standardize(report, second[i].report))
      : undefined
  const rows = first.flatMap(({ report }, i) =>
    [report, second[i].report].map((r, j) => ({
      label: 'Step ' + (i + 1) + ' · ' + (j ? 'B' : 'A'),
      value: (100 * r.observed) / sizes[j],
    })),
  )
  const report = {
    sizes,
    shared,
    ...(composition ? { composition } : {}),
    first: first.map((r) => r.report),
    second: second.map((r) => r.report),
  }
  const notes = [
    ...(plan.investigation ? projectCheck(report, plan.investigation).notes : []),
    'A → B in file or workflow order. Δ = B minus A. Each estimate uses its available observations.',
    'Rows used in every step · A ' +
      shared[0] +
      '/' +
      sizes[0] +
      ' · B ' +
      shared[1] +
      '/' +
      sizes[1] +
      '.',
    ...(composition ? groupCodeNote([...first, ...second]) : []),
    'Check units, coding, population and participant overlap. These descriptive differences do not establish replication or a treatment effect.',
  ]
  first.forEach(({ report }, i) => {
    const other = second[i].report
    const [name, ...details] = findings(report, other)
    notes.push(
      '',
      'Step ' + (i + 1) + ' · ' + name + ' · observed ' + report.observed + ' → ' + other.observed,
      ...details,
      ...mixNotes(composition?.[i] ?? null),
    )
  })
  return {
    first,
    second,
    report,
    snapshot: snapshot(
      'Workflow comparison',
      'Observed rows per step (%)',
      rows,
      notes,
      isSample(a) || isSample(b),
    ),
    figure: undefined,
  }
}
