import { samplePrefix } from './samplePrefix.ts'
import { csvCell } from './csv.ts'
import type { Dataset } from './dataset'
import { boundedMeasurement, isMissing, statistics } from './descriptive.ts'
import { average, variance, twoSidedT, adjustP } from './expressionStats.ts'

export type Arm = 'A' | 'B' | '-'
export type SampleQC = {
  group: 'A' | 'B'
  observed: number
  quartiles: [number, number, number] | null
}
export type Protein = {
  name: string
  a: number
  b: number
  mean: number
  effect: number
  p: number
  adjusted: number
}
export type ProteinFigure = {
  kind: 'proteomics'
  recheck?: { input: string; id: number; groups: Arm[]; selected: number }
  initial: number
  total: number
  tested: number
  qc: SampleQC[]
  proteins: Protein[]
}
export const proteinExample = [
  'Protein,A1,A2,A3,A4,B1,B2,B3,B4',
  ...Array.from({ length: 80 }, (_, i) =>
    [
      'PG-' + String(i + 1).padStart(3, '0'),
      ...Array.from({ length: 8 }, (_, j) => {
        if ((i * 7 + j * 13) % 37 === 0 || (j === 7 && i % 4 === 0) || (i === 2 && j < 3)) return ''
        return (
          17 +
          (i % 12) +
          0.5 * Math.sin((i + 1) * (j + 2)) +
          (j >= 4 && i % 5 === 0 ? (i % 2 ? -1.8 : 2.3) : 0)
        ).toFixed(3)
      }),
    ].join(','),
  ),
].join('\n')

// Index observed cells once so changing assignments does not reparse the matrix
// or fit any tests before the researcher confirms the design.
export function intensityColumns(table: Dataset) {
  return table.columns.map((name, col) => {
    const present = new Uint8Array(table.rows.length)
    let observed = 0,
      zeros = 0,
      invalid = 0
    for (const [i, row] of table.rows.entries()) {
      const text = row[col]
      if (isMissing(text, 'common')) continue
      const n = boundedMeasurement(text, 17)
      if (n === null || Math.abs(n) > 1000) {
        invalid ||= i + 1
        continue
      }
      present[i] = 1
      observed++
      if (n === 0) zeros++
    }
    return { name, present, observed, zeros, invalid }
  })
}

type Intensities = ReturnType<typeof intensityColumns>

// Keep assignments local. Only propose a complete, directed pair of numbered
// sample sets. Missing or invalid siblings must never silently disappear.
export function proteinPlan(
  question: string,
  columns: Intensities,
  id: number,
): { message: string; groups?: Arm[] } | undefined {
  const text = question.toLowerCase().replace(/\s+/g, ' ').trim()
  if (!/\b(?:vs|versus|minus|reference|comparison|compared (?:to|with)|against)\b/.test(text))
    return
  const clarify = {
    message:
      'Choose the reference (A) and comparison (B) below. I could not match one complete, unambiguous pair of numbered sample sets.',
  }
  if (
    /\b(?:not|except|excluding|exclude|ignore|instead|or|paired|adjust|adjusted|without|omit|don’t|don't)\b/.test(
      text,
    )
  )
    return clarify
  const normalized = text
    .replace(
      /^(?:\/proteomics\s+)?(?:please )?(?:compare |plot |show |test |calculate )?(?:normalized )?(?:protein (?:abundance|intensities)|proteomics)(?: (?:in|for|between))?[, :]+/,
      '',
    )
    .replace(/[.!?]$/, '')
    .replace(/^use /, '')
  const direct = normalized.split(/ (?:vs\.?|versus|minus|compared (?:to|with)|against) /)
  const roles = normalized.match(
    /^(.+?) as (reference|comparison) and (.+?) as (reference|comparison)$/,
  )
  let reference: string, comparison: string
  if (roles && roles[2] !== roles[4] && direct.length === 1) {
    ;[reference, comparison] =
      roles[2] === 'reference' ? [roles[1], roles[3]] : [roles[3], roles[1]]
  } else if (!roles && direct.length === 2) {
    ;[comparison, reference] = direct
  } else return clarify

  const complete = samplePrefixes(columns, id)
  const prefixes = columns.map(({ name }) => samplePrefix(name))
  function resolve(label: string) {
    const matches = prefixes.filter((prefix) => {
      const name = prefix?.toLowerCase().replace(/[._ -]$/, '')
      return name === label || name?.endsWith('.' + label)
    })
    if (new Set(matches).size !== 1) return
    return complete.find(
      ([prefix, indices]) => prefix === matches[0] && indices.length === matches.length,
    )
  }
  const a = resolve(reference),
    b = resolve(comparison)
  if (!a || !b || a === b) return clarify
  return {
    groups: columns.map((_, i) => (a[1].includes(i) ? 'A' : b[1].includes(i) ? 'B' : '-')),
    message:
      'Proposed from your question · B (' +
      b[0] +
      '…) minus A (' +
      a[0] +
      '…). Check the direction and sample assignments before confirming.',
  }
}

