import type { Dataset } from './dataset'
import { isMissing } from './descriptive.ts'
import type { Pair } from './measurementData.ts'
import { missingVisit, numericColumn } from './measurementColumns.ts'

export type Schedule = { endpoint: string; days: number[]; tolerance: number; target: number }
export type Track = ({ day: number; score: number | null } | null)[]
export type Grid = { schedule: Schedule; tracks: Track[]; outside: number }
export type LongitudinalData = Grid & { unit: string; confirmed: boolean; pairDigest?: string }
export type Coverage = {
  schedule: Schedule
  participants: number
  visits: {
    day: number
    observed: number
    missingScore: number
    absent: number
    retained: number
    mean: number | null
    change: number | null
  }[]
  outside: number
  complete: number
  intermittent: number
  trailing: number
  unobserved: number
}

export function longitudinalRequest(text: string) {
  return /^(?:please )?(?:(?:can|could|would) you )?(?:open|run|start|review|analyze|analyse|plot|show|compare) (?:a |my |our |the )?(?:(?:longitudinal|multi[- ]visit) (?:analysis|outcomes|data|measurements|trajectories)|(?:individual |participant )?trajectories (?:over time|across visits))(?: workflow)?(?: (?:with|on) (?:my |a |our )?(?:data|table|csv|tsv))?[.!?]*$/i.test(
    text.trim(),
  )
}

export const exampleSchedule = {
  endpoint: 'Fatigue',
  days: [0, 28, 56, 84],
  tolerance: 3,
  target: 84,
}
export const studyExample = `Participant,Study day,Fatigue
P01,0,34
P01,29,31
P01,56,24
P01,82,20
P02,0,52
P02,27,46
P02,56,NA
P02,84,39
P03,-1,49
P03,26,42
P03,56,37
P03,85,30
P04,0,72
P04,28,67
P04,55,58
P05,1,41
P05,28,36
P05,53,33
P05,84,32
P06,0,54
P06,30,51
P06,57,50
P06,85,46
P07,0,61
P07,36,59
P07,56,54
P07,84,49
P08,0,67
P08,30,62
P09,-2,47
P09,28,46
P09,57,39
P09,87,40
P10,0,NA
P10,28,62
P10,56,53
P10,83,47
P11,0,51
P11,27,43
P11,56,38
P11,84,35
P12,0,77
P13,1,59
P13,28,51
P13,84,49
P14,0,48
P14,30,45
P14,55,40
P14,84,38
P15,0,39
P15,28,31
P15,56,29
P15,86,21
P16,0,57
P16,27,54
P16,56,46
`

// A second synthetic site with better final scores among people who missed a visit.
export const secondStudyExample = `Participant,Study day,Fatigue
B01,0,42
B01,29,43
B01,56,40
B01,83,45
B02,0,54
B02,28,58
B02,55,55
B02,84,57
B03,-1,48
B03,26,43
B03,56,46
B03,85,47
B04,0,51
B04,28,55
B04,56,48
B04,84,53
B05,0,60
B05,28,54
B05,56,60
B05,84,61
B06,0,39
B06,28,40
B06,56,42
B06,84,40
B07,0,55
B07,56,45
B07,84,38
B08,0,64
B08,28,59
B08,56,NA
B08,84,50
B09,0,46
B09,28,39
B09,84,32
B10,0,68
B10,28,69
`

export function parseDays(text: string) {
  const tokens = text.split(',').map((v) => v.trim())
  if (
    tokens.length < 3 ||
    tokens.length > 10 ||
    tokens.some((v) => !/^\d+$/.test(v) || Number(v) > 36500)
  )
    return []
  const days = tokens.map(Number)
  return days[0] === 0 && days.every((day, i) => !i || day > days[i - 1]) ? days : []
}

