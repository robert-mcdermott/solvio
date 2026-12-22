import { id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, sum } from './descriptive.ts'
import type { scoreCohort, ExternalValidation } from './externalValidation.ts'
import type { regressionInput } from './regressionPlan.ts'
import { privateColumn } from './tableGuide.ts'

type Input = ReturnType<typeof regressionInput>
type Site = {
  n: number
  total: number
  stats?: {
    alternative?: { score: number; se: number }
    correction?: { score: number; predicted: number; se: number }
    score: number
    constant: number
    observed: number
    predicted: number
    outside: number
    se: number
    gap: number
    margin: number
  }
}
export type SiteComparison = { column: string; groups: Site[] }
const mean = (a: number[]) => sum(a) / a.length
const fmt = (x: number) => String(+x.toPrecision(4))

export function siteKeys(table: Dataset, column: string) {
  const j = index(column)
  const name = table.columns[j]
  if (
    !name ||
    !/^c[1-9]\d*$/.test(column) ||
    (privateColumn(name) && !/^(site|hospital|cent(?:er|re)|institution)[ _-]?id$/i.test(name))
  )
    throw Error('Choose a site column, separate from participant identifiers.')
  const labels = table.rows.map((r) => r[j])
  if (labels.some((x) => isMissing(x, 'common')))
    throw Error('Supply a site for every validation row, including incomplete rows.')
  const keys = [...new Set(labels)]
  if (keys.length < 2 || keys.length > 12)
    throw Error('Choose a column containing 2 to 12 distinct sites.')
  return keys
}

export function investigateSites(
  table: Dataset,
  column: string,
  input: Input,
  second: ReturnType<typeof scoreCohort>,
  adjusted?: number[],
  alternativeLoss?: number[],
): SiteComparison {
  const keys = siteKeys(table, column)
  const j = index(column)
  if (input.selected.some((c) => c.name === table.columns[j]))
    throw Error('Site must be separate from model predictors and the outcome.')
  const binary = !!input.selected[0].levels
  const score = (mse: number) => (binary ? mse : Math.sqrt(mse))
  const groups: Site[] = keys.map((key) => {
    const total = table.rows.filter((row) => row[j] === key).length
    // Use validation row positions before listwise deletion to preserve site membership.
    const ids = second.complete.flatMap((row, i) => (table.rows[row][j] === key ? [i] : []))
    const n = ids.length
    const y = ids.map((i) => second.values[0][i])
    if (n < 20 || (binary && Math.min(sum(y), n - sum(y)) < 5)) return { n, total }
    const pred = ids.map((i) => second.main[i])
    const losses = y.map((a, i) => (a - pred[i]) ** 2)
    const mse = mean(losses)
    const update = adjusted && ids.map((i) => adjusted[i])
    const after = update && y.map((a, i) => (a - update[i]) ** 2)
    const change = after && losses.map((v, i) => v - after[i])
    const se = (values: number[]) => {
      const m = mean(values)
      return Math.sqrt(sum(values.map((l) => (l - m) ** 2)) / (n * (n - 1)))
    }
    const alt = alternativeLoss && ids.map((i) => alternativeLoss[i])
    const alternative = alt && { score: score(mean(alt)), se: se(losses.map((v, i) => v - alt[i])) }
    if (alternative && Object.values(alternative).some((v) => !(Math.abs(v) <= 1e100)))
      throw Error('Unstable site comparison.')
    const correction =
      update && after && change
        ? { score: score(mean(after)), predicted: mean(update), se: se(change) }
        : undefined
    if (correction && Object.values(correction).some((v) => !(Math.abs(v) <= 1e100)))
      throw Error('Unstable site correction.')
    return {
      n,
      total,
      stats: {
        ...(alternative ? { alternative } : {}),
        ...(correction ? { correction } : {}),
        score: score(mse),
        constant: score(mean(y.map((a) => (a - second.summary.trainMean) ** 2))),
        observed: mean(y),
        predicted: mean(pred),
        outside: ids.filter((i) => second.outside[i]).length,
        se: se(losses),
        gap: 0,
        margin: 0,
      },
    }
  })
  const eligible = groups.filter((g) => g.stats)
  if (eligible.length < 2)
    throw Error(
      'At least two sites need 20 complete observations each' +
        (binary ? ' with five events and five non-events per site' : '') +
        '. Add data or request pooled validation.',
    )
  // Contrast disjoint groups conditional on the fitted model and observed site mix.
  const mse = (v: number) => (binary ? v : v * v)
  for (const g of eligible) {
    const others = eligible.filter((a) => a !== g)
    const n = sum(others.map((a) => a.n))
    const s = g.stats!
    s.gap = mse(s.score) - sum(others.map((a) => (a.n / n) * mse(a.stats!.score)))
    s.margin = 3 * Math.hypot(s.se, ...others.map((a) => (a.n / n) * a.stats!.se))
    if (Object.values(s).some((v) => typeof v === 'number' && !(Math.abs(v) <= 1e100)))
      throw Error('Unstable site comparison. Check measurement scales.')
  }
  return { column, groups }
}