// Never infer treatment or independence from the order of the columns.
export function samplePrefixes(columns: Intensities, id: number) {
  const prefixes = new Map<string, number[]>()
  columns.forEach(({ name, invalid, observed }, i) => {
    if (i === id || invalid || !observed) return
    const prefix = samplePrefix(name)
    if (!prefix) return
    const group = prefixes.get(prefix) ?? []
    group.push(i)
    prefixes.set(prefix, group)
  })
  return [...prefixes].filter(([, cols]) => cols.length >= 2)
}

export function intensityCoverage(columns: Intensities, groups: Arm[]) {
  const rows = columns[0].present.length
  const a = new Uint8Array(rows),
    b = new Uint8Array(rows)
  let zeros = 0
  for (const [i, group] of groups.entries()) {
    if (group === '-') continue
    const col = columns[i]
    if (col.invalid)
      return {
        error: 'Check normalized log₂ values in ' + col.name + ', data row ' + col.invalid + '.',
      }
    const counts = group === 'A' ? a : b
    for (let j = 0; j < rows; j++) counts[j] += col.present[j]
    zeros += col.zeros
  }
  let enough = 0,
    onlyA = 0,
    onlyB = 0,
    neither = 0
  for (let j = 0; j < rows; j++) {
    if (a[j] >= 2 && b[j] >= 2) enough++
    else if (a[j] === 0 && b[j] === 0) neither++
    else if (!b[j]) onlyA++
    else if (!a[j]) onlyB++
  }
  return { enough, onlyA, onlyB, neither, zeros }
}

