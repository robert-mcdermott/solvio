import { csvCell } from './csv.ts'
import type { ReviewTable } from './reviewTable'

export type Breakdown = {
  resolutions: Partial<Record<'deferred' | 'inclusion' | 'reason', number>>
  exclusions: Record<string, number>
  holds: Partial<Record<'both' | 'decision' | 'text', number>>
}

export type ScreeningCounts = {
  total: number
  included: number
  resolved: number
  rounds?: readonly unknown[]
  records?: number
  conflicts?: number
  excluded?: number
  flow?: Breakdown
}

const labels = {
  screened: 'Screened entries',
  repeated: 'Repeated entries',
  distinct: 'Distinct PMIDs',
  excluded: 'Excluded',
  held: 'Held out',
  eligible: 'Eligible papers',
  unselected: 'Eligible, unselected',
  selected: 'Selected for synthesis',
  missing: 'No passage selected',
  covered: 'With selected passages',
}
export type Branch = keyof typeof labels
export const resolutions = {
  deferred: 'Deferred by either reviewer',
  inclusion: 'Inclusion disagreement',
  reason: 'Exclusion reasons differed',
}
export const holds = {
  decision: 'Different decisions',
  text: 'Different titles or excerpts',
  both: 'Both differences',
}

type Detail = [string, number]
export type Metric = {
  id: Branch
  label: string
  count: number
  details: Detail[]
  unit: 'entries' | 'PMIDs'
}
export type Stage = { main: Metric; branches: Metric[] }
export type Flow = { screenings: number; stages: Stage[] }

function metric(
  id: Branch,
  count: number,
  details: Detail[] = [],
  unit: Metric['unit'] = 'PMIDs',
): Metric {
  return { id, label: labels[id], count, details, unit }
}

function breakdown(
  count: number,
  values?: Record<string, number>,
  labels?: Record<string, string>,
): Detail[] {
  if (!values) return []
  const rows = Object.entries(values)
  if (
    rows.some(([, n]) => !Number.isSafeInteger(n) || n < 1) ||
    rows.reduce((sum, [, n]) => sum + n, 0) !== count
  )
    return []
  return rows.sort(([a], [b]) => a.localeCompare(b)).map(([k, n]) => [labels?.[k] ?? k, n])
}

export function hasPassage(row: ReviewTable['rows'][number]) {
  return Object.keys(row.quotes).length > 0
}

// Count each screened entry at the first stage, then each distinct PMID once.
// A resolved vote stays in the flow. Only branches reduce the next stage.
export function screeningFlow(
  input: ScreeningCounts,
  selected: number,
  table?: ReviewTable,
): Flow | null {
  const { total, included, resolved, flow } = input
  const screenings = input.rounds?.length ?? 1
  const records = input.records ?? total
  const held = input.conflicts ?? 0
  const excluded = input.excluded ?? total - included - held
  if (
    ![screenings, records, total, resolved, held, excluded, included, selected].every(
      (n) => Number.isSafeInteger(n) && n >= 0,
    ) ||
    !screenings ||
    records < total ||
    resolved > records ||
    excluded + held + included !== total ||
    selected > included
  )
    return null
  const resolution = breakdown(resolved, flow?.resolutions, resolutions)
  const stages: Stage[] = [
    {
      main: metric(
        'screened',
        records,
        [['Decisions resolved', resolved], ...resolution],
        'entries',
      ),
      branches: [metric('repeated', records - total, [], 'entries')],
    },
    {
      main: metric('distinct', total),
      branches: [
        metric('excluded', excluded, breakdown(excluded, flow?.exclusions)),
        metric('held', held, breakdown(held, flow?.holds, holds)),
      ],
    },
    {
      main: metric('eligible', included),
      branches: [metric('unselected', included - selected)],
    },
    { main: metric('selected', selected), branches: [] },
  ]
  if (table && table.rows.length === selected) {
    const covered = table.rows.filter(hasPassage).length
    stages[3].branches.push(metric('missing', selected - covered))
    stages.push({ main: metric('covered', covered), branches: [] })
  }
  return { screenings, stages }
}

export function flowLines(flow: Flow | null) {
  if (!flow) return []
  return flow.stages.flatMap(({ main, branches }) =>
    [main, ...branches].map(
      ({ label, count, details }) =>
        label +
        ' · ' +
        count +
        (details.length ? ' (' + details.map(([key, n]) => key + ' ' + n).join(', ') + ')' : ''),
    ),
  )
}

export function flowCsv(flow: Flow) {
  const rows = [
    ['Stage', 'Measure', 'Category', 'Unit', 'Count'],
    ['Scope', 'Finalized screenings', '', 'screenings', flow.screenings],
    ...flow.stages.flatMap(({ main, branches }) =>
      [main, ...branches].flatMap(({ label, count, unit, details }) => [
        [main.label, label, '', unit, count],
        ...details.map(([name, n]) => [main.label, label, name, unit, n]),
      ]),
    ),
  ]
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}
