import type { EngineProfile } from './runner'
import { correlate, coefficients, type Correlation } from './correlation.ts'
import { isMissing } from './descriptive.ts'
import type { Dataset } from './dataset'

export const repeatSample = `Participant,Activity (min),Survey score
P01,5,60
P02,15,53
P03,22,43
P04,25,38
P05,33,36
P06,39,27
P01,55,95
P02,65,89
P03,72,80
P04,75,76
P05,83,74
P06,89,68
P01,10,62
P03,43,57
P04,40,54
P05,48,NA
P06,,33
`

export type Profile = EngineProfile & {
  profile: string
  code: string
  script: string
  image: string
  lock: string
  architecture: string
  python: string
  limits: string[]
  libraries: Record<string, string>
}
type Pair = [number | null, number | null]
type Output = { means: [number, number, number, number][]; pooled: Pair; participants: Pair }
export type VisitArtifact = {
  job: string
  profile: Profile
  id: number
  sha256: string
  output: Output
  timestamp: string
}

export function projectVisits(table: Dataset, data: Correlation, id: number) {
  const { report, points } = data
  if (!table.columns[id] || [report.column.position, report.yColumn.position].includes(id + 1))
    throw Error('Choose a separate participant column.')
  if (points.length > 2000) throw Error('This pilot supports up to 2,000 complete visits.')
  const keys = new Map<string, number>()
  const visits: number[][] = []
  const rows = points.map(({ row, x, y }) => {
    const value = table.rows[row - 1][id]
    if (isMissing(value, report.missingRule))
      throw Error('Missing participant in data row ' + row + '. Every complete pair needs an ID.')
    if (!keys.has(value)) {
      keys.set(value, keys.size + 1)
      visits.push([])
    }
    const key = keys.get(value)!
    visits[key - 1].push(row)
    return [key, x, y]
  })
  if (keys.size < 2 || keys.size === points.length)
    throw Error('Choose at least two participants with at least one repeated visit.')
  return { data: JSON.stringify(rows), visits }
}

export async function hash(text: string | ArrayBuffer) {
  const bytes = await crypto.subtle.digest(
    'SHA-256',
    typeof text === 'string' ? new TextEncoder().encode(text) : text,
  )
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('')
}

export function participantPlot(
  source: Correlation,
  output: Output,
  visits: number[][],
): Correlation {
  const fail = () => {
    throw Error('Python and browser checks disagree. No result was added.')
  }
  if (output.means.length !== visits.length) fail()
  const points = output.means.map(([row, n, x, y], i) => {
    if (row !== i + 1 || n !== visits[i].length || !Number.isFinite(x) || !Number.isFinite(y))
      fail()
    return { row, x, y }
  })
  const summary = coefficients(points)
  function check(actual: Pair, expected: ReturnType<typeof coefficients>) {
    if (!Array.isArray(actual) || actual.length !== 2) fail()
    ;[expected.pearson, expected.spearman].forEach((value, i) => {
      const v = actual[i]
      if (
        value !== v &&
        (value === null || v === null || !Number.isFinite(v) || Math.abs(value - v) > 1e-8)
      )
        fail()
    })
  }
  check(output.pooled, source.report)
  check(output.participants, summary)
  const r = source.report
  return {
    points,
    excluded: { missingXOnly: [], missingYOnly: [], missingBoth: [] },
    report: {
      ...r,
      ...summary,
      column: { ...r.column, name: 'Mean ' + r.column.name },
      yColumn: { ...r.yColumn, name: 'Mean ' + r.yColumn.name },
      observed: points.length,
      missing: 0,
      missingXOnly: 0,
      missingYOnly: 0,
      missingBoth: 0,
      input: { ...r.input, sha256: null, rows: points.length, columns: 2 },
    },
  }
}

export type Run = {
  key: string
  state:
    | 'queued'
    | 'running'
    | 'completed'
    | 'interrupted'
    | 'failed'
    | 'canceled'
    | 'expired'
    | 'changed'
  table: string
  pairs: number
  created: number
  expires: number
  finished: number | null
}
export type Completed = Run & {
  profile: Profile
  sha256: string
  output: Output
  selection: {
    table: string
    x: number
    y: number
    participant: number
    missing: 'blank' | 'common'
    unit: string
    yUnit: string
  }
}
export function visitSelection(table: Dataset, data: Correlation, participant: number) {
  if (!table.sha256) throw Error('Use HTTPS or localhost to verify the input file.')
  const r = data.report
  return {
    table: table.sha256,
    x: r.column.position - 1,
    y: r.yColumn.position - 1,
    participant,
    missing: r.missingRule,
    unit: r.column.unit,
    yUnit: r.yColumn.unit,
  }
}
export async function restoreVisit(table: Dataset, run: Completed) {
  if (
    run.state !== 'completed' ||
    !run.finished ||
    !table.sha256 ||
    run.table !== table.sha256 ||
    run.selection.table !== table.sha256
  )
    throw Error('Choose the original table. The file fingerprint must match this run.')
  const { x, y, participant, missing, unit, yUnit } = run.selection
  const data = correlate(table, x, y, missing, unit, yUnit)
  const input = projectVisits(table, data, participant)
  if (
    (await hash(input.data)) !== run.sha256 ||
    (await hash(run.profile.code)) !== run.profile.script ||
    run.pairs !== data.points.length
  )
    throw Error('Unable to verify the input or script for this run.')
  participantPlot(data, run.output, input.visits)
  const artifact: VisitArtifact = {
    job: run.key,
    profile: run.profile,
    id: participant,
    sha256: run.sha256,
    output: run.output,
    timestamp: new Date(run.finished * 1000).toISOString(),
  }
  return { data, artifact }
}

export type Restored = Awaited<ReturnType<typeof restoreVisit>>
