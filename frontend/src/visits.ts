import { coefficients, type Correlation } from './correlation.ts'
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

export type Profile = {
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

export async function hash(text: string) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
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
