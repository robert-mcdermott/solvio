import { index, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile, statistics, sum } from './descriptive.ts'
import { twoSidedT } from './expressionStats.ts'
import { linearModel } from './linearModel.ts'
import { numericColumn } from './measurementColumns.ts'
import { isSample, snapshot } from './resultSummary.ts'
import { critical95, independentRisk } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'

type Method = 'profile' | 'groups' | 'curve'
export type ExploreGoal = { method: Method | 'auto'; names: string[] }
export type ExploreOutput = {
  r_values?: number[] | null
  n: number
  series: number[][]
  metrics: number[][]
  attempts?: number
}
export type ExploreSeries = ExploreOutput & {
  kind: 'exploration'
  method: Method
  labels: string[]
  levels: string[]
}
export type ExploreFigure = ExploreSeries & {
  pythonJob?: string
  investigation?: {
    profile: ExploreSeries
    rule: 'fences' | 'influence'
    omitted: number
    refit?: ExploreSeries
  }
}

export function exploreGoal(q: string, explicit: boolean): ExploreGoal | undefined {
  if (
    /\b(?:paired|matching|matched|repeated|longitudinal|weighted|interactions?|stratified|adjust\w*|controlling|bootstrap|imput\w*|correlation|survival|logistic|median|anova|before|after|visits?|randomized|subgroup|except|restricted|exclude\w*)\b/.test(
      q,
    )
  )
    return
  q = q.replace(
    /(?:[.?!,]? (?:and |then )?(?:show|include|plot|draw|make|give me)| with) (?:a |the )?(?:diagnostic |residual )?(?:figures?|plots?|diagnostics|report)$/,
    '',
  )
  if (
    /^(?:profile|explore|inspect|check|audit|run (?:an? )?(?:exploratory )?(?:data )?profil(?:e|ing) (?:of|on)) (?:(?:my|this|the|our) )?(?:uploaded |attached )?(?:csv|tsv|table|dataset|data|spreadsheet)(?: for (?:missing(?:ness| values| data)|outliers|data quality)(?: and outliers)?)?$/.test(
      q,
    ) ||
    /^(?:run |perform |do )?(?:an? )?(?:exploratory data analysis|data profiling|eda)(?: on (?:my|the|this) (?:data|table|dataset|csv))?$/.test(
      q,
    )
  )
    return { method: 'profile', names: [] }
  if (
    /^(?:what stands out in|check (?:for )?(?:missing (?:values|data)|outliers)(?: and outliers)? in|are there (?:any )?(?:missing values|outliers)(?: or outliers)? in) (?:my|our|the|this) (?:data|table|csv|dataset)$/.test(
      q,
    )
  )
    return { method: 'profile', names: [] }
  const curve =
    /^(?:is there (?:a )?|(?:check|test|explore|fit|plot|assess) (?:for )?(?:a |the )?)(?:non[- ]?linear|quadratic|curved) (?:relationship|association|trend|curve) (?:between |of )?(.+?) (?:and|vs\.?|versus|on|against|with) (.+)$/.exec(
      q,
    ) ??
    /^(?:is |check (?:whether |if )?)?(?:the )?(?:relationship|association) between (.+?) and (.+?) (?:is )?(?:non[- ]?linear|quadratic|curved)$/.exec(
      q,
    ) ??
    /^(?:fit|run) (?:a )?quadratic regression (?:of )?(.+?) on (.+)$/.exec(q) ??
    /^compare (?:a )?linear (?:and|versus|vs\.?) (?:a )?quadratic (?:fits|models|regressions) (?:for|of) (.+?) (?:on|vs\.?|versus|against|by|with) (.+)$/.exec(
      q,
    )
  const groups = /^(?:compare (?:mean )?|does )(.+?) (?:differ )?(?:across|by|between) (.+)$/.exec(
    q,
  )
  const auto =
    /^(?:explore|analy[sz]e|investigate|assess) (?:the (?:relationship|association) between )?(.+?) (?:vs\.?|versus|by|against|and|with) (.+)$/.exec(
      q,
    ) ?? /^how does (.+?) (?:vary|change) with (.+)$/.exec(q)
  const pair = curve ?? auto ?? groups
  if (!pair || !pair.slice(1).every((s) => /^[\p{L}\p{N}][\p{L}\p{N} ._-]{0,99}$/u.test(s))) return
  if (groups && !curve && !auto && !explicit && !/\bacross\b/.test(q)) return
  return { method: curve ? 'curve' : auto ? 'auto' : 'groups', names: pair.slice(1) }
}

