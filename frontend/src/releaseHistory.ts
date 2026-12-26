import type { Turn } from './api'
import type { Source, Fit, StorageReport } from './storageSummary'
import type { StudyCheck } from './studyCheck'
import type { Sensitivity } from './ReleaseComparison'

type RepeatedAudit = {
  panel: NonNullable<Fit['panel']>
  participants: number
  singletons: number
  largest: number
}

type AlertRule = 'direction' | 'interval' | 'threshold' | 'scale'
type AlertReview = {
  recorded: AlertRule[]
  detail: string
  scheduled?: AlertRule[] | null
  timingNote?: string
}
export type ReleaseRecord = {
  alertReview?: AlertReview | null
  label: string
  watch?: string
  baseline: string
  threshold?: number | null
  validation: StudyCheck | null
  lockedSchedule?: { rule: StudyCheck['schedule']; binding: StudyCheck['binding'] }
  alert: boolean
  sensitivity?: Sensitivity | null
  reuse?: { at: string; originals: Source[]; sources: Source[] } | null
  sources?: Source[]
  reference?: {
    repeated?: RepeatedAudit
    term: Fit['terms'][number]
    used: number
    sources: Source[]
    image: string
    environment: StorageReport['environment']
  } | null
}

export function versionSummary(attempt: Pick<Attempt, 'sources' | 'reuse'>) {
  return attempt.sources
    .map(
      (s) =>
        s.name +
        ' v' +
        s.number +
        (attempt.reuse?.originals.some((o) => o.id === s.id) ? ' (reused original)' : ''),
    )
    .join(', ')
}

export function scaleRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|can|would) you )?(?:please )?/i, '')
  return /^(?:(?:did|have) (?:the |our )?(?:measurement )?(?:units|scales) change[d]?|(?:check|compare|review) (?:the )?(?:measurement )?(?:units|scales)|(?:could|did|can) (?:a change in (?:measurement )?units|rescaling|different units|(?:a )?(?:unit|scale) change) explain (?:the |our )?(?:shift|change|difference|results?))(?: (?:across|between|in) (?:the |our |these )?(?:study )?releases)?$/i.test(
    q,
  )
}

export function scaleSummary(row: Pick<Entry, 'scaleCheck'>) {
  if (!row.scaleCheck) return 'No measurement scale check was recorded for this comparison.'
  return (
    row.scaleCheck.note ??
    'No uniform rescaling or offset was flagged among ' +
      row.scaleCheck.n +
      ' shared complete cases. Rounded, partial or inconsistent changes may go undetected.'
  )
}

export function alertRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|can|would) you )?(?:please )?/i, '')
  return /^(?:(?:why did (?:i|we) (?:get|receive)|what (?:triggered|caused)|explain|show(?: me)?) (?:a |an |the |this |my |our |these )?(?:study )?(?:release )?(?:change )?alerts?|why did (?:the |this |my |our )?(?:study )?release (?:trigger an alert|alert me)|which (?:study )?releases triggered alerts)$/i.test(
    q,
  )
}

export function timingRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|can|would) you )?(?:please )?/i, '')
  if (
    /^would (?:the |this |our |my )?(?:study )?(?:release )?alert (?:still )?(?:trigger|fire|hold|apply) (?:at|with|using) (?:the )?(?:target|scheduled) (?:visit )?times$/i.test(
      q,
    )
  )
    return true
  return /^(?:(?:how )?(?:did|can|could|does|would) (?:changes in |the |different )?(?:visit timing|timing of visits|visit times|off[- ]schedule visits|off[- ]target visits) (?:affect|explain|alter|change) (?:the |our |my )?(?:results?|findings?|estimates?|shift|change|difference)|(?:check|compare|review|show(?: me)?) (?:the )?(?:visit timing(?: sensitivity)?|recorded (?:vs\.?|and|versus) scheduled (?:visit )?times))(?: (?:across|between|in|for) (?:the |our |these )?(?:study )?releases)?$/i.test(
    q,
  )
}

export function visitHistoryRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|can|would) you )?(?:please )?/i, '')
  return /^(?:(?:check|review|compare|show(?: me)?) (?:the )?(?:visit coverage|missed visits|missing visits|visit schedules?)|(?:which|how many|what) (?:scheduled )?visits (?:were missed|were missing|are missing)|were (?:there )?any (?:scheduled )?visits (?:missed|missing)|how (?:did|has) visit coverage changed?)(?: (?:across|between|in|for) (?:the |our |these )?(?:study )?releases)?$/i.test(
    q,
  )
}

