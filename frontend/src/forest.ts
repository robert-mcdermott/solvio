import { parseTable, type Dataset } from './dataset.ts'
import { measurement, isMissing } from './descriptive.ts'
import { csvCell } from './csv.ts'

export const exampleStudies = `Study,Source,N,Measure,Estimate,Lower,Upper,Confidence
Alder 2020,Fictional report A · Table 2,186,RR,0.71,0.49,1.03,95
Birch 2021,Fictional report B · Figure 1,314,RR,0.82,0.69,0.97,95
Cedar 2022,Fictional report C · Table 3,126,RR,1.08,0.77,1.51,95
Elm 2023,Fictional report D · Table 1,220,RR,0.64,0.48,0.86,95
Juniper 2024,Fictional report E · Appendix,98,RR,0.95,0.57,1.58,95
Maple 2025,Fictional report F · Table 2,274,RR,0.88,0.70,1.11,95
Willow 2025,Fictional report G · Abstract,83,RR,0.76,,,95
`
const fixture = parseTable(exampleStudies, ',')
export function isStudyExample(table: Dataset) {
  return (
    table.rows.length === fixture.rows.length &&
    JSON.stringify(table.columns) === JSON.stringify(fixture.columns) &&
    JSON.stringify(table.rows) === JSON.stringify(fixture.rows)
  )
}
export const measures = {
  RR: 'Risk ratio',
  OR: 'Odds ratio',
  HR: 'Hazard ratio',
  MD: 'Mean difference',
  SMD: 'Standardized mean difference',
}
export type Measure = keyof typeof measures
export const fields = {
  study: 'Study',
  estimate: 'Estimate',
  lower: 'Lower bound',
  upper: 'Upper bound',
  source: 'Source',
  size: 'Sample size',
  measure: 'Measure',
  level: 'Confidence level',
}
type Role = keyof typeof fields
export const roles = Object.keys(fields) as Role[]
export const optional = new Set<Role>(['source', 'size', 'measure', 'level'])
export type ForestPlan = {
  columns: Record<Role, number>
  outcome: string
  comparison: string
  measure: Measure | ''
  level: string
  units: string
}
export type Study = {
  row: number
  study: string
  source: string
  size: number | null
  values: [number, number, number] | null
  issue: string
}
type Review = { plan: ForestPlan; studies: Study[]; sha256: string | null; synthetic: boolean }
export type ForestReport = Review & { schema: 'solvio.forest.v1'; omitted: number[] }
export const wantsForest = (question: string) => /\bforest[ -]?plots?\b/i.test(question)
export const ratio = (m: ForestPlan['measure']) => m === 'RR' || m === 'OR' || m === 'HR'
const clean = (value: string) => value.toLowerCase().replace(/[ _%.-]/g, '')
const measureName = (s: string) => s.toLowerCase().replace(/[ _]+/g, ' ')
const known = (s: string) =>
  (Object.keys(measures) as Measure[]).find(
    (k) => measureName(s) === measureName(k) || measureName(s) === measureName(measures[k]),
  )
const levelOf = (value: string) => value.replace(/\s*%$/, '')
const aliases: Record<Role, string[]> = {
  study: ['study', 'studyid', 'label', 'trial', 'author', 'citation'],
  estimate: ['estimate', 'pointestimate', 'effect', 'effectsize', 'effectestimate'],
  lower: ['lower', 'low', 'cilow', 'lcl', 'lowerbound', 'lowerci', 'cilower', 'lci'],
  upper: ['upper', 'high', 'cihigh', 'ucl', 'upperbound', 'upperci', 'ciupper', 'uci'],
  source: ['source', 'reference', 'doi', 'pmid'],
  size: ['n', 'samplesize', 'participants', 'totaln'],
  measure: ['measure', 'effectmeasure', 'metric'],
  level: ['level', 'confidence', 'confidencelevel', 'cilevel'],
}
function suggestColumns(table: Dataset) {
  return Object.fromEntries(
    roles.map((key) => {
      const indices = table.columns.flatMap((name, i) => {
        const label = clean(name)
        const normalized =
          key === 'upper' || key === 'lower' ? label.replace(/90|95|99/, '') : label
        return aliases[key].includes(normalized) || (key === 'estimate' && known(name)) ? [i] : []
      })
      return [key, indices.length === 1 ? indices[0] : -1]
    }),
  ) as ForestPlan['columns']
}
export function initialPlan(table: Dataset, example = false): ForestPlan {
  const columns = suggestColumns(table)
  const unique = (i: number) => new Set(table.rows.map((row) => row[i]))
  const header = table.columns[columns.estimate] ?? ''
  const measure =
    known(header) ??
    (columns.measure >= 0 && unique(columns.measure).size === 1
      ? known(table.rows[0][columns.measure])
      : undefined)
  const level =
    columns.level >= 0 && unique(columns.level).size === 1
      ? levelOf(table.rows[0][columns.level])
      : ''
  return {
    columns,
    measure: measure ?? '',
    level: ['90', '95', '99'].includes(level) ? level : '',
    outcome: example ? 'Moderate or severe fatigue at week 12' : '',
    comparison: example ? 'Exercise program vs usual care' : '',
    units: '',
  }
}