const avg = (v: number[]) => sum(v) / v.length
const fmt = (x: number) => String(+x.toPrecision(5))
const norm = (x: string) =>
  x
    .toLowerCase()
    .trim()
    .replace(/[ ._]+/g, ' ')
function encode(values: (string | null)[]) {
  const levels = [...new Set(values.filter((x): x is string => x !== null))].sort()
  const codes = new Map(levels.map((x, i) => [x, i]))
  return { levels, values: values.map((x) => (x === null ? null : codes.get(x)!)) }
}
export function groupChecks(y: number[], codes: number[], count: number) {
  const series = Array.from({ length: count }, (_, i) => {
    const v = y.filter((_, j) => codes[j] === i)
    if (v.length < 2 || new Set(v).size < 2)
      throw Error(
        'Each group needs at least two observations with variation. No groups were dropped.',
      )
    const { mean, sampleSD } = statistics(v)
    const w = (critical95(v.length - 1) * sampleSD!) / Math.sqrt(v.length)
    return [v.length, mean, mean - w, mean + w, sampleSD!]
  })
  const metrics: number[][] = []
  for (const [i, a] of series.entries())
    for (const b of series.slice(i + 1)) {
      const v = a[4] ** 2 / a[0],
        w = b[4] ** 2 / b[0],
        df = (v + w) ** 2 / ((v * v) / (a[0] - 1) + (w * w) / (b[0] - 1))
      const d = a[1] - b[1],
        se = Math.sqrt(v + w),
        margin = critical95(df) * se
      metrics.push([d, d - margin, d + margin, twoSidedT(d / se, df)])
    }
  return { series, metrics }
}
export function curveChecks(y: number[], x: number[]) {
  if (y.length < 12 || new Set(x).size < 5)
    throw Error('A curve needs at least 12 complete rows and five distinct predictor values.')
  const center = avg(x),
    z = x.map((v) => v - center),
    square = z.map((v) => v * v)
  const l = linearModel(y, [z]),
    q = linearModel(y, [z, square])
  const rmse = (m: typeof l) =>
    Math.sqrt(avg(m.residuals.map((e, i) => (e / (1 - m.leverage[i])) ** 2)))
  const metrics = [
    [
      center,
      avg(y),
      avg(square),
      l.terms[0].estimate,
      q.terms[0].estimate,
      q.terms[1].estimate,
      rmse(l),
      rmse(q),
      Math.min(...x),
      Math.max(...x),
    ],
  ]
  const order = x.map((_, i) => i).sort((a, b) => x[a] - x[b])
  const bins = Math.min(10, Math.floor(y.length / 3))
  const series = Array.from({ length: bins }, (_, j) => {
    const ix = order.splice(0, Math.floor(x.length / bins) + Number(j < x.length % bins))
    return [
      ix.length,
      ...[x, y, l.residuals, q.residuals].map((column) => avg(ix.map((i) => column[i]))),
    ]
  })
  return { series, metrics, cooks: q.cooks, slope: l.terms[0].hc3 }
}

