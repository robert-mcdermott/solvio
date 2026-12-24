import type { Dataset } from './dataset.ts'
import { isMissing, sum } from './descriptive.ts'
import type { ValidationTrace } from './factorValidation.ts'

type Rows = { rows: string[][]; aligned: ValidationTrace; original: ValidationTrace }
export type Performance = {
  total: number
  n: number
  observed: number
  predicted: number
  uncorrectedPrediction: number
  before: number
  after: number
}
type Field = {
  earlierMean: number
  testMean: number
  earlierMissing: number
  testMissing: number
  split?: number
  standardized?: number
}
type Site = Performance & { without: number }
export type Replication = {
  version: 1
  earlier: Performance
  test: Performance
  fields: Field[]
  sites: Site[]
  siteStatus: 'absent' | 'ambiguous' | 'missing' | 'sparse' | 'available' | 'single' | 'many'
  excluded?: { n: number; observed: number }
}

const average = (x: number[]) => sum(x) / x.length
export const brief = (x: number) => String(+x.toPrecision(4))
export const gain = (p: Performance) => p.before - p.after
export const bias = (p: Performance) => p.predicted - p.observed
export const share = (p: Performance) => (100 * p.n) / p.total

export function siteLabels(data: Dataset) {
  const candidates = data.columns.flatMap((name, i) =>
    /^(?:study|recruiting|research|clinical)?(?:site|hospital|institution|centre|center|clinic)(?:id|code|name)?$/i.test(
      name.replace(/[ _-]/g, ''),
    )
      ? [i]
      : [],
  )
  if (candidates.length !== 1)
    return { status: candidates.length ? ('ambiguous' as const) : ('absent' as const) }
  const labels = data.rows.map((r) => r[candidates[0]])
  if (labels.some((v) => isMissing(v, 'common'))) return { status: 'missing' as const }
  const unique = [...new Set(labels)]
  if (unique.length < 2) return { status: 'single' as const }
  if (unique.length > 12) return { status: 'many' as const }
  if (new Set(unique.map((v) => v.toLowerCase())).size !== unique.length)
    return { status: 'ambiguous' as const }
  return { status: 'available' as const, unique, groups: labels.map((v) => unique.indexOf(v) + 1) }
}

// Conditional on the already frozen predictions. No model candidate is
// refitted or chosen in these comparisons.
export function investigateReplication(b: Rows, c: Rows, source: Dataset, binary: boolean) {
  const score = (mse: number) => (binary ? mse : Math.sqrt(mse))
  const performance = (
    d: Rows,
    total: number,
    indices = d.aligned.actual.map((_, i) => i),
  ): Performance => {
    const mean = (v: number[]) => average(indices.map((i) => v[i]))
    return {
      total,
      n: indices.length,
      observed: mean(d.aligned.actual),
      predicted: mean(d.aligned.predictions),
      uncorrectedPrediction: mean(d.original.predictions),
      before: score(mean(d.original.errors)),
      after: score(mean(d.aligned.errors)),
    }
  }
  const earlier = performance(b, b.rows.length),
    test = performance(c, c.rows.length)
  const fields = [b.aligned.actual, ...b.aligned.fields].map((x, j): Field => {
    const y = j ? c.aligned.fields[j - 1] : c.aligned.actual
    const missing = (d: Rows) => d.rows.filter((r) => !r[j + 1]).length
    const summary = {
      earlierMean: average(x),
      testMean: average(y),
      earlierMissing: missing(b),
      testMissing: missing(c),
    }
    if (!j && !binary) return summary
    const cutoff = x.every((v) => v === 0 || v === 1)
      ? 0.5
      : [...x].sort((a, b) => a - b)[Math.ceil(x.length / 2) - 1]
    const low = x.filter((v) => v <= cutoff).length
    const left: number[] = [],
      right: number[] = []
    y.forEach((v, i) => (v <= cutoff ? left : right).push(i))
    if (Math.min(low, x.length - low, left.length, right.length) < 10) return summary
    // Apply B's stratum weights to the squared losses in C. For RMSE,
    // pool the weighted squares before taking each root.
    const standardized = (loss: number[]) => {
      const group = (idx: number[]) => average(idx.map((i) => loss[i]))
      return score(group(left) * (low / x.length) + group(right) * ((x.length - low) / x.length))
    }
    return {
      ...summary,
      split: cutoff,
      standardized: standardized(c.original.errors) - standardized(c.aligned.errors),
    }
  })
  const available = c.rows
    .filter((row) => row[1] && row.slice(2).some((s) => !s))
    .map((row) =>
      binary ? Number(['yes', '1', 'true', 'case'].includes(row[1].toLowerCase())) : Number(row[1]),
    )
  const labels = siteLabels(source)
  const report: Replication = {
    version: 1,
    earlier,
    test,
    fields,
    sites: [],
    siteStatus: labels.status,
    ...(available.length >= 10
      ? { excluded: { n: available.length, observed: average(available) } }
      : {}),
  }
  if (labels.groups) {
    const groups = labels.groups.filter((_, i) => c.rows[i].slice(1).every(Boolean))
    const indices = labels.unique.map((_, j) => groups.flatMap((v, i) => (v === j + 1 ? [i] : [])))
    // Suppress the entire breakdown if a small group could be reconstructed.
    if (
      indices.some((idx) => {
        const events = binary ? sum(idx.map((i) => c.aligned.actual[i])) : 0
        return idx.length < 30 || (binary && Math.min(events, idx.length - events) < 5)
      })
    )
      report.siteStatus = 'sparse'
    else {
      report.sites = indices.map((idx, j) => {
        const total = labels.groups.filter((g) => g === j + 1).length
        const others = groups.flatMap((g, i) => (g === j + 1 ? [] : [i]))
        return {
          ...performance(c, total, idx),
          without: gain(performance(c, c.rows.length - total, others)),
        }
      })
      return { report, groups: labels.groups }
    }
  }
  return { report }
}