const printable = (s: string, n: number) =>
  typeof s === 'string' &&
  s.trim().length > 0 &&
  s.length <= n &&
  !/[\p{Cc}\p{Cf}\p{Cs}\uFFFE\uFFFF]/u.test(s)
export function planIssue(table: Dataset, plan: ForestPlan) {
  if (table.rows.length > 100) return 'Choose a table with up to 100 study estimates.'
  const { columns, measure, level } = plan
  if (
    !columns ||
    Object.keys(columns).length !== roles.length ||
    roles.some(
      (key) =>
        !Number.isInteger(columns[key]) ||
        columns[key] < (optional.has(key) ? -1 : 0) ||
        columns[key] >= table.columns.length,
    )
  )
    return 'Choose study, estimate and both interval columns.'
  const mapped = roles.map((k) => columns[k]).filter((i) => i >= 0)
  if (mapped.length !== new Set(mapped).size) return 'Choose a different column for each field.'
  if (typeof measure !== 'string' || !Object.hasOwn(measures, measure))
    return 'Choose the reported effect measure.'
  for (const key of ['measure', 'level'] as const) {
    if (
      columns[key] === -1 &&
      table.columns.some((name) => aliases[key].includes(clean(name)) && clean(name) !== 'level')
    )
      return (
        'Map the reported ' + fields[key].toLowerCase() + ' column so each study can be checked.'
      )
  }
  const header = known(table.columns[columns.estimate])
  if (header && header !== measure) return 'The estimate column names a different measure.'
  if (!['90', '95', '99'].includes(level))
    return 'Choose the confidence level reported in the studies.'
  for (const i of [columns.lower, columns.upper]) {
    const declared =
      table.columns[i].match(/(\d+(?:\.\d+)?)\s*%/)?.[1] ??
      table.columns[i].match(/(?:^|\D)(90|95|99)(?!\d)/)?.[1]
    if (declared && declared !== level)
      return 'The interval headers disagree with the selected confidence level.'
  }
  if (!printable(plan.outcome, 80) || !printable(plan.comparison, 80))
    return 'Describe the outcome, time point and comparison in up to 80 characters each.'
  if (measure === 'MD' ? !printable(plan.units, 24) : plan.units !== '')
    return 'Enter the common unit for the mean difference.'
}

export function reviewStudies(table: Dataset, plan: ForestPlan, synthetic: boolean): Review {
  const error = planIssue(table, plan)
  if (error) throw Error(error)
  const c = plan.columns
  const labels = table.rows.map((r) => r[c.study].toLowerCase())
  const studies = table.rows.map((r, i): Study => {
    const study = r[c.study],
      source = c.source < 0 ? '' : r[c.source],
      n = c.size < 0 ? '' : r[c.size]
    const size = isMissing(n, 'common') ? null : measurement(n)
    const raw = [r[c.estimate], r[c.lower], r[c.upper]]
    const values = raw.map(measurement)
    function check() {
      if (!printable(study, 100) || isMissing(study, 'common'))
        return 'Missing or invalid study label'
      if (labels.indexOf(labels[i]) !== labels.lastIndexOf(labels[i])) return 'Repeated study label'
      if (c.source >= 0 && (!printable(source, 240) || isMissing(source, 'common')))
        return 'Missing or invalid source'
      if (c.measure >= 0 && known(r[c.measure]) !== plan.measure)
        return 'Different or unknown measure'
      if (c.level >= 0 && levelOf(r[c.level]) !== plan.level)
        return 'Different or unknown confidence level'
      if (!isMissing(n, 'common') && (size === null || !Number.isSafeInteger(size) || size < 1))
        return 'Invalid sample size'
      if (raw.some((x) => isMissing(x, 'common'))) return 'Missing estimate or interval'
      const [point, lo, hi] = values
      if (point === null || lo === null || hi === null) return 'Invalid numeric value'
      if (ratio(plan.measure) && Math.min(point, lo, hi) <= 0) return 'Ratios must be positive'
      if (!(lo < hi)) return 'Bounds must be in increasing order'
      if (point < lo || point > hi) return 'Estimate outside interval'
      return ''
    }
    const issue = check()
    return {
      row: i + 1,
      study: printable(study, 100) ? study : '',
      source: printable(source, 240) ? source : '',
      size: size !== null && Number.isSafeInteger(size) && size > 0 ? size : null,
      values: issue ? null : (values as Study['values']),
      issue,
    }
  })
  return { plan, studies, synthetic, sha256: table.sha256 }
}