export function localExploration(
  goal: ExploreGoal,
  fields: Field[],
  table: Dataset,
  projectPairs = false,
) {
  const maxRows = projectPairs ? 50000 : 10000
  if (!table.sha256) throw Error('Reattach the original table to check its fingerprint.')
  const all = goal.method === 'profile'
  const selected = all
    ? fields.filter((f) => !privateColumn(f.label))
    : goal.names.map((name) => {
        let hits = fields.filter((f) => norm(f.label) === norm(name))
        if (
          !hits.length &&
          goal.method !== 'curve' &&
          name === goal.names[1] &&
          /^(treatment |study )?(arms?|groups?)$/.test(norm(name))
        ) {
          hits = fields.filter((f) =>
            /^(arm|group|treatment|treatment arm|study arm|treatment group)$/.test(norm(f.label)),
          )
        }
        if (hits.length !== 1 || privateColumn(hits[0].label))
          throw Error('Check the column “' + name + '”. Use a unique measurement or group header.')
        return hits[0]
      })
  const labels = selected.map((f) => f.label)
  const columns = selected.map((f) => index(f.id))
  if (
    !labels.length ||
    labels.length > 30 ||
    labels.some((s) => s.length > 110) ||
    new Set(columns).size !== columns.length
  )
    throw Error(
      'Use 1–30 distinct, short column names. Identifier fields are skipped during profiling.',
    )
  if (!all) {
    const risk = independentRisk(table, profile(table, 'common'))
    if (risk) throw Error(risk)
    if (selected[0].kind !== 'number') throw Error('Put a continuous numeric outcome first.')
  }
  const raw = (i: number) =>
    table.rows.map((r) => (isMissing(r[columns[i]], 'common') ? null : r[columns[i]]))
  let levels: string[] = []
  let matrix: (number | null)[][],
    results: {
      series: number[][]
      metrics: number[][]
      cooks?: number[]
      slope?: ReturnType<typeof curveChecks>['slope']
    }
  let method: Method
  let transforms: string[]
  let reason: string
  if (all) {
    method = 'profile'
    transforms = selected.map((f) => (f.kind === 'number' ? 'raw' : 'category'))
    const vectors = selected.map((f, i) =>
      f.kind === 'number' ? numericColumn(table, f.label, 10000) : encode(raw(i)).values,
    )
    matrix = table.rows.map((_, i) => vectors.map((v) => v[i]))
    const series = vectors.map((v, i) => {
      const values = v.filter((x): x is number => x !== null)
      const stats = [values.length, new Set(values).size]
      if (transforms[i] === 'raw' && values.length) {
        const { min, q1, median, q3, max } = statistics(values),
          fence = 1.5 * (q3 - q1)
        stats.push(
          min,
          q1,
          median,
          q3,
          max,
          values.filter((x) => x < q1 - fence || x > q3 + fence).length,
        )
      }
      return stats
    })
    results = { series, metrics: [] }
    reason =
      'Check coverage, distinct values and numeric distributions before choosing an outcome. ' +
      (fields.length - selected.length) +
      ' potential identifier fields omitted. Categories are coded locally.'
  } else {
    const y = numericColumn(table, labels[0], maxRows),
      x = raw(1)
    const keep = y.flatMap((v, i) => (v === null || x[i] === null ? [] : [i]))
    const outcome = keep.map((i) => y[i]!)
    if (new Set(outcome).size < 3)
      throw Error('Use a continuous outcome with at least three observed values on complete rows.')
    const codes = encode(keep.map((i) => x[i]))
    const categorical =
      selected[1].kind !== 'number' ||
      codes.levels.length === 2 ||
      /^(arm|group|treatment|cohort|condition|site|sex|stage|class|treatment arm)$/i.test(
        norm(labels[1]),
      )
    method =
      goal.method === 'auto'
        ? categorical
          ? 'groups'
          : 'curve'
        : goal.method === 'groups'
          ? 'groups'
          : 'curve'
    let predictor: number[]
    if (method === 'groups') {
      levels = codes.levels
      if (levels.length < 2 || levels.length > 8 || levels.some((v) => v.length > 70))
        throw Error(
          'Choose a grouping column with 2–8 short labels. For a continuous predictor ask to explore the relationship.',
        )
      if (encode(x).levels.length !== levels.length)
        throw Error(
          'An entire group has missing outcomes. Review missingness before comparing groups.',
        )
      if (selected[1].kind === 'number' && new Set(levels.map(Number)).size !== levels.length)
        throw Error(
          'Different labels encode the same numeric group. Standardize the group labels first.',
        )
      predictor = codes.values as number[]
      results = groupChecks(outcome, predictor, levels.length)
      transforms = ['raw', 'category']
      reason =
        'Compare ' +
        labels[0] +
        ' across ' +
        levels.length +
        ' groups in ' +
        labels[1] +
        '. Use pairwise Welch tests with Holm correction. Group codes start at zero in this order · ' +
        levels.join(', ') +
        '.'
    } else {
      if (selected[1].kind !== 'number')
        throw Error('A curve requires a numeric predictor. Ask for a group comparison instead.')
      const values = numericColumn(table, labels[1], maxRows)
      predictor = keep.map((i) => values[i]!)
      results = curveChecks(outcome, predictor)
      transforms = ['raw', 'raw']
      reason =
        'Both columns are numeric. Model ' +
        labels[0] +
        ' as a function of ' +
        labels[1] +
        '. Compare a line and a quadratic curve using leave-one-out prediction error. Inspect residuals for both fits.'
    }
    matrix = outcome.map((v, i) => [v, predictor[i]])
  }
  if (matrix.length > maxRows)
    throw Error('Use up to ' + maxRows.toLocaleString('en-US') + ' rows. No rows were sampled.')
  const included = matrix.length,
    excluded = table.rows.length - included
  const expected: ExploreOutput = { n: included, series: results.series, metrics: results.metrics }
  return {
    method,
    labels,
    levels,
    reason,
    expected,
    matrix,
    cooks: results.cooks,
    slope: results.slope,
    synthetic: isSample(table),
    selection: { method, table: table.sha256, columns, transforms, included, excluded },
  }
}

