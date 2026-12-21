import { index, schema, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, statistics, sum } from './descriptive.ts'
import {
  contrasts,
  curveChecks,
  groupChecks,
  localExploration,
  type ExploreFigure,
  type ExploreSeries,
} from './exploration.ts'
import type { InquiryPlan } from './exploratoryGoal.ts'
import { snapshot } from './resultSummary.ts'

const fmt = (x: number) => String(+x.toPrecision(5))
function aggregate(p: ReturnType<typeof localExploration>): ExploreSeries {
  const { method, labels, levels, expected } = p
  const { n, series, metrics } = expected
  if (
    ![...series, ...metrics].every((row) =>
      row.every((v) => Number.isFinite(v) && Math.abs(v) <= 1e100),
    )
  )
    throw Error('Unstable estimates. Check the scale and coding of the measurements.')
  return { kind: 'exploration', method, labels, levels, n, series, metrics }
}

export function inquiryProfile(table: Dataset, fields: Field[]) {
  return aggregate(localExploration({ method: 'profile', names: [] }, fields, table))
}

function fences(values: number[]) {
  const { q1, q3 } = statistics(values)
  const margin = 1.5 * (q3 - q1)
  return (v: number) => v < q1 - margin || v > q3 + margin
}

// Keep the complete-case design and the original coding fixed across both fits.
// Never serialize case indices, residuals, leverage or the projected matrix.
function probe(f: ExploreSeries, primary: ReturnType<typeof localExploration>) {
  const rows = primary.matrix as number[][] // complete pairs, in file order
  const y = rows.map((r) => r[0]),
    x = rows.map((r) => r[1])
  const groups = f.method === 'groups'
  const limits = groups
    ? f.levels.map((_, j) => fences(y.filter((_, i) => x[i] === j)))
    : [fences(y), fences(x)]
  const drop = y.map((v, i) => (groups ? limits[x[i]](v) : limits[0](v) || limits[1](x[i])))
  const rule = drop.some(Boolean) ? ('fences' as const) : ('influence' as const)
  if (rule === 'influence') {
    const scores = groups
      ? y.map((v, i) => {
          const [n, mean] = f.series[x[i]]
          return Math.abs(v - mean) / (n - 1)
        })
      : primary.cooks!
    // Treat floating-point noise in tied maxima as a tie, resolved in file order.
    const peak = Math.max(...scores)
    drop[scores.findIndex((v) => v >= peak * (1 - 1e-12))] = true
  }
  const keep = rows.filter((_, i) => !drop[i])
  const omitted = f.n - keep.length
  const why =
    rule === 'fences'
      ? groups
        ? 'outcome outside its group’s 1.5 IQR fences'
        : 'outcome or predictor outside 1.5 IQR fences'
      : groups
        ? 'largest absolute change in a group mean on deletion'
        : 'highest Cook’s distance in the quadratic fit'
  const detail =
    rule === 'fences'
      ? groups
        ? f.levels
            .map((name, j) => name + ' ' + drop.filter((d, i) => d && x[i] === j).length)
            .join(', ')
        : 'outcome ' +
          y.filter(limits[0]).length +
          ', predictor ' +
          x.filter(limits[1]).length +
          ' (may overlap)'
      : ''
  const decision =
    (rule === 'influence' ? 'No complete rows crossed the analysis fences. ' : '') +
    'Sensitivity only · omit ' +
    omitted +
    ' of ' +
    f.n +
    ' rows · ' +
    why +
    '.' +
    (detail ? ' Flag counts · ' + detail + '.' : '')
  let refit: ExploreSeries | undefined
  let finding: string
  try {
    const a = keep.map((r) => r[0]),
      b = keep.map((r) => r[1])
    if (new Set(a).size < 3) throw Error('Too little outcome variation remains.')
    const { series, metrics } = groups ? groupChecks(a, b, f.levels.length) : curveChecks(a, b)
    if (
      ![...series, ...metrics].every((r) =>
        r.every((v) => Number.isFinite(v) && Math.abs(v) <= 1e100),
      )
    )
      throw Error('The refit produced unstable estimates.')
    refit = { ...f, n: keep.length, series, metrics }
    if (groups) {
      const pairs = contrasts(f),
        next = contrasts(refit)
      const largest = pairs.map((c, i) => Math.abs(c.delta - next[i].delta))
      const j = largest.indexOf(Math.max(...largest))
      const flips = pairs.filter((c, i) => Math.sign(c.delta) !== Math.sign(next[i].delta)).length
      const below = (p: number) => p < 0.05
      const crossings = pairs.filter((c, i) => below(c.p) !== below(next[i].p)).length
      finding =
        'Largest shift · ' +
        pairs[j].name +
        ' from ' +
        fmt(pairs[j].delta) +
        ' to ' +
        fmt(next[j].delta) +
        '. Direction changes (including zero) · ' +
        flips +
        ' of ' +
        pairs.length +
        '. Changes across Holm p = 0.05 · ' +
        crossings +
        '.' +
        (crossings || flips ? ' Interpret the affected comparisons cautiously.' : '')
    } else {
      const [l, q] = f.metrics[0].slice(6),
        [rl, rq] = metrics[0].slice(6)
      finding =
        'Linear slope after omission · ' +
        fmt(metrics[0][3]) +
        '. ' +
        (Math.sign(metrics[0][3]) !== Math.sign(f.metrics[0][3]) ? 'The direction changed. ' : '') +
        'Refit RMSE · line ' +
        fmt(rl) +
        ' · quadratic ' +
        fmt(rq) +
        '. The prediction error ' +
        (Math.sign(l - q) === Math.sign(rl - rq) ? 'ranking held' : 'ranking changed') +
        '. Errors use different observations across fits.'
    }
  } catch (e) {
    finding =
      'Sensitivity fit withheld. ' + (e as Error).message + ' The primary analysis is unchanged.'
  }
  return { rule, omitted, refit, decision, finding }
}