export function reportFor(review: Review, omitted: number[]): ForestReport {
  return {
    schema: 'solvio.forest.v1',
    ...review,
    omitted: review.studies.filter((s) => s.values && omitted.includes(s.row)).map((s) => s.row),
  }
}
export function verifyReport(table: Dataset, text: string, example: boolean) {
  if (text.length > 512000) throw Error('Choose a forest plot JSON under 500 KiB.')
  const raw = JSON.parse(text)
  if (!table.sha256 || raw?.sha256 !== table.sha256)
    throw Error('The table fingerprint differs or is unavailable.')
  const p = raw.plan as ForestPlan
  if (
    !p ||
    !Array.isArray(raw.omitted) ||
    raw.omitted.length > 100 ||
    typeof raw.synthetic !== 'boolean' ||
    (example && !raw.synthetic)
  )
    throw Error('Invalid forest plot report.')
  const plan: ForestPlan = {
    columns: Object.fromEntries(roles.map((k) => [k, p.columns?.[k]])) as ForestPlan['columns'],
    measure: p.measure,
    level: p.level,
    outcome: p.outcome,
    comparison: p.comparison,
    units: p.units,
  }
  const checked = reportFor(reviewStudies(table, plan, raw.synthetic), raw.omitted)
  if (JSON.stringify(checked) !== JSON.stringify(raw))
    throw Error('The saved settings or results differ. Use the original JSON.')
  return checked
}
export function included(report: ForestReport) {
  return report.studies.filter(
    (s): s is Study & { values: [number, number, number] } =>
      !!s.values && !report.omitted.includes(s.row),
  )
}
export function auditCSV(report: ForestReport) {
  const { plan } = report
  return (
    [
      [
        'Input SHA-256',
        'Example',
        'Row',
        'Study',
        'Source',
        'Outcome',
        'Comparison',
        'Selected measure',
        'Units',
        'Selected confidence (%)',
        'N',
        'Estimate',
        'Lower',
        'Upper',
        'Status',
      ],
      ...report.studies.map((s) => [
        report.sha256,
        report.synthetic ? 'Synthetic' : '',
        s.row,
        s.study,
        s.source,
        plan.outcome,
        plan.comparison,
        plan.measure,
        plan.units,
        plan.level,
        s.size,
        ...(s.values ?? [null, null, null]),
        s.issue || (report.omitted.includes(s.row) ? 'Omitted by reviewer' : 'Shown'),
      ]),
    ]
      .map((row) => row.map(csvCell).join(','))
      .join('\r\n') + '\r\n'
  )
}

// Coordinates stay in original units outside the plotting transform.
export function forestScale(report: ForestReport) {
  return studyScale(report.plan.measure, included(report))
}
export function studyScale(measure: ForestPlan['measure'], rows: { values: number[] }[]) {
  const log = ratio(measure),
    ref = log ? 1 : 0
  const transform = (n: number) => (log ? Math.log(n) : n)
  const values = rows.flatMap((s) => s.values.map(transform))
  if (!values.length) throw Error('Select at least one study.')
  const min = Math.min(0, ...values),
    max = Math.max(0, ...values)
  if (!(max > min)) throw Error('The selected range cannot be displayed.')
  const pad = (max - min) * 0.07
  const position = (n: number) => (transform(n) - min + pad) / (max - min + 2 * pad)
  const ticks = [ref]
  for (const side of [-1, 1]) {
    const limit = side < 0 ? min : max
    if (Math.abs(limit) < (max - min) * 0.15) continue
    const count = Math.abs(limit) > (max - min) * 0.65 ? 3 : 2
    for (let k = 1; k <= count; k++) {
      const step = (limit * k) / count
      const raw = log ? Math.exp(step) : step
      const value =
        [1, 2, 3, 4, 6, 9, 12, 15]
          .map((digits) => Number(raw.toPrecision(digits)))
          .find((n) => Math.abs(position(n) - position(raw)) < 0.035) ?? raw
      if (ticks.every((t) => Math.abs(position(value) - position(t)) > 0.14)) ticks.push(value)
    }
  }
  return { log, ref, position, ticks: ticks.sort((a, b) => a - b) }
}