// Only the reviewed runner needs a serialized projection. Keep influence scores local.
export function prepareExplore(
  goal: ExploreGoal,
  fields: Field[],
  table: Dataset,
  verifyR = false,
) {
  const { matrix, cooks: _cooks, slope: _slope, ...plan } = localExploration(goal, fields, table)
  const data = JSON.stringify(matrix)
  if (data.length > 240000)
    throw Error(
      'Use up to 10,000 rows and 240,000 characters of numeric input. No rows were sampled.',
    )
  if (verifyR && (plan.method === 'profile' || goal.method !== plan.method))
    throw Error('Specify a group comparison or a quadratic fit for independent R verification.')
  return {
    ...plan,
    data,
    selection: { ...plan.selection, ...(verifyR ? { verify_r: true as const } : {}) },
  }
}

export const exploreTitles = {
  profile: 'Data quality profile',
  groups: 'Independent group comparisons',
  curve: 'Linear and quadratic diagnostics',
}
export function exploreLabels(f: ExploreFigure) {
  return f.method === 'groups'
    ? [...f.levels, ...contrasts(f).map((c) => c.name)]
    : f.method === 'profile'
      ? f.labels
      : f.series.map((s, i) => 'Bin ' + (i + 1) + ' · ' + f.labels[1] + ' ' + fmt(s[1]))
}
export function exploreDetail(f: ExploreFigure, i: number) {
  const primary = seriesDetail(f, i)
  const refit = f.investigation?.refit
  // Group levels and contrast order are fixed. Predictor bins change after omission.
  return refit && f.method === 'groups'
    ? primary + ' · Sensitivity refit · ' + seriesDetail(refit, i)
    : primary
}