export function historyRequest(text: string) {
  const q = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:could|can|would) you )?(?:please )?/i, '')
  return (
    alertRequest(text) ||
    timingRequest(text) ||
    visitHistoryRequest(text) ||
    scaleRequest(text) ||
    /^(?:how (?:did|have) |did |have )?(?:missing (?:data|measurements|values|results)|changes in (?:missingness|completeness)) (?:affect(?:ed)?|changed?|alter(?:ed)?|explain(?:ed)?) (?:the |our |my )?(?:results|findings|estimates|shift)(?: (?:across|between) (?:study )?releases)?$/i.test(
      q,
    ) ||
    /^(?:download|export|get|give me|show me) (?:the )?r (?:script|code|replay) (?:for|to (?:verify|reproduce)) (?:the |my |our )?(?:study )?release (?:history|estimates|results)$/i.test(
      q,
    ) ||
    /^(?:download|export|get|give me|reproduce|verify) (?:the |my |our )?(?:study )?release (?:history|estimates|results)(?: (?:with|in|using) r)?$/i.test(
      q,
    ) ||
    /^(?:(?:show|plot|compare|review|summari[sz]e|chart)(?: me)? )?(?:(?:all|the|my|our|this) )*(?:study )?release(?: history|s| comparisons?| results| estimates| trends?)$/i.test(
      q,
    ) ||
    /^(?:did|have|has) (?:the |our |my )?(?:results?|estimates?|findings?) (?:held|hold) up across (?:the |our |these )?(?:study )?releases$/i.test(
      q,
    ) ||
    /^(?:how (?:did|have|has)|what) (?:the |our |my )?(?:(?:results?|estimates?|findings?|effects?) )?change[d]? (?:across|between|over|with) (?:the |our |my |these )?(?:study )?releases$/i.test(
      q,
    )
  )
}

type Attempt = {
  turn: string
  created: string
  label: string
  baseline: string
  watch?: string
  status: string
  detail: string
  sources: Source[]
  reuse?: ReleaseRecord['reuse']
  validation?: string
  visits?: {
    name: string
    visit: string | null
    coverage?: StudyCheck['tables'][number]['coverage']
    schedule: Omit<StudyCheck['tables'][number]['schedule'][number], 'records'>[]
  }[]
  protocol?: Source | null
  schedule?: StudyCheck['schedule']
  binding?: StudyCheck['binding']
  settings?: Pick<
    StorageReport['result']['plan'],
    | 'method'
    | 'family'
    | 'event'
    | 'field'
    | 'visit'
    | 'unit'
    | 'window'
    | 'predictors'
    | 'key'
    | 'categorical'
    | 'bindings'
    | 'participant'
    | 'site'
  >
}
type Entry = {
  alertReview?: AlertReview | null
  timing?: Sensitivity['timing']
  repeated?: RepeatedAudit
  turn: string
  label: string
  n: number
  term: Fit['terms'][number]
  digests: string[]
  alert: boolean
  delta: number
  scaleCheck?: Sensitivity['scaleCheck']
  common?: number
  shared?: Pick<Sensitivity['rows'][number], 'n' | 'term'>[]
  rosterSize?: number
  missingBefore?: number
  missingNow?: number
  gaps?: Sensitivity['gaps']
  availability?: Sensitivity['availability']
  sharedDelta?: number
  explanation?: string
}
type Group = {
  watch: string
  baseline: string
  threshold?: number | null
  reference: NonNullable<ReleaseRecord['reference']>
  outcome: string
  method: string
  ratio: boolean
  predictors: string[]
  coding: NonNullable<Fit['investigation']>['coding']
  entries: Entry[]
}
const fmt = (x: number) => (x > 0 ? '+' : '') + String(+x.toPrecision(5))

export function gapSummary(
  data: Pick<Sensitivity, 'gaps' | 'rosterSize' | 'missingBefore' | 'missingNow'>,
) {
  if (!data.gaps?.length)
    return data.rosterSize === undefined
      ? ''
      : 'No one linked in both releases entered or left the analysis because of missing model fields.'
  const fields = data.gaps
    .map((g) => g.field + ' (' + g.recovered + ' restored, ' + g.lost + ' newly missing)')
    .join(', ')
  return (
    'The roster includes ' +
    data.rosterSize +
    ' people linked in both releases. ' +
    (data.missingBefore != null && data.missingNow != null
      ? data.missingBefore +
        ' gained complete records and ' +
        data.missingNow +
        ' lost complete records. '
      : '') +
    'Field changes for those participants · ' +
    fields +
    '. One person can contribute to several fields. Roster fits use each release’s complete cases within that roster. Shared fits require complete records both times.'
  )
}

