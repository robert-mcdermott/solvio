import { csvCell } from './csv.ts'
import { parseTable, type Dataset } from './dataset.ts'
import { isMissing, measurement, statistics, type MissingRule } from './descriptive.ts'
import { snapshot } from './resultSummary.ts'

export const cohortExample = `Participant,Age (years),Baseline fatigue,Site,Week 4,Week 8,Week 12
P01,42,34,North,31,24,20
P02,65,52,South,46,,39
P03,54,49,South,42,37,30
P04,71,72,North,67,58,
P05,48,41,North,36,33,32
P06,59,54,South,51,50,46
P07,63,61,South,,54,49
P08,52,67,South,62,,
P09,45,47,North,46,39,40
P10,69,,North,62,53,47
P11,58,51,South,43,38,35
P12,72,77,South,,,
P13,47,59,North,51,,49
P14,60,48,South,45,40,38
P15,53,39,North,31,29,21
P16,66,57,South,54,46,
`
export const cohortFile = () => new File([cohortExample], 'synthetic-cohort.csv')
const example = parseTable(cohortExample, ',')
export function isCohortExample(t: Dataset) {
  return (
    t.rows.length === example.rows.length &&
    JSON.stringify(t.columns) === JSON.stringify(example.columns) &&
    JSON.stringify(t.rows) === JSON.stringify(example.rows)
  )
}
export function wantsCohort(text: string) {
  return /\b(table\s*1|baseline (?:balance|characteristics|comparisons?)|standardized (?:mean )?differences?|(?:missing(?:ness| data| measurements| scores| assessments)?|coverage) (?:by|across|over) (?:visits?|time|weeks?)|visit (?:coverage|missingness|patterns))\b/i.test(
    text,
  )
}
export type CohortPlan = {
  id: number
  by: number | null
  split: 'availability' | 'levels'
  numeric: number[]
  categories: number[]
  visits: number[]
  missing: MissingRule
}
export const exampleCohortPlan: CohortPlan = {
  id: 0,
  by: 6,
  split: 'availability',
  numeric: [1, 2],
  categories: [3],
  visits: [4, 5, 6],
  missing: 'common',
}
export type Cell = { n: number; value: number | null; sd: number | null }
export type BalanceRow = { label: string; level: string | null; a: Cell; b: Cell }
export type CohortFigure = {
  kind: 'cohort'
  total: number
  missing: MissingRule
  groups: { by: string; names: string[]; sizes: number[]; split: CohortPlan['split'] } | null
  balance: BalanceRow[]
  visits: string[]
  patterns: { mask: string; count: number }[]
}
export function smd({ level, a, b }: BalanceRow) {
  if (!a.n || !b.n || a.value === null || b.value === null) return null
  const numeric = level === null
  if (numeric && (a.sd === null || b.sd === null)) return null
  const x = numeric ? a.value : a.value / a.n,
    y = numeric ? b.value : b.value / b.n
  const variance = numeric ? (a.sd! ** 2 + b.sd! ** 2) / 2 : (x * (1 - x) + y * (1 - y)) / 2
  return variance > 0 ? (y - x) / Math.sqrt(variance) : null
}