function missingness(table: Dataset, ids: number[], f: ExploreSeries) {
  const [y, x] = ids
  const known = table.rows.filter((r) => !isMissing(r[x], 'common'))
  const missing = known.filter((r) => isMissing(r[y], 'common'))
  const counts =
    table.rows.length -
    known.length +
    ' missing predictor · ' +
    missing.length +
    ' missing outcome with a known predictor.'
  if (!missing.length) return counts
  if (f.method === 'groups') {
    const rates = f.levels.map((level, i) => {
      const lost = missing.filter((r) => r[x] === level).length
      return (100 * lost) / (f.series[i][0] + lost)
    })
    return (
      counts +
      ' Outcome missingness ranges from ' +
      fmt(Math.min(...rates)) +
      '% to ' +
      fmt(Math.max(...rates)) +
      '% across groups.'
    )
  }
  if (missing.length < 3) return counts
  return (
    counts +
    ' Mean predictor with missing vs observed outcome · ' +
    fmt(sum(missing.map((r) => Number(r[x]))) / missing.length) +
    ' vs ' +
    fmt(f.metrics[0][0]) +
    '.'
  )
}

export function investigateTable(
  table: Dataset,
  plan: InquiryPlan,
  fields = schema(table),
  profile = inquiryProfile(table, fields),
) {
  const names = [plan.outcome, plan.predictor].map((id) => table.columns[index(id)])
  if (names.some((s) => !s)) throw Error('Choose an outcome and a predictor or group.')
  const primary = localExploration({ method: plan.method, names }, fields, table)
  const f = aggregate(primary)
  if ([...profile.labels, ...f.levels].some((s) => /[\p{Cc}\p{Cf}]/u.test(s)))
    throw Error('Remove line breaks and hidden control characters from column and group labels.')
  const { decision, finding, ...check } = probe(f, primary)
  const figure: ExploreFigure = { ...f, investigation: { profile, ...check } }
  const groups = f.method === 'groups'
  const pair = groups ? contrasts(f).sort((a, b) => a.p - b.p)[0] : undefined
  const [line, curve] = f.metrics[0].slice(6)
  const answer = pair
    ? 'Smallest Holm p across ' +
      f.metrics.length +
      ' comparisons · ' +
      pair.name +
      ' mean difference ' +
      fmt(pair.delta) +
      ' (individual 95% CI ' +
      fmt(pair.lo) +
      ' to ' +
      fmt(pair.hi) +
      ', Holm p = ' +
      fmt(pair.p) +
      '). ' +
      (pair.p < 0.05
        ? 'At least one difference met the 0.05 threshold.'
        : 'No pair met the 0.05 threshold. This does not establish equivalence.')
    : 'Leave-one-out RMSE · line ' +
      fmt(line) +
      ' · quadratic ' +
      fmt(curve) +
      '. ' +
      (line === curve
        ? 'Prediction errors tied.'
        : (line < curve ? 'The line' : 'The quadratic') +
          ' had lower prediction error in this sample. Small differences may reflect sampling noise.')
  const gaps = profile.series.filter((s) => s[0] < profile.n).length
  const flags = profile.series.filter((s) => s[7] > 0).length
  const slope = primary.slope
  const notes = [
    'Results',
    names[0] +
      ' by ' +
      names[1] +
      ' · ' +
      f.n +
      ' of ' +
      profile.n +
      ' complete rows · ' +
      primary.selection.excluded +
      ' excluded.',
    ...(slope
      ? [
          'Linear estimate per unit of ' +
            names[1] +
            ' · ' +
            fmt(slope.estimate) +
            ' ' +
            names[0] +
            ' (HC3 95% CI ' +
            fmt(slope.lower) +
            ' to ' +
            fmt(slope.upper) +
            '). ' +
            (slope.lower <= 0 && slope.upper >= 0
              ? 'The interval includes zero.'
              : 'The fitted linear trend is ' + (slope.estimate > 0 ? 'positive.' : 'negative.')),
        ]
      : []),
    answer,
    'Diagnostics',
    'Full-table profile · ' +
      profile.labels.length +
      ' fields · ' +
      gaps +
      ' with missing values · ' +
      flags +
      ' with values outside pooled 1.5 IQR fences · ' +
      (fields.length - profile.labels.length) +
      ' possible identifiers skipped.',
    missingness(table, primary.selection.columns, f),
    'Sensitivity',
    decision,
    finding,
    'Flags warrant review. They do not establish data errors. The refit is exploratory and uses the same data source.',
    'Methods',
    groups
      ? 'Group predictor. Two-sided independent Welch comparisons with Holm correction across all pairs. Individual 95% t intervals. The plot shows group means.'
      : 'Numeric predictor. Least squares with centered linear and quadratic terms. Leave-one-out errors use leverage-adjusted residuals. The linear slope uses a heteroskedasticity-robust HC3 t interval. Ordered bins summarize the fits.',
    'Primary estimates retain flagged complete rows. Blanks, NA, N/A and NULL count as missing. No imputation. Missingness can bias results. Check row independence, confounding and measurement units before interpretation. No causal inference.',
    'Sensitivity fences extend 1.5 IQR beyond each quartile on complete rows' +
      (groups ? ' within each group' : '') +
      '. If none are crossed, omit one influential row, breaking ties in file order.',
  ]
  const summary = snapshot(
    'Exploratory investigation',
    (groups ? 'Mean ' : 'Binned mean ') + names[0],
    f.series.slice(0, 8).map((s, i) => ({
      label: groups ? f.levels[i] : 'Bin ' + (i + 1),
      value: groups ? s[1] : s[2],
    })),
    notes,
    primary.synthetic,
  )
  return { report: figure, figure, snapshot: summary }
}