export function describeHistory(group: Group) {
  const rows = group.entries
  const flagged = rows.filter((r) => r.scaleCheck?.patterns.length)
  if (flagged.length)
    return (
      rows.length +
      ' verified ' +
      (rows.length === 1 ? 'release' : 'releases') +
      '. Check measurement scales for ' +
      flagged.map((r) => r.label).join(', ') +
      '. Raw shifts and alert thresholds may compare different scales. Review the paired measurements before interpreting a change.'
    )
  const largest = rows.reduce((a, b) => (Math.abs(b.delta) > Math.abs(a.delta) ? b : a))
  const alerts = rows.filter((r) => r.alert).length
  const base = group.ratio ? 1 : 0
  const original = group.reference.term
  const includesNull = (term: Entry['term']) => term.low <= base && term.high >= base
  const reversed = rows.filter((r) => (original.value - base) * (r.term.value - base) < 0)
  const nullChanged = rows.filter((r) => includesNull(r.term) !== includesNull(original))
  const direction = [original, ...rows.map((r) => r.term)].every((t) => t.value > base)
    ? 'All estimates were above ' + base + '.'
    : [original, ...rows.map((r) => r.term)].every((t) => t.value < base)
      ? 'All estimates were below ' + base + '.'
      : reversed.length
        ? 'Direction reversed relative to the original in ' +
          reversed.map((r) => r.label).join(', ') +
          '.'
        : 'At least one estimate equaled the null of ' + base + '.'
  const intervals = nullChanged.length
    ? 'Whether the interval included ' +
      base +
      ' changed in ' +
      nullChanged.map((r) => r.label).join(', ') +
      '.'
    : 'All 95% intervals ' + (includesNull(original) ? 'included ' : 'excluded ') + base + '.'
  const shift =
    largest.delta === 0
      ? 'The estimates were unchanged.'
      : (rows.length === 1 ? 'The estimate shifted by ' : 'The largest shift was ') +
        fmt(largest.delta) +
        ' for ' +
        largest.label +
        ' relative to the original.'
  return (
    rows.length +
    ' verified ' +
    (rows.length === 1 ? 'release' : 'releases') +
    ' · ' +
    alerts +
    ' change ' +
    (alerts === 1 ? 'alert' : 'alerts') +
    '. ' +
    direction +
    ' ' +
    intervals +
    ' ' +
    shift +
    (group.reference.repeated
      ? ' Visits used per fit · original ' +
        group.reference.used +
        ' visits from ' +
        group.reference.repeated.participants +
        ' participants. ' +
        rows
          .filter((r) => r.repeated)
          .map(
            (r) =>
              r.label + ' · ' + r.n + ' visits from ' + r.repeated!.participants + ' participants.',
          )
          .join(' ')
      : '')
  )
}

export function visitSummary(a: Attempt) {
  if (!a.visits?.length)
    return a.validation ? 'No scheduled visits declared.' : 'No validation report available.'
  return a.visits
    .map(({ name, visit, coverage, schedule }) => {
      const due = schedule.reduce((sum, s) => sum + s.expected, 0)
      const missing = schedule.reduce((sum, s) => sum + s.missing, 0)
      const details = schedule.map((s) => {
        const counts = [
          s.expected ? s.missing + ' missing of ' + s.expected : 'none known to be due',
        ]
        if (s.outside) counts.push(s.outside + ' outside follow-up')
        if (s.shifted) counts.push(s.shifted + ' off target within window')
        if (s.ambiguous) counts.push(s.ambiguous + ' with multiple observations')
        return visit + ' ' + s.time + ' · ' + counts.join(', ')
      })
      return (
        name +
        ' · ' +
        missing +
        ' missing of ' +
        due +
        ' visits due. ' +
        (coverage?.unknown
          ? 'Eligibility unresolved for ' + coverage.unknown + ' participants. '
          : '') +
        details.join('. ') +
        '.'
      )
    })
    .join(' ')
}