export function visitGrid(
  table: Dataset,
  participant: string,
  elapsed: string,
  schedule: Schedule,
): Grid {
  const { days, tolerance, target, endpoint } = schedule
  const id = table.columns.indexOf(participant),
    time = table.columns.indexOf(elapsed)
  if (id < 0 || time < 0 || new Set([participant, elapsed, endpoint]).size !== 3)
    throw Error('Use separate ID, study day and score columns.')
  if (!parseDays(days.join(',')).length)
    throw Error('Enter 3–10 increasing whole days, starting at 0.')
  if (
    !Number.isInteger(tolerance) ||
    tolerance < 0 ||
    days.some((d, i) => i && d - days[i - 1] <= 2 * tolerance)
  )
    throw Error(
      'Use a nonnegative whole-day tolerance. Visit windows cannot overlap, even at the edges.',
    )
  if (!days.slice(1).includes(target))
    throw Error('Choose the follow-up day for comparison with baseline.')
  const scores = numericColumn(table, endpoint, 10000)
  const grouped = new Map<string, Track>()
  let outside = 0
  table.rows.forEach((row, i) => {
    const key = row[id].trim(),
      when = row[time].trim()
    if (isMissing(key, 'common')) throw Error('Missing participant ID in data row ' + (i + 1) + '.')
    if (!/^[+-]?\d+$/.test(when) || !Number.isSafeInteger(Number(when)))
      throw Error('Use a whole study day in data row ' + (i + 1) + '.')
    if (!grouped.has(key)) grouped.set(key, Array(days.length).fill(null))
    const track = grouped.get(key)!
    const day = Number(when)
    const j = days.findIndex((d) => Math.abs(day - d) <= tolerance)
    if (j < 0) {
      outside++
      return
    }
    if (track[j])
      throw Error(
        'Data row ' +
          (i + 1) +
          ' repeats a participant in the day ' +
          days[j] +
          ' window. Resolve duplicate visits before saving.',
      )
    track[j] = { day, score: scores[i] }
  })
  if (grouped.size < 2 || grouped.size > 2000) throw Error('Use 2–2,000 participants.')
  const grid = { schedule, tracks: [...grouped.values()], outside }
  if (new TextEncoder().encode(JSON.stringify(grid)).length > 250000)
    throw Error(
      'This visit grid is too large to save. Reduce the number of participants or visits.',
    )
  return grid
}

export function contrast(grid: Grid): Pair[] {
  const index = grid.schedule.days.indexOf(grid.schedule.target)
  return grid.tracks.map((track) => {
    const a = track[0]?.score ?? null,
      b = track[index]?.score ?? null
    if (a === null || b === null) return missingVisit(a === null, b === null)!
    if (Math.abs(b - a) > 1e12 || (a !== b && Math.abs(b - a) < 1e-12))
      throw Error('Change outside the supported range. Check the units.')
    return [a, b]
  })
}

export function sameSchedule(a?: Schedule, b?: Schedule) {
  return (
    a?.endpoint === b?.endpoint &&
    a?.target === b?.target &&
    a?.tolerance === b?.tolerance &&
    a?.days.join() === b?.days.join()
  )
}

export function coverageSummary(c: Coverage, unit: string) {
  const fmt = (value: number | null) =>
    value === null ? 'unavailable' : String(Number(value.toPrecision(6)))
  const base = c.visits[0].observed
  return [
    c.schedule.endpoint +
      ' (' +
      unit +
      ')' +
      ' · ' +
      c.participants +
      ' participants, windows ±' +
      c.schedule.tolerance +
      ' days. ' +
      c.complete +
      ' complete, ' +
      c.outside +
      ' rows outside windows.',
    ...c.visits.map(
      (v) =>
        'Day ' +
        v.day +
        ' · ' +
        v.observed +
        ' scores, ' +
        v.absent +
        ' absent visits, ' +
        v.missingScore +
        ' missing scores, ' +
        v.retained +
        '/' +
        base +
        ' baseline participants measured, mean ' +
        fmt(v.mean) +
        (v.day ? ', mean paired change ' + fmt(v.change) : '') +
        '.',
    ),
    'Missing assessments do not establish withdrawal.',
  ].join(' ')
}