export function siteFlag(s: NonNullable<Site['stats']>) {
  if (!s.margin) return 'Uncertain'
  return s.gap > s.margin ? 'Higher error' : s.gap < -s.margin ? 'Lower error' : 'Uncertain'
}

export function siteNotes(sites: SiteComparison, v: ExternalValidation, input: Input) {
  const [outcome, ...features] = input.selected
  const metric = outcome.levels ? 'Brier score' : 'RMSE'
  const { groups } = sites
  const scored = groups.flatMap((g, i) => (g.stats ? [{ ...g.stats, n: g.n, id: i + 1 }] : []))
  const flagged = scored.filter((s) => siteFlag(s) === 'Higher error')
  const worst = scored.reduce((a, b) => (a.score >= b.score ? a : b))
  const bias = worst.predicted - worst.observed
  return [
    'Results',
    'Pooled ' +
      metric +
      ' ' +
      fmt(v.score) +
      ' vs ' +
      fmt(v.constant) +
      ' for the training mean. Lower is better. Scored ' +
      scored.length +
      ' of ' +
      groups.length +
      ' sites. Across all sites, ' +
      v.outside +
      ' of ' +
      v.n +
      ' complete rows were outside training ranges.',
    flagged.length
      ? 'Higher prediction error relative to other eligible sites at ' +
        flagged.map((s) => 'Site ' + s.id).join(', ') +
        '.'
      : 'No clear evidence of excess error at a particular site. Similar performance has not been established.',
    'Competing explanations',
    'Site ' +
      worst.id +
      ' had the largest observed ' +
      metric +
      ' (' +
      fmt(worst.score) +
      ', n = ' +
      worst.n +
      '). Predictions averaged ' +
      fmt(Math.abs(bias)) +
      (bias >= 0 ? ' above' : ' below') +
      ' observed values. At Site ' +
      worst.id +
      ', ' +
      worst.outside +
      ' rows exceeded training predictor ranges. ' +
      (worst.score >= worst.constant
        ? 'The model did not improve on the training mean there. '
        : '') +
      'Check coding, case mix and measurement differences before attributing the gap to the model.',
    'Diagnostics',
    'Per site · ' +
      metric +
      ' compares the model vs the training mean on that site. Separately, the MSE gap subtracts model error on other eligible rows from this site’s model error. Bounds are gap minus and plus three standard errors. Bias is predicted minus observed.',
    ...groups.map(
      ({ stats: s, n, total }, i) =>
        'Site ' +
        (i + 1) +
        ' (' +
        n +
        '/' +
        total +
        ') · ' +
        (s
          ? [
              fmt(s.score) + ' vs ' + fmt(s.constant),
              'gap ' +
                fmt(s.gap) +
                ' (' +
                fmt(s.gap - s.margin) +
                ' to ' +
                fmt(s.gap + s.margin) +
                ')',
              'bias ' + fmt(s.predicted - s.observed),
              'outside ' + s.outside,
            ].join(', ')
          : 'withheld'),
    ),
    'Methods',
    'Frozen ' +
      (v.omitted.length ? 'joint' : 'additive') +
      ' model for ' +
      outcome.name +
      (outcome.levels ? ' = ' + outcome.levels[1] : '') +
      ' using ' +
      features.map((c) => c.name).join(', ') +
      '. The site comparison and the training estimates are separate figures. The training chart shows the primary predictor ' +
      features[0].name +
      '. Complete rows · training ' +
      input.n +
      '/' +
      v.trainingTotal +
      ', validation ' +
      v.n +
      '/' +
      v.total +
      '. Pooled scores include every complete validation row, even at sites withheld from comparisons.',
    'Site numbers follow first appearance in the validation file. Each eligible site is compared with all other eligible rows on mean squared error. Exploratory flags use three standard errors, conditional on the fitted model and site sizes. Small samples, outliers and correlated rows can distort these approximations.',
    (v.idsChecked
      ? 'No overlap found in checked identifiers.'
      : 'No shared identifier check available.') +
      ' Independence and measurement compatibility require researcher confirmation. These results cannot establish causes or predict accuracy in untested populations. Reserve fresh data for any model changes.',
  ]
}

export function siteCandidates(table: Dataset) {
  return table.columns.flatMap((name, i) =>
    /^(?:site|hospital|cent(?:er|re)|institution|clinic|population|region|school)(?:[ _-]?(?:id|code|name))?$/i.test(
      name,
    )
      ? [id(i)]
      : [],
  )
}