export function cohortReview(t: Dataset, p: CohortPlan): CohortFigure {
  const { id, by, split, numeric, categories, visits, missing } = p
  const total = t.rows.length
  const baseline = [...numeric, ...categories]
  const fields = [id, ...baseline, ...visits]
  if (!t.columns[id]) throw Error('Choose a participant ID column.')
  if (baseline.length > 8 || visits.length > 8)
    throw Error('Select up to eight baseline variables and eight visits.')
  if (!baseline.length && !visits.length)
    throw Error('Choose baseline characteristics or visit measurements.')
  if (baseline.length && by === null) throw Error('Choose a comparison column for Table 1.')
  if (baseline.length && by !== null && !(split === 'availability' && visits.includes(by)))
    fields.push(by)
  if (
    fields.some((i) => !Number.isInteger(i) || !t.columns[i]) ||
    new Set(fields).size !== fields.length
  )
    throw Error('Use distinct fields. Only a follow-up measurement can also define the groups.')
  const ids = new Set<string>()
  const masks = new Map<string, number>()
  const labels = new Map<string, number>()
  const bins: string[][][] = [[], []]
  const absent = (s: string) => isMissing(s, missing)
  function check(row: string[], i: number, column: number) {
    if (absent(row[column])) return false
    if (measurement(row[column]) === null)
      throw Error(
        'Check ' +
          t.columns[column] +
          ' in data row ' +
          (i + 1) +
          '. Expected a number or missing marker.',
      )
    return true
  }
  t.rows.forEach((r, i) => {
    if (absent(r[id]) || ids.has(r[id]))
      throw Error(
        'Missing or repeated participant ID in data row ' +
          (i + 1) +
          '. Use one row per participant.',
      )
    ids.add(r[id])
    for (const c of numeric) check(r, i, c)
    if (visits.length) {
      const mask = visits.map((c) => (check(r, i, c) ? '1' : '0')).join('')
      masks.set(mask, (masks.get(mask) ?? 0) + 1)
    }
    if (baseline.length && by !== null) {
      let index: number
      if (split === 'availability') index = check(r, i, by) ? 0 : 1
      else {
        const label = r[by]
        if (absent(label))
          throw Error(
            'A group label is missing in data row ' +
              (i + 1) +
              '. Choose a fully recorded grouping column.',
          )
        if (label.length > 140) throw Error('Use group labels of up to 140 characters.')
        if (!labels.has(label)) labels.set(label, labels.size)
        index = labels.get(label)!
        if (index > 1) throw Error('Choose a column with exactly two groups.')
      }
      bins[index].push(r)
    }
  })
  const groups =
    baseline.length && by !== null
      ? {
          by: t.columns[by],
          split,
          names: split === 'availability' ? ['Recorded', 'Missing'] : [...labels.keys()],
          sizes: bins.map((b) => b.length),
        }
      : null
  if (groups && groups.sizes.includes(0))
    throw Error(
      'Both comparison groups need participants. Check the grouping column and missing markers.',
    )
  const balance: BalanceRow[] = []
  for (const c of baseline) {
    const values = bins.map((rows) => rows.map((r) => r[c]).filter((v) => !absent(v)))
    const label = t.columns[c]
    if (numeric.includes(c)) {
      const [a, b] = values.map((v) => {
        const s = v.length ? statistics(v.map(Number)) : null
        return { n: v.length, value: s?.mean ?? null, sd: s?.sampleSD ?? null }
      })
      balance.push({ label, level: null, a, b })
    } else {
      const levels = new Set(values.flat())
      if (!levels.size || levels.size > 8)
        throw Error('Choose a categorical field with 1 to 8 observed levels for ' + label + '.')
      for (const level of levels) {
        if (level.length > 180) throw Error('Use category labels of up to 180 characters.')
        const [a, b] = values.map((v) => ({
          n: v.length,
          value: v.filter((x) => x === level).length,
          sd: null,
        }))
        balance.push({ label, level, a, b })
      }
    }
  }
  return {
    kind: 'cohort',
    total,
    missing,
    groups,
    balance,
    visits: visits.map((c) => t.columns[c]),
    patterns: Array.from(masks, ([mask, count]) => ({ mask, count })).sort(
      (a, b) => b.count - a.count || (a.mask < b.mask ? 1 : -1),
    ),
  }
}
export function visitCounts(f: CohortFigure) {
  const count = (test: (mask: string) => boolean) =>
    f.patterns.reduce((n, p) => n + (test(p.mask) ? p.count : 0), 0)
  const rows = f.visits.map((label, i) => ({
    label,
    observed: count((m) => m[i] === '1'),
    missing: count((m) => m[i] === '0'),
    resumed: count((m) => i > 0 && m[i - 1] === '0' && m[i] === '1'),
  }))
  return {
    complete: count((m) => !m.includes('0')),
    none: count((m) => !m.includes('1')),
    trailing: count((m) => /^1+0+$/.test(m)),
    afterGap: count((m) => m.includes('01')),
    rows,
    measurements: {
      recorded: rows.reduce((sum, row) => sum + row.observed, 0),
      total: f.total * rows.length,
    },
  }
}
export const fmt = (v: number | null) => (v === null ? '—' : String(+v.toPrecision(5)))
export const rowName = (r: BalanceRow) => r.label + (r.level === null ? '' : ' · ' + r.level)
export function cellText(c: Cell, numeric: boolean) {
  if (!c.n) return 'Unavailable'
  return numeric
    ? fmt(c.value) + ' (' + fmt(c.sd) + ')'
    : c.value + ' (' + fmt((100 * c.value!) / c.n) + '%)'
}
export function cohortPoint(f: CohortFigure, index: number) {
  const v = visitCounts(f).rows[index]
  if (v)
    return {
      index,
      label: v.label,
      detail:
        v.observed +
        ' of ' +
        f.total +
        ' recorded · ' +
        v.missing +
        ' missing' +
        (index ? ' · ' + v.resumed + ' recorded after missing the previous measurement' : ''),
    }
  const row = f.balance[index - f.visits.length],
    g = f.groups!
  return {
    index,
    label: rowName(row),
    detail: [
      row.level === null ? 'Mean (SD)' : 'Count (%)',
      ...[row.a, row.b].map(
        (c, j) =>
          g.names[j] +
          ' ' +
          cellText(c, row.level === null) +
          ' · ' +
          c.n +
          '/' +
          g.sizes[j] +
          ' available',
      ),
      'SMD (second minus first) ' + fmt(smd(row)),
    ].join(' · '),
  }
}
export function cohortSummary(f: CohortFigure, synthetic: boolean) {
  const { groups: g, total, visits } = f
  const { complete, none, trailing, afterGap, rows } = visitCounts(f)
  const notes = [total + ' unique participants · missing rule ' + f.missing + '. No imputation.']
  if (visits.length)
    notes.push(
      complete +
        ' complete across selected visits, ' +
        none +
        ' without any scores, ' +
        trailing +
        ' missing only later scores, ' +
        afterGap +
        ' with a measurement after a gap. Missing scores do not establish dropout.',
    )
  if (rows.length > 1)
    notes.push(
      'Adjacent visits in chart order (missing at both / recorded after missing the prior visit) · ' +
        rows
          .slice(1)
          .map(
            (v, i) =>
              i + 1 + '→' + (i + 2) + ' = ' + (rows[i].missing - v.resumed) + ' / ' + v.resumed,
          )
          .join(', '),
    )
  if (g)
    notes.push(
      'Groups by ' +
        g.by +
        (g.split === 'availability' ? ' availability' : '') +
        ' · ' +
        g.names.map((n, i) => n + ' n=' + g.sizes[i]).join(' vs ') +
        '. SMD is second minus first, descriptive only. Dash means unavailable.',
    )
  const details = f.balance
    .map((_, i) => cohortPoint(f, visits.length + i))
    .map((p) => p.label + ' · ' + p.detail)
  const estimates = visits.length
    ? rows.map((v) => ({ label: v.label, value: v.missing }))
    : g!.names.map((label, i) => ({ label, value: g!.sizes[i] }))
  const partial = details.slice(0, 8)
  const room =
    3550 - notes.join('\n').length - estimates.reduce((n, r) => n + r.label.length + 12, 0)
  while (partial.length && partial.join('\n').length > Math.min(room, 1900)) partial.pop()
  if (partial.length < details.length)
    notes.push(
      'Summary shows ' +
        partial.length +
        ' of ' +
        details.length +
        ' baseline rows. Select a saved chart row for more detail.',
    )
  return snapshot(
    'Cohort review',
    visits.length ? 'Missing measurements by visit' : 'Participants by group',
    estimates,
    [...notes, ...partial],
    synthetic,
  )
}
export function cohortCsv(f: CohortFigure) {
  const g = f.groups
  const header = [
    'section',
    'field',
    'level',
    'group',
    'total',
    'observed',
    'missing',
    'mean',
    'sample_sd',
    'count',
    'percent',
    'smd_second_minus_first',
    'recorded_after_previous_gap',
    'missing_rule',
    'group_by',
    'split',
  ]
  const lines = [header.map(csvCell).join(',')]
  function add(values: (string | number | null)[]) {
    lines.push([...values, f.missing, g?.by ?? null, g?.split ?? null].map(csvCell).join(','))
  }
  if (g)
    for (const r of f.balance)
      [r.a, r.b].forEach((c, j) =>
        add([
          'baseline',
          r.label,
          r.level,
          g.names[j],
          g.sizes[j],
          c.n,
          g.sizes[j] - c.n,
          r.level === null ? c.value : null,
          c.sd,
          r.level === null ? null : c.value,
          r.level !== null && c.n ? (100 * c.value!) / c.n : null,
          j ? smd(r) : null,
          null,
        ]),
      )
  for (const [i, v] of visitCounts(f).rows.entries())
    add([
      'visit',
      v.label,
      null,
      null,
      f.total,
      v.observed,
      v.missing,
      null,
      null,
      v.missing,
      (100 * v.missing) / f.total,
      null,
      i ? v.resumed : null,
    ])
  for (const p of f.patterns)
    add([
      'pattern',
      'Visit order (R recorded, M missing)',
      p.mask.replaceAll('1', 'R').replaceAll('0', 'M'),
      null,
      f.total,
      null,
      null,
      null,
      null,
      p.count,
      (100 * p.count) / f.total,
      null,
      null,
    ])
  return lines.join('\r\n') + '\r\n'
}