export const siteReason = {
  absent: 'No site column was found.',
  ambiguous: 'The site columns or labels were ambiguous.',
  missing: 'Some site labels were missing.',
  single: 'Only one site was identified.',
  many: 'More than 12 sites were found.',
  sparse:
    'Site results withheld. Each site needs 30 complete rows and, for binary outcomes, five observations in each class.',
  available: '',
}

export function findings(r: Replication, names: string[], binary: boolean) {
  const { earlier: b, test: c, fields, sites } = r
  const gap = Math.abs(gain(b) - gain(c))
  const ordered = fields
    .flatMap((field, j) =>
      field.standardized === undefined
        ? []
        : [{ j, gain: field.standardized, delta: gap - Math.abs(gain(b) - field.standardized) }],
    )
    .sort((x, y) => y.delta - x.delta)
  const best = ordered[0]
  const display = (v: number) => (binary ? String(+(100 * v).toFixed(1)) + '%' : brief(v))
  const population =
    (binary
      ? 'The event rate was ' + display(b.observed) + ' in B and ' + display(c.observed) + ' in C. '
      : '') +
    (best && best.delta > 1e-9
      ? 'Matching B’s ' +
        (best.j === 0 ? 'outcome proportions' : names[best.j] + ' groups') +
        ' moved C’s estimated reduction from ' +
        brief(gain(c)) +
        ' to ' +
        brief(best.gain) +
        ' (B ' +
        brief(gain(b)) +
        '). This was the largest narrowing among ' +
        ordered.length +
        ' separate checks.'
      : ordered.length
        ? 'None of the ' + ordered.length + ' single-field comparisons narrowed the observed gap.'
        : 'Too few comparable observations to check population mix.')
  const j = fields.reduce((k, f, i) => (f.testMissing > fields[k].testMissing ? i : k), 0)
  const missing =
    c.n < c.total
      ? 'C excluded ' +
        (c.total - c.n) +
        ' of ' +
        c.total +
        ' rows. Missing values for “' +
        names[j] +
        '” affected ' +
        fields[j].testMissing +
        ' rows (B ' +
        fields[j].earlierMissing +
        '/' +
        b.total +
        ').' +
        (r.excluded
          ? ' Among ' +
            r.excluded.n +
            ' excluded rows with known outcomes, the mean was ' +
            display(r.excluded.observed) +
            ' versus ' +
            display(c.observed) +
            ' in scored rows.'
          : '')
      : 'C had no incomplete model rows.'
  const calibration =
    'In C the mean prediction was ' +
    display(c.uncorrectedPrediction) +
    ' before alignment and ' +
    display(c.predicted) +
    ' after, versus ' +
    display(c.observed) +
    ' observed. ' +
    'After alignment, predicted minus observed changed from ' +
    (binary ? brief(100 * bias(b)) + ' percentage points' : brief(bias(b))) +
    ' in B to ' +
    (binary ? brief(100 * bias(c)) + ' percentage points' : brief(bias(c))) +
    ' in C.'
  const flip = sites.findIndex((s) => s.without * gain(c) < 0)
  const site = sites.length
    ? 'Across ' +
      sites.length +
      ' sites the reduction ranged from ' +
      brief(Math.min(...sites.map(gain))) +
      ' to ' +
      brief(Math.max(...sites.map(gain))) +
      '. ' +
      (flip < 0
        ? 'No single omission reversed its sign.'
        : 'Omitting Site ' +
          (flip + 1) +
          ' reversed its sign (' +
          brief(sites[flip].without) +
          ').')
    : siteReason[r.siteStatus]
  const next =
    flip >= 0
      ? 'Check eligibility, measurement protocols and outcome frequency at Site ' +
        (flip + 1) +
        ' before attributing the difference to the mapping.'
      : share(b) - share(c) >= 10
        ? 'Check why ' + names[j] + ' was missing and who became ineligible for scoring.'
        : best && best.delta > 1e-9
          ? 'Compare recruitment and ascertainment across the ' +
            names[best.j] +
            ' groups on fresh data.'
          : 'Check collection methods and calibration in another independent sample.'
  return [population, missing, calibration, site, next]
}

export function replicationRequest(text: string) {
  if (
    /@|\b(?:without|skip|avoid|no|never|don’t|don't|do not)\s+(?:a |the |using )?(?:external|search\w*|pubmed|literature|papers?|web|publications?)\b/i.test(
      text,
    )
  )
    return false
  const context =
    /\b(?:(?:these|this|our|my|those|the) (?:unexpected |statistical |registered |cohort |validation )?(?:results?|findings?|checks?|patterns?|explanations?|differences?|hypotheses|analys[ie]s|model|estimates?)|cohorts?|replicat\w*|generali[sz]\w*|harmoni[sz]\w*|competing explanations?)\b/i.test(
      text,
    )
  if (
    context &&
    /\b(?:investigate|explain|why)\b/i.test(text) &&
    /\b(?:fail\w*|didn['’]t|did not|worse|revers\w*|unexpected)\b/i.test(text)
  )
    return true
  const evidence =
    /\b(?:pubmed|literature|published|papers?|publications?|external evidence|other studies|research report)\b/i.test(
      text,
    )
  return (
    context &&
    evidence &&
    /\b(?:investigate|explain|compare|assess|evaluate|explore|relate|support|review|search|check|find|why|how|what|report|evidence)\b/i.test(
      text,
    )
  )
}