export function releaseHistory(turns: Turn[]) {
  const attempts: Attempt[] = []
  const groups = new Map<string, Group>()
  for (const t of turns) {
    const r = t.plan.studyRelease
    if (!r) continue
    const check = r.validation
    const attempt: Attempt = {
      turn: t.id,
      created: t.created,
      label: r.label,
      baseline: r.baseline,
      watch: r.watch,
      status: t.status,
      detail:
        t.status === 'failed'
          ? t.notice
          : 'Paired reference unavailable. See the individual result.',
      reuse: r.reuse,
      sources: r.sources ?? check?.sources ?? [],
      validation: check?.digest,
      visits: check?.tables
        ?.filter((t) => t.schedule.length)
        .map(({ name, visit, coverage, schedule }) => ({
          name,
          visit,
          coverage,
          schedule: schedule.map(({ records: _, ...counts }) => counts),
        })),
      protocol: check?.protocol,
      schedule: check?.schedule ?? r.lockedSchedule?.rule,
      binding: check?.binding ?? r.lockedSchedule?.binding,
    }
    attempts.push(attempt)
    const fit = t.attachment?.storedFit
    const plan = t.attachment?.storedPlan
    const term = fit?.terms[0]
    const ref = r.reference
    if (
      t.status !== 'complete' ||
      !check?.passed ||
      !r.watch ||
      !ref ||
      !fit?.investigation ||
      !plan?.field ||
      !term ||
      term.label !== ref.term.label
    )
      continue
    const {
      method: analysis,
      family,
      event,
      field,
      visit,
      unit,
      window,
      predictors,
      key: joinKey,
      categorical,
      bindings,
      participant,
      site,
    } = plan
    attempt.settings = {
      method: analysis,
      family,
      event,
      field,
      visit,
      unit,
      window,
      predictors,
      key: joinKey,
      categorical,
      bindings,
      participant,
      site,
    }
    const ratio = plan.family === 'logistic' || plan.family === 'cox'
    const method =
      plan.family === 'cox'
        ? 'Hazard ratio'
        : plan.family === 'logistic'
          ? 'Odds ratio'
          : plan.family === 'repeated'
            ? 'Marginal coefficient'
            : 'Coefficient'
    const meta = {
      watch: r.watch,
      baseline: r.baseline,
      threshold: r.threshold,
      reference: ref,
      outcome: plan.field,
      method,
      ratio,
      predictors: plan.predictors ?? [],
      coding: fit.investigation.coding,
    }
    // Keep restarted watches and changes in runner or reference fit separate.
    const key = JSON.stringify(meta)
    const group = groups.get(key) ?? { ...meta, entries: [] as Entry[] }
    const delta = term.value - ref.term.value
    attempt.detail = r.sensitivity?.scaleCheck?.patterns.length
      ? 'Review measurement scale · raw shift ' + fmt(delta)
      : (r.alert ? 'Change alert' : 'No change alert') + ' · shift ' + fmt(delta)
    if (r.alertReview) {
      attempt.detail += '. ' + r.alertReview.detail
      if (r.alertReview.timingNote) attempt.detail += ' ' + r.alertReview.timingNote
    }
    const d = fit.investigation.diagnostics
    group.entries.push({
      repeated:
        fit.panel && d?.family === 'repeated'
          ? {
              panel: fit.panel,
              participants: d.participants,
              singletons: d.singletons,
              largest: d.largest,
            }
          : undefined,
      turn: t.id,
      label: r.label,
      n: fit.used,
      term,
      digests: attempt.sources.map((s) => s.sha256),
      alert: r.alert,
      alertReview: r.alertReview,
      delta,
      timing: r.sensitivity?.timing,
      scaleCheck: r.sensitivity?.scaleCheck,
      common: r.sensitivity?.common,
      shared:
        r.sensitivity?.rows.length === 4
          ? r.sensitivity.rows.slice(1, 3).map(({ n, term }) => ({ n, term }))
          : undefined,
      rosterSize: r.sensitivity?.rosterSize,
      missingBefore: r.sensitivity?.missingBefore,
      missingNow: r.sensitivity?.missingNow,
      gaps: r.sensitivity?.gaps,
      availability: r.sensitivity?.availability,
      sharedDelta: r.sensitivity?.sharedDelta,
      explanation: r.sensitivity?.explanation,
    })
    groups.set(key, group)
  }
  return { attempts, groups: [...groups.values()] }
}
