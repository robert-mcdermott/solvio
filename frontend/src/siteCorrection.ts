import { index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing } from './descriptive.ts'
import type { ExternalValidation } from './externalValidation.ts'
import type { regressionInput } from './regressionPlan.ts'
import { siteKeys, type SiteComparison } from './siteValidation.ts'
import type { Transport } from './transport.ts'

const fmt = (x: number) => String(+x.toPrecision(4))
const normalized = (s: string) => s.trim().toLowerCase()
export function checkTestSites(
  training: Dataset,
  calibration: Dataset,
  test: Dataset,
  column: string,
) {
  const keys = siteKeys(test, column)
  const codes = new Set(keys.map(normalized))
  if (codes.size !== keys.length)
    throw Error('Test site codes differ only by case. Standardize the labels first.')
  const header = normalized(test.columns[index(column)])
  for (const data of [training, calibration]) {
    const j = data.columns.findIndex((c) => normalized(c) === header)
    if (j < 0) continue
    if (data.rows.some((row) => isMissing(row[j], 'common') || codes.has(normalized(row[j]))))
      throw Error(
        'Missing or overlapping site codes. Choose untouched test sites with consistent codes.',
      )
  }
}

type Scores = NonNullable<SiteComparison['groups'][number]['stats']>
// The reference is the row-weighted mixture of the other eligible sites.
// Decompose its MSE using each site's own bias so that a reversal of bias
// across sites cannot cancel out and masquerade as unexplained spread.
export function errorGap(sites: SiteComparison, i: number) {
  const row = sites.groups[i].stats!
  const bias2 = (a: Scores) => (a.predicted - a.observed) ** 2
  let n = 0,
    total = 0
  sites.groups.forEach(({ stats, n: count }, j) => {
    if (!stats || j === i) return
    n += count
    total += count * bias2(stats)
  })
  const bias = bias2(row) - total / n
  return { bias, spread: row.gap - bias }
}

export function deterioration(sites: SiteComparison) {
  const scored = sites.groups.flatMap((g, i) => (g.stats ? [{ i, s: g.stats }] : []))
  const { s, i } = scored.reduce((a, b) => (a.s.score >= b.s.score ? a : b))
  const { bias, spread } = errorGap(sites, i)
  if (s.gap <= 1e-12 * Math.max(1, Math.abs(bias), Math.abs(spread)))
    return 'The eligible sites had essentially the same observed model error.'
  return (
    'Before any correction, Site ' +
    (i + 1) +
    ' had the highest observed error. Its excess MSE of ' +
    fmt(s.gap) +
    ' versus the other eligible sites comprised ' +
    fmt(bias) +
    ' from squared site bias and ' +
    fmt(spread) +
    ' from within-site residual variance. ' +
    (s.margin > 0 && s.gap > s.margin
      ? 'This exceeds the exploratory three-standard-error threshold.'
      : 'The gap is uncertain.') +
    (bias > spread
      ? ' Check for differences in average predictions and outcome levels.'
      : ' Check for differences in case mix, measurement noise and missing predictors.')
  )
}

export function siteChange(s: Scores, binary: boolean) {
  const after = s.correction!
  const loss = (score: number) => (binary ? score : score ** 2)
  const gain = loss(s.score) - loss(after.score)
  const margin = 3 * after.se
  const beforeBias = s.predicted - s.observed
  const afterBias = after.predicted - s.observed
  // MSE equals squared mean error plus the population variance of residuals.
  const biasGain = beforeBias ** 2 - afterBias ** 2
  const spreadGain =
    Math.abs(gain - biasGain) <= 1e-12 * Math.max(loss(s.score), loss(after.score))
      ? 0
      : gain - biasGain
  const verdict =
    !margin || Math.abs(gain) <= margin ? 'Uncertain' : gain > 0 ? 'Improved' : 'Worse'
  return { gain, margin, biasGain, spreadGain, beforeBias, afterBias, verdict }
}