function seriesDetail(f: ExploreSeries, i: number) {
  if (f.method === 'groups' && i >= f.series.length) {
    const c = contrasts(f)[i - f.series.length]
    return (
      f.labels[0] +
      ' mean difference ' +
      fmt(c.delta) +
      ' (individual 95% CI ' +
      fmt(c.lo) +
      ' to ' +
      fmt(c.hi) +
      ') · Holm p = ' +
      fmt(c.p)
    )
  }
  const [n, a, b, c, d, e, g, h] = f.series[i]
  if (f.method === 'profile')
    return (
      n +
      ' observed, ' +
      (f.n - n) +
      ' missing, ' +
      a +
      ' distinct' +
      (b === undefined
        ? ''
        : ' · median ' +
          fmt(d) +
          ' · IQR ' +
          fmt(c) +
          ' to ' +
          fmt(e) +
          ' · range ' +
          fmt(b) +
          ' to ' +
          fmt(g) +
          ' · ' +
          h +
          ' outside fences')
    )
  if (f.method === 'groups')
    return (
      'n = ' + n + ' · mean ' + fmt(a) + ' (95% CI ' + fmt(b) + ' to ' + fmt(c) + ') · SD ' + fmt(d)
    )
  return (
    'n = ' +
    n +
    ' · mean ' +
    f.labels[0] +
    ' ' +
    fmt(b) +
    ' · mean residuals, line ' +
    fmt(c) +
    ', quadratic ' +
    fmt(d)
  )
}
function holm(f: ExploreOutput) {
  const adjusted = f.metrics.map(() => 0)
  let previous = 0
  f.metrics
    .map((_, i) => i)
    .sort((a, b) => f.metrics[a][3] - f.metrics[b][3])
    .forEach((k, i) => {
      adjusted[k] = previous = Math.min(
        1,
        Math.max(previous, (f.metrics.length - i) * f.metrics[k][3]),
      )
    })
  return adjusted
}

// The R transcript follows the original summary or diagnostic-bin order.
// Only group comparisons include adjusted probabilities.
export function explorationAgreement(
  method: Method,
  output: ExploreOutput,
  expected: ExploreOutput,
) {
  if (method === 'profile') return false
  const values = output.r_values
  const { n, series, metrics } = expected
  const start = 1 + 5 * series.length
  const target = [
    n,
    ...series.flat(),
    ...metrics.flat(),
    ...(method === 'groups' ? holm(expected) : []),
  ]
  return (
    Array.isArray(values) &&
    values.length === target.length &&
    target.every((v, i) => {
      const probability =
        method === 'groups' &&
        i >= start &&
        (i >= start + 4 * metrics.length || (i - start) % 4 === 3)
      return (
        Number.isFinite(values[i]) &&
        Math.abs(values[i] - v) <=
          Math.max(probability ? 1e-298 : 1e-12, 1e-8 * Math.max(Math.abs(v), Math.abs(values[i])))
      )
    })
  )
}

export function contrasts(f: ExploreFigure) {
  const adjusted = holm(f)
  let k = 0
  return f.levels.flatMap((left, i) =>
    f.levels.slice(i + 1).map((right) => {
      const [d, lo, hi] = f.metrics[k]
      return { name: left + ' − ' + right, delta: d, lo, hi, p: adjusted[k++] }
    }),
  )
}

