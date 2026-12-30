import type { Entry } from './libraryInput'
import { queryText, matchMeasurement, type StudyOption } from './libraryStudy.ts'
import { isBook, pinned } from './linkedSchema.ts'
import { linkedStudyRequest, requestsUpdatedExposure, roles } from './researchObjective.ts'
import type { StoragePlan } from './storageSummary'
import { codingWarning, normalizeTimeUnit, type Discovery } from './storedDiscovery.ts'

const person = /^(?:participant|subject|patient|person)[ _.-]?id$/i
const visit =
  /^(?:visit[ ._-]?(?:id|number|day|week|month)|visit|time[ ._-]?point|days?|weeks?|months?|years?)$/i
const elapsed = /^(?:visit[ ._-]?)?(?:days?|weeks?|months?|years?)$/i
const duration =
  /^(?:survival|follow up|followup|time to event|time)(?: time| days| weeks| months| years)?$/i
export type ClinicalGoal = {
  terms: string[]
  requireDictionary?: boolean
  event: boolean
  trend: boolean
  baseline: boolean
  updated: boolean
  repeated: boolean
  mixed: boolean
  days?: number
}
export type ClinicalLink = {
  key: string
  visit: string
  many: number[]
  fields: string[]
  bindings?: import('./clinicalMapping').FieldBinding[]
  unit: 'visit' | 'baseline' | 'updated'
  duration?: string
  baseline: boolean
  mixed: boolean
  days?: number
}

