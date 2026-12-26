export type VisitSchedule = {
  unit: 'day' | 'week' | 'month' | 'date'
  times: string[]
  window: string
  start?: string | null
  end?: string | null
}

export type ScheduleBinding = {
  roster: string
  rosterKey: string
  visits: string
  visitKey: string
  clock: string
}

type Request = { task: string; schedule?: VisitSchedule; issue?: string }

const help =
  'Specify the visits in days, weeks, months or ISO dates. Give the window in the same units and use roster column names for follow-up limits.'

export function scheduleText(rule: VisitSchedule) {
  return (
    (rule.unit === 'date'
      ? 'Dates'
      : rule.unit[0].toUpperCase() + rule.unit.slice(1) + (rule.times.length === 1 ? '' : 's')) +
    ' ' +
    rule.times.join(', ') +
    (Number(rule.window)
      ? ' ± ' + rule.window + (rule.unit === 'date' ? ' days' : '')
      : ' · exact times') +
    (rule.start ? ' · From ' + rule.start : '') +
    (rule.end ? ' · Through ' + rule.end : '')
  )
}

// Consume the complete schedule clause. Never drop an unrecognized condition
// from a request that could enable automatic analysis.
export function scheduledRequest(input: string): Request {
  const text = input
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/\s+/g, ' ')
  const marker =
    /(?:^|[.,;?]? )(?:(?:with|expect|expecting|require|check|use|allow for|for missed|for missing) )?(?:scheduled )?visits (?:are |were )?(?:due |expected |scheduled |missed |missing )?(?:on|at|for) (?=(?:day|week|month|year|date|\d))/i.exec(
      text,
    )
  if (!marker) return { task: input }
  let task = text.slice(0, marker.index)
  let clause = text.slice(marker.index + marker[0].length)
  // Also accept "Check visits on days ... in @... and @...".
  const files = clause.match(/ (?:in|for|across) (@.+)$/i)
  if (
    files &&
    /^(?:check(?: for)?(?: missing| missed)?|were(?: any)?|which|how many)?$/i.test(task)
  ) {
    task = 'Check missing visits in ' + files[1]
    clause = clause.slice(0, files.index)
  }
  const end = clause.match(/,? (?:through|until|ending at) ([a-z_]\w{0,99})$/i)
  if (end) clause = clause.slice(0, end.index)
  const start = clause.match(/,? (?:from|starting at) ([a-z_]\w{0,99})$/i)
  if (start) clause = clause.slice(0, start.index)
  const tolerance = clause.match(
    /,? (?:within |allowing |(?:with )?(?:±|\+\/-) *)(\d+(?:\.\d+)?)(?: (days?|weeks?|months?))?$/i,
  )
  if (tolerance) clause = clause.slice(0, tolerance.index)
  const unitWord = clause.match(/^(day|week|month|date)s? /i)
  const unit = (unitWord?.[1].toLowerCase() ?? 'date') as VisitSchedule['unit']
  const times = clause.slice(unitWord?.[0].length ?? 0).split(/, *(?:and )?| and | *\| */i)
  const pattern = unit === 'date' ? /^\d{4}-\d{2}-\d{2}$/ : /^-?\d+(?:\.\d+)?$/
  if (times.length > 32 || !times.every((t) => pattern.test(t))) return { task, issue: help }
  const widthUnit = tolerance?.[2]?.toLowerCase().replace(/s$/, '')
  if (widthUnit && widthUnit !== (unit === 'date' ? 'day' : unit))
    return {
      task,
      issue:
        'The visit window and schedule must use the same units. Use whole days for calendar dates.',
    }
  return {
    task,
    schedule: { unit, times, window: tolerance?.[1] ?? '0', start: start?.[1], end: end?.[1] },
  }
}

export function followupSchedule(text: string) {
  const q = text.trim().replace(/^please /i, '')
  const request = scheduledRequest(
    /^(?:(?:day|week|month|date)s? -?\d|\d{4}-\d\d-\d\d)/i.test(q) ? 'Visits on ' + q : q,
  )
  return !request.task && (request.schedule || request.issue) ? request : undefined
}