export function exploreSummary(
  plan: ReturnType<typeof prepareExplore>,
  output: ExploreOutput,
  provenance: string,
) {
  const { labels, levels, method, selection, expected } = plan
  const same = (values: number[][], reference: number[][]) =>
    Array.isArray(values) &&
    values.length === reference.length &&
    reference.every(
      (r, i) =>
        Array.isArray(values[i]) &&
        r.length === values[i].length &&
        r.every(
          (v, j) =>
            Number.isFinite(values[i][j]) &&
            Math.abs(values[i][j] - v) <=
              1e-8 *
                Math.max(
                  Math.abs(v),
                  method === 'groups' && reference === expected.metrics && j === 3 ? 1e-290 : 1e-5,
                ),
        ),
    )
  if (
    output.n !== expected.n ||
    !same(output.series, expected.series) ||
    !same(output.metrics, expected.metrics)
  )
    throw Error(
      'Independent calculations disagree. Results withheld. Check the data scale and coding.',
    )
  if (selection.verify_r) {
    if (!explorationAgreement(method, output, expected))
      throw Error('The independent R check is missing or disagrees. Results withheld.')
  } else if (output.r_values != null) {
    throw Error('Unexpected R result. Results withheld.')
  }
  const { n, series, metrics } = output
  const figure: ExploreFigure = { kind: 'exploration', method, n, series, metrics, labels, levels }
  const names = exploreLabels(figure).slice(0, series.length)
  const notes = ['Results']
  const rows = names.map((label, i) => ({
    label,
    value:
      method === 'profile' ? n - series[i][0] : method === 'groups' ? series[i][1] : series[i][2],
  }))
  if (method === 'profile') {
    const missing = series.filter((s) => s[0] < n).length
    notes.push(
      n +
        ' rows · ' +
        series.length +
        ' fields · ' +
        missing +
        ' with missing values. ' +
        series.filter((s) => s[1] === 1).length +
        ' constant among observed values.',
    )
    const order = series
      .map((_, i) => i)
      .sort((i, j) => series[i][0] - series[j][0] || (series[j][7] ?? 0) - (series[i][7] ?? 0))
    notes.push(
      ...order.slice(0, 5).map((i) => names[i] + ' · ' + exploreDetail(figure, i)),
      'Methods',
      'Blanks, NA, N/A and NULL count as missing. Numeric flags fall outside 1.5 IQR fences. Check flagged values before changing or removing them. Text fields use distinct counts.',
    )
  } else if (method === 'groups') {
    notes.push(
      labels[0] +
        ' by ' +
        labels[1] +
        ' · ' +
        n +
        ' complete rows · ' +
        selection.excluded +
        ' excluded.',
      ...names.map((name, i) => name + ' · ' + exploreDetail(figure, i)),
    )
    const pairs = contrasts(figure).sort((a, b) => a.p - b.p)
    notes.push(
      ...pairs
        .slice(0, 4)
        .map(
          (c) =>
            c.name +
            ' · ' +
            fmt(c.delta) +
            ' (95% CI ' +
            fmt(c.lo) +
            ' to ' +
            fmt(c.hi) +
            ') · Holm p = ' +
            fmt(c.p),
        ),
    )
    if (selection.verify_r && pairs.some(({ lo, hi, p }) => (lo > 0 || hi < 0) && p >= 0.05))
      notes.push(
        'At least one individual interval excludes zero while the Holm-adjusted p-value is 0.05 or higher. The intervals cover one comparison at a time. Use the adjusted p-values when assessing the full set of comparisons.',
      )
    if (pairs.length > 4)
      notes.push(
        'Showing 4 of ' +
          pairs.length +
          ' contrasts ordered by adjusted p. Inspect all in the figure table.',
      )
    notes.push(
      'Methods',
      'Independent groups. Pairwise two-sided Welch tests with Holm correction across all pairs. Mean and difference intervals are individual 95% t intervals. Group differences do not establish causality.',
    )
  } else {
    const [, , , , , , line, curve] = metrics[0]
    notes.push(
      labels[0] +
        ' by ' +
        labels[1] +
        ' · ' +
        n +
        ' complete rows · ' +
        selection.excluded +
        ' excluded.',
      'Leave-one-out RMSE in outcome units · line ' +
        fmt(line) +
        ' · quadratic ' +
        fmt(curve) +
        '. ' +
        (Math.abs(line - curve) <= Math.max(1e-12, 1e-8 * Math.max(line, curve))
          ? 'The errors are indistinguishable at the precision of this check.'
          : line <= curve
            ? 'The quadratic did not reduce prediction error.'
            : 'The quadratic reduced prediction error by ' +
              fmt((100 * (line - curve)) / line) +
              '% in this sample. A small gain can reflect sampling variation.'),
      'Methods',
      'Least squares with an intercept and centered predictor. Leave-one-out error uses leverage-adjusted residuals. Bins summarize observations in predictor order. Ties retain file order and can span bins. Check residual patterns and influential observations. This exploratory comparison does not establish the true shape or validate extrapolation.',
    )
  }
  return {
    ...snapshot(
      exploreTitles[method],
      method === 'profile'
        ? 'Missing rows'
        : method === 'groups'
          ? 'Mean ' + labels[0]
          : 'Binned mean ' + labels[0],
      rows,
      [...notes, provenance],
      plan.synthetic,
    ),
    figure,
  }
}