// Parse only a scoped, directed study. Keep source selection separate from
// model fitting and do not infer a follow-up window or an endpoint definition.
export function clinicalQuestion(q: string, local: string): ClinicalGoal | undefined {
  if (
    q === local ||
    q.length > 500 ||
    /[<>=@]|\b(?:published|articles?|online|external|web|literature|pubmed|public|among|filter\w*|except|restricted|instead|browser|python|docker|podman|slurm|nextflow|confidential|private (?:data|datasets?|records?|results?|files?)|local only|avoid|not|without|never|only|exclu\w*|caus\w*|stratif\w*|subgroups?|interactions?|paired|weighted|independent|cohorts|validate|do not|don['’]t|no (?:model|runner|upload|storage|save))\b/i.test(
      q,
    )
  )
    return
  const directed = local
    .replace(
      /^(?:can|could) (?:we|you|i) (?:check|find out|test|assess|determine) (?:if|whether) /i,
      'Determine whether ',
    )
    .replace(
      /^(?:test|assess|investigate|determine|find out) (?:if|whether) /i,
      'Determine whether ',
    )
    .replace(
      /^is (.+?) (?:associated with|linked to|related to) (time (?:to|until) .+)$/i,
      'does $1 predict $2',
    )
    .replace(
      /^how does (.+?) (?:vary with|depend on) (.+?)(?=,? (?:after )?(?:adjusting|controlling|accounting) for |$)/i,
      'does $2 predict $1',
    )
  const ask = directed
    .replace(
      /\b(within|in the (?:past|previous)) (an?|one|\d+) (days?|weeks?)\b/gi,
      (_, prefix, count, unit) =>
        prefix +
        ' ' +
        (/^\d+$/.test(count) ? Number(count) : 1) * (/^week/i.test(unit) ? 7 : 1) +
        ' days',
    )
    .replace(/\btime[- ]to[- ]event\b/gi, 'time to event')
    .replace(/\b(?:over time|across (?:repeated )?visits|at each visit)\b/i, (s) =>
      /^how does .+ change /i.test(local) ? 'over time' : '',
    )
    .replace(/\s+/g, ' ')
    .replace(/ \?/g, '?')
    .trim()
  const request = linkedStudyRequest(ask, 'csv')
  if (!request?.objective) return
  const trend = /^how does (.+?) change over time(?=[,?. ]|$)/i
  const change = trend.test(request.objective)
  const parsed = roles(request.objective.replace(trend, 'visit_clock predicts $1'))
  if (!parsed?.exposure || parsed.symmetric || parsed.adjustments.length > 4) return
  const baseline = /^baseline /i.test(parsed.exposure)
  const updated = request.unit === 'updated'
  // A time-varying adjustment or outcome must never be treated as the primary exposure.
  const varying = local.match(/\btime[- ](?:varying|dependent|updated) (.+)/i)
  if ((local.match(/\btime[- ](?:varying|dependent|updated)\b/gi)?.length ?? 0) > 1) return
  if (
    varying &&
    !(' ' + queryText(varying[1]) + ' ').startsWith(' ' + queryText(parsed.exposure) + ' ')
  )
    return
  const repeated =
    change ||
    !!request.longitudinal ||
    (/\b(?:across (?:repeated )?visits|over time|at each visit|time[- ]varying)\b/i.test(local) &&
      !updated)
  if ((repeated && parsed.time_to_event) || (baseline && (updated || repeated))) return
  const terms = [parsed.exposure, parsed.outcome, ...parsed.adjustments]
  if (terms.some((t) => !/^[\p{L}\p{N}_.%/ -]{1,70}$/u.test(t))) return
  return {
    terms,
    baseline,
    repeated,
    mixed: !!request.longitudinal,
    trend: change,
    event: parsed.time_to_event,
    updated,
    days: request.window?.days,
  }
}

type Candidate = { file: Entry; key: string; clock?: string; hits: string[][] }
function candidate(file: Entry, goal: ClinicalGoal): Candidate | undefined {
  if (!file.columns?.length || !/\.(csv|tsv)$/i.test(file.name) || isBook(file)) return
  const keys = file.columns.filter((n) => person.test(n)),
    clocks = file.columns.filter((n) => visit.test(n))
  if (keys.length !== 1 || clocks.length > 1) return
  const clock = clocks[0]
  const hits = goal.terms.map((term, i) => {
    if (!i && goal.trend) return clock && elapsed.test(clock) ? [clock] : []
    const requested = queryText(term)
    return file.columns!.filter((name) => {
      if (name === keys[0] || !/^\w+$/.test(name)) return false
      const field = queryText(name)
      if (matchMeasurement(requested, field) === 'direct') return true
      return (
        !!clock &&
        !i &&
        goal.baseline &&
        elapsed.test(clock) &&
        matchMeasurement(requested.replace(/^baseline /, ''), field) === 'direct'
      )
    })
  })
  if (!hits.some((h) => h.length)) return
  return { file, key: keys[0], clock, hits }
}

function resolve(group: Candidate[], goal: ClinicalGoal): StudyOption | undefined {
  const many = group.flatMap((c, i) => (c.clock ? [i] : []))
  if (!many.length || many.length > 3) return
  const clock = group[many[0]].clock!
  if (goal.mixed && !elapsed.test(clock)) return
  if (many.some((i) => group[i].clock !== clock)) return
  // Another shared key may encode a site, specimen or visit. A single
  // participant ID is not enough to decide how to combine those records.
  const seenKeys = new Set<string>()
  for (const { file, key } of group)
    for (const name of file.columns!) {
      if (name === key || name === clock || !/(?:^|[_ .-])(?:id|key)$|Id$|ID$/.test(name)) continue
      if (seenKeys.has(name)) return
      seenKeys.add(name)
    }
  const matches = goal.terms.map((_, i) => group.flatMap((c) => c.hits[i]))
  if (matches.some((h) => !h.length || (h.length > 1 && !h.every((n) => n === clock)))) return
  const fields = matches.map((h) => h[0])
  if (new Set(fields).size !== fields.length) return
  const owners = fields.map((name) => group.findIndex((c) => c.file.columns!.includes(name)))
  if (
    fields.some(
      (name) => name !== clock && group.filter((c) => c.file.columns!.includes(name)).length !== 1,
    )
  )
    return
  if (group.some((_, i) => !owners.some((o, j) => o === i && fields[j] !== clock))) return
  const unit = goal.updated ? 'updated' : many.includes(owners[1]) ? 'visit' : 'baseline'
  if ((unit === 'visit' && (goal.event || goal.baseline)) || (goal.repeated && unit !== 'visit'))
    return
  if (unit !== 'visit' && (!elapsed.test(clock) || fields.includes(clock))) return
  if (goal.baseline && !many.includes(owners[0]) && !/^baseline /.test(queryText(fields[0]))) return
  if (goal.updated && (many.length !== 1 || !many.includes(owners[0]) || many.includes(owners[1])))
    return
  if (
    goal.days &&
    (many.length !== 2 ||
      !many.includes(owners[0]) ||
      owners[0] === owners[1] ||
      !/(?:^|_)days?$/i.test(clock))
  )
    return
  let follow: string | undefined
  if (goal.event) {
    const times = group.flatMap((c) => c.file.columns!.filter((n) => duration.test(queryText(n))))
    if (
      times.length !== 1 ||
      !group[owners[1]].file.columns!.includes(times[0]) ||
      fields.includes(times[0])
    )
      return
    follow = times[0]
  }
  const key = group[0].key
  return {
    files: group.map((c) => c.file),
    key,
    fields,
    proxy: false,
    clinical: {
      key,
      visit: clock,
      many,
      unit,
      fields,
      duration: follow,
      baseline: goal.baseline,
      mixed: goal.mixed,
      days: goal.days,
    },
  }
}

export function discoverClinical(goal: ClinicalGoal, files: Entry[]) {
  const candidates = files.flatMap((f) => candidate(f, goal) ?? [])
  const choices: StudyOption[] = []
  const visited = new Set<string>()
  let limited = false
  // Only add a file that supplies an unmet role. Enumerate alternatives
  // rather than using inventory order as evidence of a match.
  function extend(group: Candidate[]) {
    if (visited.size >= 500 || choices.length >= 20) {
      limited = true
      return
    }
    const signature = JSON.stringify(group.map((c) => c.file.id).sort())
    if (visited.has(signature)) return
    visited.add(signature)
    const missing = goal.terms.findIndex((_, i) => !group.some((c) => c.hits[i].length))
    if (missing < 0) {
      const choice = group.length >= 2 && resolve(group, goal)
      if (choice) choices.push(choice)
      return
    }
    if (group.length === 4) return
    for (const c of candidates) {
      if (limited) return
      if (
        c.hits[missing].length &&
        (!group.length || (c.key === group[0].key && c.file.project === group[0].file.project))
      )
        extend([...group, c])
    }
  }
  extend([])
  const absent = goal.terms
    .filter((_, i) => !candidates.some((c) => c.hits[i].length))
    .map((t) => (goal.trend && t === 'visit_clock' ? 'elapsed visit time' : t))
  return {
    choices,
    limited,
    gap: limited
      ? 'Several file combinations are possible. Name the files using @ references.'
      : absent.length
        ? 'I could not identify ' +
          absent.join(', ') +
          ' in tables with a participant ID. Check the headings or name the files in chat.'
        : 'I could not verify a set of linked measurements. Use one shared participant ID and matching visit times in the same folder.' +
          (goal.event
            ? ' Include a single follow-up duration and the event in the outcome table.'
            : ''),
  }
}

// Keep other legitimate study designs visible. A panel-aware plan supersedes
// the generic join only when both use exactly the same files and fields.
export function studyAlternatives(clinical: StudyOption[], other: StudyOption[]) {
  if (!clinical.length) return other
  const signature = (o: StudyOption) => JSON.stringify([o.files.map((f) => f.id).sort(), o.fields])
  const panels = new Set(clinical.map(signature))
  const files = (o: StudyOption) => JSON.stringify(o.files.map((f) => f.id).sort())
  const mapped = new Set(clinical.filter((o) => o.clinical?.bindings?.length).map(files))
  return [...clinical, ...other.filter((o) => !panels.has(signature(o)) && !mapped.has(files(o)))]
}

export function clinicalPlan(option: StudyOption, question: string) {
  const link = option.clinical!
  const [x, y, ...adjust] = link.fields
  const exposure = link.baseline && !/^baseline /.test(queryText(x)) ? 'baseline ' + x : x
  const objective =
    'Determine whether ' +
    exposure +
    ' predicts ' +
    (link.duration ? 'time to ' : '') +
    y +
    (adjust.length ? ', adjusting for ' + adjust.join(' and ') : '')
  const storage: StoragePlan = {
    format: option.files[0].name.split('.').at(-1)!.toLowerCase(),
    field: null,
    discover: 'resolve',
    objective,
    clinicalLink: link,
    bindings: link.bindings,
    ...(link.mixed ? { longitudinal: true } : {}),
    ...(link.unit === 'updated' ? { unit: 'updated' } : {}),
    ...(link.days ? { window: { exposure: x, days: link.days } } : {}),
  }
  return {
    storage,
    inputs: option.files,
    question:
      question +
      '\n' +
      option.files.map(pinned).join(' + ') +
      (option.dictionaries?.length
        ? '\nDictionary · ' + option.dictionaries.map(pinned).join(' + ')
        : ''),
  }
}

export function verifyClinicalProfile(link: ClinicalLink, data: Discovery) {
  const warning = codingWarning(data, [...link.fields, ...(link.duration ? [link.duration] : [])])
  if (warning) throw Error(warning)
  const p = data.panel
  if (
    !p ||
    p.key !== link.key ||
    p.visit !== link.visit ||
    p.many.length !== link.many.length ||
    !link.many.every((i) => p.many.includes(i)) ||
    p.timing?.days !== link.days
  )
    throw Error(
      'The observed participant and visit records differ from the proposed link. Check repeated IDs and visit timing before fitting.',
    )
}

export function verifyClinicalFit(link: ClinicalLink, fit?: StoragePlan, reply = '') {
  // Only an explicit answer to the timing prompt may change a provisional baseline fit.
  const changeTiming =
    link.unit === 'baseline' &&
    !link.baseline &&
    link.duration &&
    link.many.length === 1 &&
    normalizeTimeUnit(link.duration) === normalizeTimeUnit(link.visit) &&
    requestsUpdatedExposure(reply)
  const unit = changeTiming ? 'updated' : link.unit
  const [x, y, ...adjust] = link.fields
  if (
    !fit ||
    fit.method !== 'investigation' ||
    fit.key !== link.key ||
    fit.visit !== link.visit ||
    fit.unit !== unit ||
    fit.window?.days !== link.days ||
    (link.days && fit.window?.exposure !== x) ||
    fit.field !== (link.duration ?? y) ||
    fit.event !== (link.duration ? y : undefined) ||
    (link.duration
      ? fit.family !== 'cox'
      : link.unit === 'visit'
        ? fit.family !== 'repeated'
        : !!fit.family && fit.family !== 'logistic') ||
    JSON.stringify(fit.predictors) !== JSON.stringify([x, ...adjust])
  )
    throw Error(
      'The proposed fit changed the measurements, timing or unit of analysis. Ask a new question to change the plan.',
    )
}
