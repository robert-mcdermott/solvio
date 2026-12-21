import { checkMapping } from './measurementChecks.ts'
import { baselineLabel, index, type Field } from './dataPlans.ts'
import { parseDays } from './longitudinal.ts'
import type { Dataset } from './dataset.ts'

export const pairedExample =
  'Estimate paired fatigue change in points from baseline to week 8 for each participant.'
export const visitsExample =
  'Track fatigue in points on days 0, 28, 56, 84 (±3 days). Compare day 84 with baseline.'

// Only intercept direct requests. General research questions still go to chat.
export function measurementIntent(question: string) {
  const q = question.trim()
  if (
    !/^(?:please )?(?:(?:can|could|would) you )?(?:plan|run|start|track|estimate|calculate|analy[sz]e|compare|plot|show)\b/i.test(
      q,
    ) ||
    /\b(?:slurm|nf[ -]?core|podman|docker|container|papers?|studies|literature|pubmed|trials?|explain|how to|do not|don['’]t|cohorts|results|review articles)\b/i.test(
      q,
    )
  )
    return
  if (
    /\b(?:longitudinal (?:analysis|workflow|visits|changes?|outcomes)|(?:study )?days? 0\s*,\s*\d+|across (?:multiple |scheduled )?visits)\b/i.test(
      q,
    )
  )
    return 'visits'
  if (
    (/\b(?:paired|within[- ]participant)\b/i.test(q) &&
      /\b(?:changes?|outcomes?|measurements?|baseline|workflow)\b/i.test(q)) ||
    /\bchange\b.*\bfrom baseline to (?:day|week|month) \d+\b/i.test(q)
  )
    return 'paired'
}

// Only prefill an explicitly stated day list, window and comparison. Do not
// derive a protocol from the observed rows, the last visit or a model default.
export function requestedSchedule(question: string) {
  if (question.match(/\bdays\s+\d+\s*,/gi)?.length !== 1) return
  const lists = [...question.matchAll(/\bdays\s+(0(?:\s*,\s*\d+){2,})(?=\s*\(?\s*(?:±|\+\/-))/gi)]
  const windows = [...question.matchAll(/(?:±|\+\/-)\s*(\d+)\s*days?\b/gi)]
  const targets = [
    ...question.matchAll(/\bcompare day (\d+) (?:with|to|vs\.?|versus) (?:baseline|day 0)\b/gi),
  ]
  if (lists.length !== 1 || windows.length !== 1 || targets.length !== 1) return
  const days = parseDays(lists[0][1])
  const tolerance = Number(windows[0][1])
  const target = Number(targets[0][1])
  if (
    !days.slice(1).includes(target) ||
    days.some((day, i) => i && day - days[i - 1] <= 2 * tolerance)
  )
    return
  return { days, tolerance, target }
}

// Check the original labels independently of any edits sent to the model.
export function visitTimes(text: string) {
  return (
    text
      .toLowerCase()
      .replace(/[_-]/g, ' ')
      .match(/\b(?:day|week|month|year|visit)\s*\d+\b/g)
      ?.map((t) => t.replace(/\s/g, '')) ?? []
  )
}

function ambiguousFollowup(question: string, header: string, fields: Field[], table: Dataset) {
  const selected = visitTimes(header)
  if (!selected.length) return false
  const mentioned = new Set(visitTimes(question))
  const alternatives = new Set(
    fields
      .filter((f) => f.kind === 'number')
      .flatMap((f) => visitTimes(table.columns[index(f.id)])),
  )
  if (!mentioned.size) return alternatives.size > 1
  return (
    selected.length !== 1 ||
    !mentioned.has(selected[0]) ||
    [...alternatives].filter((time) => mentioned.has(time)).length > 1
  )
}

type Roles = { participant: string; first: string; second: string }
export type Mapping = Roles & {
  operation: 'paired' | 'visits'
  schedule?: ReturnType<typeof requestedSchedule>
  coverage?: ReturnType<typeof checkMapping>
}

// Only map a complete protocol with unambiguous column roles. A filter,
// competing endpoint or invalid visit grid needs an explicit review.
export function localVisitPlan(question: string, fields: Field[], table: Dataset) {
  if (
    question.length > 2000 ||
    measurementIntent(question) !== 'visits' ||
    !requestedSchedule(question)
  )
    return
  const match =
    /^(?:(?:can|could|would) you )?(?:please )?(?:track|plot|analy[sz]e) (.+?) on (?:study )?days 0(?:\s*,\s*\d+){2,}\s*\(?\s*(?:±|\+\/-)\s*\d+ days?\)?[.,;]? (?:then )?compare day \d+ (?:with|to|vs\.?|versus) (?:baseline|day 0)(?: (?:in|using|with) nextflow)?[.?!]?$/i.exec(
      question.trim().replace(/\s+/g, ' '),
    )
  if (!match) return
  const normalize = (s: string) =>
    s
      .toLowerCase()
      .trim()
      .replace(/[ _-]+/g, ' ')
  const unique = (matches: (name: string) => boolean) => {
    const options = fields.filter((f) => matches(normalize(f.label)))
    if (options.length === 1) return options[0].id
  }
  const participant = unique((name) =>
    /^(?:(?:participant|subject|person|patient) )?(?:id|identifier)$/.test(name),
  )
  const first = unique((name) => /^(?:study ?days?|days?|elapsed days)$/.test(name))
  const second = unique((name) => name === normalize(match[1]))
  if (!participant || !first || !second) return
  try {
    const plan = measurementPlan(
      { operation: 'visits', participant, first, second },
      fields,
      table,
      question,
    )
    if (plan.coverage) return plan
  } catch {
    // Leave the existing manual and reviewed schema planner available.
    return
  }
}

export function measurementPlan(
  raw: unknown,
  fields: Field[],
  table: Dataset,
  question: string,
): Mapping {
  const invalid = () =>
    Error('The proposed mapping does not match the reviewed columns. Choose them manually.')
  if (
    !raw ||
    typeof raw !== 'object' ||
    Object.keys(raw).sort().join() !== 'first,operation,participant,second'
  )
    throw invalid()
  const { operation, participant, first, second } = raw as Record<string, unknown>
  if (operation === 'unsupported')
    throw Error(
      'This planner supports mean paired change and scheduled visits. Check the requested method before continuing.',
    )
  if (operation === 'unclear')
    throw Error(
      'Specify whether each row represents a participant or a visit, and name the outcome and visits.',
    )
  if (operation !== 'paired' && operation !== 'visits') throw invalid()
  const used = new Set<string>()
  function column(key: unknown, numeric: boolean) {
    if (key === null) return ''
    const field = fields.find((f) => f.id === key)
    if (
      !field ||
      field.kind === 'empty' ||
      (numeric && field.kind !== 'number') ||
      used.has(field.id)
    )
      throw invalid()
    used.add(field.id)
    const label = field.label.trim().toLowerCase()
    if (fields.filter((f) => f.label.trim().toLowerCase() === label).length > 1) return ''
    return table.columns[index(field.id)]
  }
  const id = column(participant, false)
  const a = column(first, true)
  const b = column(second, true)
  if (operation === 'paired' && baselineLabel(b))
    throw Error('The suggested follow-up looks like a baseline. Check the visit order manually.')
  const schedule = operation === 'visits' ? requestedSchedule(question) : undefined
  if (/\bdays\s+0\s*,\s*\d+\s*,\s*\d+/i.test(question)) {
    if (operation === 'paired')
      throw Error(
        'The question lists multiple visit days. Review the table layout before choosing a two-column comparison.',
      )
    if (
      !schedule &&
      /(?:±|\+\/-)\s*\d+\s*days?\b/i.test(question) &&
      /\bcompare day \d+/i.test(question)
    )
      throw Error(
        'Check the schedule. Use increasing days from 0, non-overlapping windows and one scheduled follow-up. For example, days 0, 14, 28, 56 (±2 days). Compare day 56 with baseline.',
      )
  }
  const mapping: Mapping = {
    operation,
    participant: id,
    first: a,
    second: operation === 'paired' && ambiguousFollowup(question, b, fields, table) ? '' : b,
    schedule,
  }
  mapping.coverage = checkMapping(mapping, table, question)
  return mapping
}