export function compareProteins(table: Dataset, id: number, groups: Arm[]) {
  if (
    !table.columns[id] ||
    groups.length !== table.columns.length ||
    groups[id] !== '-' ||
    groups.some((g) => !['-', 'A', 'B'].includes(g))
  )
    throw Error('Review the ID and sample columns.')
  const samples = groups.flatMap((group, col) =>
    group === '-' ? [] : [{ group, col, values: [] as number[] }],
  )
  if (['A', 'B'].some((g) => samples.filter((s) => s.group === g).length < 2))
    throw Error('Choose at least two independent biological samples in each group.')
  const seen = new Set<string>()
  const proteins: Protein[] = []
  const skipped: { name: string; a: number; b: number; reason: string }[] = []
  for (const [index, row] of table.rows.entries()) {
    const name = row[id]
    if (
      !name ||
      isMissing(name, 'common') ||
      name.length > 120 ||
      /[\p{Cc}\p{Cf}]/u.test(name) ||
      seen.has(name)
    )
      throw Error(
        'Data row ' +
          (index + 1) +
          ' needs a unique protein or protein group ID of up to 120 characters.',
      )
    seen.add(name)
    const observed = { A: [] as number[], B: [] as number[] }
    for (const s of samples) {
      const text = row[s.col]
      if (isMissing(text, 'common')) continue
      const x = boundedMeasurement(text, 17)
      if (x === null || Math.abs(x) > 1000)
        throw Error(
          'Check normalized log₂ values in ' +
            table.columns[s.col] +
            ', data row ' +
            (index + 1) +
            '. Use blank, NA, N/A or null for missing values.',
        )
      observed[s.group].push(x)
      s.values.push(x)
    }
    const { A, B } = observed
    const a = A.length,
      b = B.length
    if (a < 2 || b < 2) {
      skipped.push({ name, a, b, reason: 'Fewer than two observations in a group' })
      continue
    }
    const va = Math.min(...A) === Math.max(...A) ? 0 : variance(A) / a
    const vb = Math.min(...B) === Math.max(...B) ? 0 : variance(B) / b
    const se = Math.sqrt(va + vb)
    const ma = average(A),
      mb = average(B)
    if (se <= 10 * Number.EPSILON * Math.max(Math.abs(ma), Math.abs(mb))) {
      skipped.push({ name, a, b, reason: 'Insufficient variation' })
      continue
    }
    const df = 1 / ((va / (va + vb)) ** 2 / (a - 1) + (vb / (va + vb)) ** 2 / (b - 1))
    const effect = mb - ma
    proteins.push({
      name,
      a,
      b,
      mean: (ma + mb) / 2,
      effect,
      p: twoSidedT(effect / se, df),
      adjusted: 1,
    })
  }
  const adjusted = adjustP(
    proteins.map((r) => r.p),
    'BH',
  )
  proteins.forEach((r, i) => {
    r.adjusted = adjusted[i]
  })
  proteins.sort((x, y) => x.p - y.p)
  const qc = samples.map(({ group, values }): SampleQC => {
    const s = values.length ? statistics(values) : null
    return { group, observed: values.length, quartiles: s ? [s.q1, s.median, s.q3] : null }
  })
  return {
    qc,
    proteins,
    total: table.rows.length,
    skipped,
    labels: samples.map((s) => table.columns[s.col]),
  }
}

export type ProteinReport = ReturnType<typeof compareProteins>
export function proteinFigure(r: ProteinReport, index: number): ProteinFigure {
  const proteins = r.proteins.slice(0, 500)
  if (index >= 500) proteins[499] = r.proteins[index]
  return {
    kind: 'proteomics',
    initial: Math.min(index, 499),
    total: r.total,
    tested: r.proteins.length,
    qc: r.qc,
    proteins,
  }
}
export function proteinInterpretation(p: Protein) {
  const direction =
    p.effect === 0
      ? 'equal in both groups'
      : p.effect > 0
        ? 'higher in B than A'
        : 'lower in B than A'
  const evidence =
    p.adjusted <= 0.05
      ? 'The difference met the BH adjusted p ≤ 0.05 threshold.'
      : 'The difference did not meet the BH adjusted p ≤ 0.05 threshold. This does not establish equivalence.'
  return (
    'Mean log₂ intensity was ' +
    direction +
    '. ' +
    evidence +
    ' Missing measurements can bias this comparison.'
  )
}

export function proteinDetail(r: Protein) {
  const fmt = (n: number) => String(+n.toPrecision(5))
  return (
    'B − A · log₂ difference ' +
    fmt(r.effect) +
    ' · mean of group means ' +
    fmt(r.mean) +
    ' · observed A/B ' +
    r.a +
    '/' +
    r.b +
    ' · Welch p ' +
    fmt(r.p) +
    ' · BH adjusted p ' +
    fmt(r.adjusted)
  )
}
export function proteinCSV(r: ProteinReport) {
  return [
    [
      'Protein',
      'Observed A',
      'Observed B',
      'Mean of group log2 means',
      'Mean log2 B minus A',
      'Welch p',
      'BH adjusted p',
      'Exclusion',
    ],
    ...r.proteins.map((p) => [p.name, p.a, p.b, p.mean, p.effect, p.p, p.adjusted, '']),
    ...r.skipped.map((p) => [p.name, p.a, p.b, null, null, null, null, p.reason]),
  ]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}
export function sampleCSV(r: ProteinReport) {
  return [
    ['Sample', 'Group', 'Observed', 'Missing', 'Q1', 'Median', 'Q3'],
    ...r.qc.map((q, i) => [
      r.labels[i],
      q.group,
      q.observed,
      r.total - q.observed,
      ...(q.quartiles ?? [null, null, null]),
    ]),
  ]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}