export function correctionNotes(
  sites: SiteComparison,
  t: Transport,
  cal: ExternalValidation,
  input: ReturnType<typeof regressionInput>,
) {
  const binary = !!input.selected[0].levels
  const metric = binary ? 'Brier score' : 'RMSE'
  const c = t.correction,
    v = t.test
  const rows = sites.groups.flatMap(({ stats: s }, i) =>
    s ? [{ ...siteChange(s, binary), updated: s.correction!.score, id: i + 1 }] : [],
  )
  const least = rows.reduce((a, b) => (a.gain < b.gain ? a : b))
  const highest = rows.reduce((a, b) => (a.updated >= b.updated ? a : b))
  const harm = rows.filter((r) => r.verdict === 'Worse')
  const supported = t.margin > 0 && t.gain > t.margin
  const worsened = t.margin > 0 && t.gain < -t.margin
  const conflict = rows.some((r) => r.gain < 0) && rows.some((r) => r.gain > 0)
  const bias = cal.predicted - cal.observed
  const shifted = v.shifts.reduce((a, b) => (Math.abs(a.shift) >= Math.abs(b.shift) ? a : b))
  const mismatch = bias * (v.predicted - v.observed) < 0
  const incomplete = sites.groups.length - rows.length
  const exclusions = sites.groups.map((g) => g.total - g.n)
  const lost = Math.max(...exclusions)
  const excluded = exclusions.indexOf(lost)
  return [
    'Results',
    'Pooled test ' +
      metric +
      ' changed from ' +
      fmt(v.score) +
      ' to ' +
      fmt(t.score) +
      ' after recalibration. Lower is better. Constant baseline ' +
      fmt(v.constant) +
      '. ' +
      (supported
        ? 'Error decreased overall.'
        : worsened
          ? 'Error increased overall.'
          : 'The pooled change is uncertain.'),
    'Paired reduction in mean squared error ' +
      fmt(t.gain) +
      ' (approximate 95% interval ' +
      fmt(t.gain - t.margin) +
      ' to ' +
      fmt(t.gain + t.margin) +
      '). ' +
      (conflict ? 'Observed changes differed in direction across sites. ' : '') +
      (harm.length
        ? 'Higher error after correction at ' +
          harm.map((r) => 'Site ' + r.id).join(', ') +
          '. Keep the original as the reference and investigate before using the update.'
        : !supported
          ? 'Retain the original as the reference. The update has not shown a reliable advantage.'
          : rows.some((r) => r.verdict !== 'Improved') || incomplete
            ? 'The pooled gain does not establish improvement at every site.'
            : 'The gain was consistent at the evaluated sites. Confirm in new populations.'),
    'Competing explanations',
    deterioration(sites),
    'Average prediction bias was ' +
      fmt(bias) +
      ' in calibration and ' +
      fmt(v.predicted - v.observed) +
      ' in testing before correction. ' +
      (mismatch
        ? 'The bias reversed direction. A shared offset can make predictions worse. '
        : '') +
      'After correction, test bias was ' +
      fmt(t.predicted - v.observed) +
      '.',
    'Site ' +
      highest.id +
      ' had the highest corrected ' +
      metric +
      ' (' +
      fmt(highest.updated) +
      '). Site ' +
      least.id +
      (least.gain < 0
        ? ' had the largest observed MSE increase. '
        : ' had the smallest observed MSE reduction. ') +
      'At Site ' +
      least.id +
      ', squared bias contributed ' +
      fmt(least.biasGain) +
      ' and residual variance contributed ' +
      fmt(least.spreadGain) +
      ' to its MSE reduction. Negative contributions increase error. ' +
      (Math.max(Math.abs(least.biasGain), Math.abs(least.spreadGain)) === 0
        ? 'Neither component changed.'
        : Math.abs(least.biasGain) > Math.abs(least.spreadGain)
          ? 'The change was mainly a shift in average prediction error.'
          : 'The change was mainly in the spread of errors.'),
    v.outside +
      ' of ' +
      v.n +
      ' test rows were outside training ranges. ' +
      (lost
        ? 'Site ' +
          (excluded + 1) +
          ' lost ' +
          lost +
          ' of ' +
          sites.groups[excluded].total +
          ' rows. Check for selection from incomplete measurements.'
        : 'All test rows were complete.') +
      ' Largest average predictor shift from training · ' +
      shifted.name +
      (shifted.level ? ' = ' + shifted.level : '') +
      ' (' +
      fmt(shifted.shift) +
      ' training SD). This cannot establish a cause.',
    'Diagnostics',
    'Test sites · original to corrected ' +
      metric +
      ', paired MSE reduction (bounds at three standard errors). Positive favors correction.',
    ...sites.groups.map(({ stats: s, n, total }, i) => {
      const label = 'Site ' + (i + 1) + ' (' + n + '/' + total + ') · '
      if (!s) return label + 'withheld'
      const d = siteChange(s, binary)
      const display = (x: number) =>
        String(+x.toPrecision(fmt(s.score) === fmt(s.correction!.score) ? 7 : 4))
      return (
        label +
        display(s.score) +
        ' to ' +
        display(s.correction!.score) +
        ', constant ' +
        fmt(s.constant) +
        ', gain ' +
        fmt(d.gain) +
        ' (' +
        fmt(d.gain - d.margin) +
        ' to ' +
        fmt(d.gain + d.margin) +
        ') · ' +
        d.verdict
      )
    }),
    'Methods',
    'Frozen ' +
      (binary ? 'logistic' : 'linear') +
      ' model for ' +
      input.selected[0].name +
      (binary ? ' = ' + input.selected[0].levels![1] : '') +
      ' using ' +
      input.selected
        .slice(1)
        .map((c) => c.name)
        .join(', ') +
      '. Complete rows · training ' +
      input.n +
      '/' +
      cal.trainingTotal +
      ', calibration ' +
      cal.n +
      '/' +
      cal.total +
      ', test ' +
      v.n +
      '/' +
      v.total +
      '.',
    'Calibration alone set the ' +
      (binary ? 'log-odds' : 'prediction') +
      ' update · intercept ' +
      fmt(c.intercept) +
      ', slope ' +
      fmt(c.slope) +
      '. A positive fitted slope required lower pooled error and four wins in five calibration folds. Otherwise only the intercept changed.',
    'Sites follow file order. Pooled results include all complete rows. Sites need 20 rows and five of each binary outcome. Bounds condition on the fits and assume independent rows. Small sites and correlation can distort them.',
    (cal.idsChecked && t.idsChecked && v.idsChecked
      ? 'Shared identifiers checked.'
      : 'Participant overlap checks incomplete.') +
      ' Verify site separation and comparable measurements. This is exploratory. Any further change needs fresh test sites.',
  ]
}
