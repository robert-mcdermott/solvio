import { parseTable, type Dataset } from './dataset.ts'
import { isMissing, measurement } from './descriptive.ts'
import { comparisons, type Comparison } from './survivalInference.ts'
import { riskModels, type RiskSettings } from './competingModels.ts'
import { csvCell } from './csv.ts'

// A negative time here denotes censoring in the fictional fixture only.
export const legacySurvivalExample =
  'Participant,Months,Death,Cohort\n' +
  [
    [2, 3, 5, -5, 6, 8, 9, -10, 11, 12, 14, -15, 17, 18, -19, 21, -22, -24],
    [4, -6, 7, 9, -9, 10, -12, 13, -14, 16, -17, 18, -19, -20, 22, -23, -24, -24],
  ]
    .flatMap((times, i) =>
      times.map((t, j) =>
        ['S' + (i * 18 + j + 1), Math.abs(t), t > 0 ? 1 : 0, i ? 'Cohort B' : 'Cohort A'].join(','),
      ),
    )
    .join('\n') +
  '\n'
// Keep the four-column fixture recognizable for previously exported v1 runs.
const ages = [
  68, 54, 72, 61, 57, 49, 75, 64, 59, 70, 51, 63, 67, 56, 48, 65, 55, 60, 74, 62, 53, 68, 49, 58,
  69, 55, 59, 71, 51, 63, 66, 54, 57, 64, 61, 50,
]
export const survivalExample =
  legacySurvivalExample
    .trimEnd()
    .split('\n')
    .map((line, i) => line + ',' + (i === 0 ? 'Age (years)' : ages[i - 1]))
    .join('\n') + '\n'
const examples = [survivalExample, legacySurvivalExample].map((csv) => parseTable(csv, ','))
export const wantsIncidence = (q: string) =>
  /\b(?:fine[ –-]?(?:and[ –-])?gray|subdistribution|cause[ -]specific|competing[ -](?:risks?|events?)|cumulative incidence|aalen[ –-]johansen)\b/i.test(
    q,
  )
export const wantsSurvival = (s: string) =>
  wantsIncidence(s) ||
  /\b(time[ -]to[ -](?:event|relapse|death|recurrence|progression)|hazard ratios?|proportional hazards?|kaplan[\s–—-]*meier|km[ -](?:curve|plot|estimate)s?|survival[ -](?:curves?|plots?|analysis|estimates?|probability|probabilities|at|by|across|over)|(?:estimate|plot|graph|compare) (?:overall |progression[- ]free )?survival|numbers? at risk|log[ -]?rank|cox(?:['’]s)?[ -](?:models?|regression|ph|proportional[ -]hazards?))\b/i.test(
    s,
  )

export const kmFields = {
  id: 'Participant ID',
  time: 'Elapsed time',
  status: 'Event status',
  group: 'Cohort (optional)',
}
export const kmKeys = Object.keys(kmFields) as (keyof typeof kmFields)[]
export const units = ['hours', 'days', 'weeks', 'months', 'years']
export function requestedFollowUp(goal: string, unit: string) {
  const matches = [
    ...goal.matchAll(
      /\b(?:at|by|after)\s+(\d+(?:\.\d+)?)\s*(hours?|days?|weeks?|months?|years?)\b/gi,
    ),
  ]
  if (!matches.length) return {}
  if (matches.length > 1)
    return {
      warning: 'Choose one follow-up time to save with this chart. Save another time separately.',
    }
  const [, value, scale] = matches[0]
  if (scale.toLowerCase().replace(/s$/, '') !== unit.replace(/s$/, ''))
    return {
      warning: 'The requested time uses different units. Enter the follow-up time in ' + unit + '.',
    }
  return { time: Number(value) }
}

export type SurvivalPlan = {
  columns: Record<keyof typeof kmFields, number>
  event: string
  censored: string
  unit: string
  origin: string
  endpoint: string
  competing?: { code: string; name: string }
  comparison?: Comparison
  risks?: RiskSettings
}
const aliases = {
  id: ['id', 'participant', 'participantid', 'patientid', 'subjectid', 'subject'],
  time: [
    'time',
    'duration',
    'elapsedtime',
    'followup',
    'followuptime',
    'survivaltime',
    'timetoevent',
    ...units,
  ],
  status: ['event', 'status', 'death', 'eventstatus', 'eventobserved', 'eventtype', 'statuscode'],
  group: ['cohort', 'group', 'arm', 'stratum', 'treatment'],
}
export function isSurvivalExample(t: Dataset) {
  return examples.some(
    (example) =>
      t.rows.length === example.rows.length &&
      JSON.stringify(t.columns) === JSON.stringify(example.columns) &&
      JSON.stringify(t.rows) === JSON.stringify(example.rows),
  )
}
export function initialSurvival(t: Dataset, goal = ''): SurvivalPlan {
  const columns = Object.fromEntries(
    kmKeys.map((k) => {
      const matches = t.columns.flatMap((name, i) =>
        aliases[k].includes(name.toLowerCase().replace(/[ _-]/g, '')) ? [i] : [],
      )
      return [k, matches.length === 1 ? matches[0] : -1]
    }),
  ) as SurvivalPlan['columns']
  // Preselect only for an explicit request with more than one mapped group.
  const compare =
    columns.group >= 0 &&
    /\blog[ –-]?rank\b/i.test(goal) &&
    !/\b(?:no|not|without|avoid|skip|omit|exclude|don['’]t)\b/i.test(goal) &&
    new Set(t.rows.map((row) => row[columns.group].trim()).filter(Boolean)).size > 1
  const options = compare
    ? { comparison: { logRank: true, cox: false, reference: '', covariates: [] } }
    : {}
  const base = isSurvivalExample(t)
    ? {
        columns,
        event: '1',
        censored: '0',
        unit: 'months',
        origin: 'Enrollment',
        endpoint: 'Death from any cause',
      }
    : { columns, event: '', censored: '', unit: '', origin: '', endpoint: '' }
  const groups = columns.group < 0 ? [] : [...new Set(t.rows.map((r) => r[columns.group]))]
  const aj = wantsIncidence(goal) || statusCodes(t, columns.status).length === 3
  const causeSpecific = /\b(?:cause[ -]specific|cox)\b/i.test(goal)
  const fineGray =
    /\b(?:fine[ –-]?(?:and[ –-])?gray|subdistribution|adjusted (?:cumulative )?incidence)\b/i.test(
      goal,
    )
  if (
    !/\b(?:no|not|without|avoid|skip|omit|exclude|don['’]t)\b/i.test(goal) &&
    (causeSpecific ||
      fineGray ||
      /\b(?:cox|hazard ratios?|proportional hazards?|adjust(?:ed|ing)? (?:for|by)|control(?:ling|led)? for|account(?:ing)? for|with covariates?)\b/i.test(
        goal,
      ))
  ) {
    const words = ' ' + goal.toLowerCase().replace(/[^a-z0-9]+/g, ' ') + ' '
    const covariates = t.columns.flatMap((name, i) => {
      const key = name
        .replace(/\s*\([^)]*\)$/, '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, ' ')
        .trim()
      return key &&
        !Object.values(columns).includes(i) &&
        words.includes(' ' + key + ' ') &&
        t.rows.every((r) => measurement(r[i]) !== null)
        ? [i]
        : []
    })
    if (aj)
      return {
        ...base,
        competing: { code: '', name: '' },
        risks: {
          fineGray: fineGray || !causeSpecific,
          ...(fineGray || !causeSpecific ? { uncertainty: true } : {}),
          causeSpecific,
          reference: groups.length > 1 ? groups[0] : '',
          covariates,
        },
      }
    return {
      ...base,
      comparison: {
        logRank: compare,
        cox: true,
        reference: groups.length > 1 ? groups[0] : '',
        covariates,
      },
    }
  }
  if (aj) return { ...base, competing: { code: '', name: '' } }
  return { ...options, ...base }
}
const label = (s: string, max: number) =>
  typeof s === 'string' &&
  s.trim() !== '' &&
  s.length <= max &&
  !/[\p{Cc}\p{Cf}\p{Cs}\uFFFE\uFFFF]/u.test(s)
export function statusCodes(table: Dataset, i: number) {
  if (i < 0 || i >= table.columns.length) return []
  const codes = new Set<string>()
  for (const row of table.rows) {
    const value = row[i]
    if (!isMissing(value, 'common') && label(value, 32)) codes.add(value)
    if (codes.size > 3) break
  }
  return [...codes]
}

type Observation = { time: number; event: boolean; competing?: boolean }
type Group = { name: string; observations: Observation[] }
export function checkSurvival(table: Dataset, plan: SurvivalPlan): Group[] {
  const c = plan.columns
  if (
    !c ||
    kmKeys.some(
      (k) =>
        !Number.isInteger(c[k]) || c[k] < (k === 'group' ? -1 : 0) || c[k] >= table.columns.length,
    )
  )
    throw Error('Choose an ID, elapsed time and event status column.')
  if (new Set(kmKeys.map((k) => c[k])).size !== 4)
    throw Error('Use a different column for each field.')
  if (!units.includes(plan.unit)) throw Error('Select the time unit.')
  const header = table.columns[c.time].toLowerCase()
  if (units.includes(header) && header !== plan.unit)
    throw Error('The elapsed time header disagrees with the time unit.')
  if (!label(plan.origin, 48) || !label(plan.endpoint, 64))
    throw Error('Describe the common time origin and the event.')
  const codes = statusCodes(table, c.status)
  if (plan.competing) {
    if (plan.comparison)
      throw Error('Cumulative incidence cannot use the ordinary log-rank or Cox comparison.')
    if (!label(plan.competing.name, 64) || !plan.competing.code || !plan.event)
      throw Error('Name the competing event and select distinct target and competing codes.')
    if (plan.competing.name.trim().toLowerCase() === plan.endpoint.trim().toLowerCase())
      throw Error('Use different names for the target and competing events.')
  } else if (codes.length > 2)
    throw Error(
      'More than two status codes. Review the competing events and censoring definitions.',
    )
  const selected = [plan.event, plan.censored, plan.competing?.code ?? ''].filter((v) => v !== '')
  if (
    !codes.length ||
    selected.length !== codes.length ||
    !codes.every((v) => selected.includes(v))
  )
    throw Error(
      'Assign each observed code exactly once, as an event, a competing event when applicable, or censoring.',
    )
  const groups = new Map<string, Observation[]>()
  const ids = new Map<string, number>()
  for (const [i, r] of table.rows.entries()) {
    const id = r[c.id],
      code = r[c.status],
      time = measurement(r[c.time])
    const name = c.group < 0 ? 'All participants' : r[c.group]
    const row = 'Data row ' + (i + 1) + ' · '
    if (isMissing(id, 'common') || !label(id, 240))
      throw Error(row + 'Missing or invalid participant ID.')
    if (ids.has(id))
      throw Error(
        row + 'Same participant ID as row ' + ids.get(id) + '. Use one row per participant.',
      )
    ids.set(id, i + 1)
    if (time === null || time < 0)
      throw Error(row + 'Use a nonnegative elapsed time in decimal notation.')
    if (isMissing(code, 'common') || !label(code, 32) || !selected.includes(code))
      throw Error(row + 'Missing or invalid status.')
    if (isMissing(name, 'common') || !label(name, 24))
      throw Error(row + 'Use a cohort label of 1–24 characters.')
    if (!groups.has(name)) groups.set(name, [])
    if (groups.size > 4)
      throw Error('Use up to four cohorts or choose a single curve for all participants.')
    groups.get(name)!.push({
      time,
      event: code === plan.event,
      ...(plan.competing ? { competing: code === plan.competing.code } : {}),
    })
  }
  if (table.rows.every((r) => Number(r[c.time]) === 0))
    throw Error('At least one participant must have positive follow-up.')
  return [...groups].map(([name, observations]) => ({ name, observations }))
}

type Step = {
  time: number
  risk: number
  events: number
  censored: number
  survival: number
  incidence?: { competing: number; target: number; other: number }
  lower: number | null
  upper: number | null
}
export type Curve = {
  name: string
  n: number
  events: number
  median: number | null
  steps: Step[]
}
const medianTolerance = Number.EPSILON * 8

export function medianPlateau(curve: Curve, unit: string) {
  if (curve.median === null) return null
  const start = curve.median
  const crossing = curve.steps.find((s) => s.time === start)
  if (!crossing || Math.abs(crossing.survival - 0.5) > medianTolerance) return null
  const end = curve.steps.find((s) => s.time > start && s.survival < 0.5 - medianTolerance)?.time
  if (end === undefined) return null
  const midpoint = Number((start + (end - start) / 2).toPrecision(12))
  return `${curve.name} reached 50% at ${start} ${unit} and fell below it at ${end} ${unit}. The midpoint convention gives ${midpoint} ${unit}.`
}

export function kaplanMeier(group: Group): Curve {
  const sorted = [...group.observations].sort((a, b) => a.time - b.time)
  const n = sorted.length,
    steps: Step[] = []
  let logSurvival = 0,
    correction = 0,
    greenwood = 0,
    total = 0,
    median: number | null = null
  for (let i = 0; i < n;) {
    const time = sorted[i].time,
      risk = n - i
    let events = 0,
      censored = 0
    // The pre-time risk set includes everyone censored at this same time.
    while (i < n && sorted[i].time === time) {
      if (sorted[i].event) events++
      else censored++
      i++
    }
    total += events
    // Sum log factors with compensation so long runs of events do not shift
    // a 50% crossing by one observation. Keep the terminal zero exact.
    if (events && events < risk) {
      const increment = Math.log1p(-events / risk) - correction
      const next = logSurvival + increment
      correction = next - logSurvival - increment
      logSurvival = next
      greenwood += events / (risk * (risk - events))
    }
    const survival = events === risk ? 0 : Math.exp(logSurvival)
    if (median === null && survival <= 0.5 + medianTolerance) median = time
    let lower = null,
      upper = null
    if (survival > 0 && survival < 1) {
      const hazard = -logSurvival
      const width = (1.959963984540054 * Math.sqrt(greenwood)) / hazard
      lower = Math.exp(-hazard * Math.exp(width))
      upper = Math.exp(-hazard * Math.exp(-width))
    }
    steps.push({ time, risk, events, censored, survival, lower, upper })
  }
  return { name: group.name, n, events: total, median, steps }
}

// Two absorbing causes. Use the same pre-event probability and denominator for
// both increments. Track Var(S), Cov(S,F) and Var(F) by the multinomial delta
// recursion for event-free survival S and target cumulative incidence F.
function aalenJohansen(group: Group): Curve {
  const rows = [...group.observations].sort((a, b) => a.time - b.time)
  const n = rows.length,
    steps: Step[] = []
  let survival = 1,
    target = 0,
    other = 0,
    total = 0,
    vs = 0,
    cov = 0,
    vf = 0
  for (let i = 0; i < n;) {
    const time = rows[i].time,
      risk = n - i
    let events = 0,
      competing = 0,
      censored = 0
    while (i < n && rows[i].time === time) {
      const row = rows[i++]
      if (row.event) events++
      else if (row.competing) competing++
      else censored++
    }
    total += events
    const a = events / risk,
      q = (risk - events - competing) / risk,
      w = survival ** 2 / risk
    vf = Math.max(0, vf + 2 * a * cov + a * a * vs + w * a * (1 - a))
    cov = q * (cov + a * vs) - w * q * a
    vs = q * q * vs + w * q * (1 - q)
    target = Math.min(1, target + survival * a)
    other = Math.min(1, other + (survival * competing) / risk)
    survival *= q
    const half = 1.959963984540054 * Math.sqrt(vf)
    steps.push({
      time,
      risk,
      events,
      censored,
      survival,
      incidence: { competing, target, other },
      lower: half ? Math.max(0, target - half) : null,
      upper: half ? Math.min(1, target + half) : null,
    })
  }
  return { name: group.name, n, events: total, median: null, steps }
}

export const competingCount = (c: Curve) =>
  c.steps.reduce((n, s) => n + (s.incidence?.competing ?? 0), 0)

// Risk immediately before t, survival immediately after t, never extend follow-up.
export function endTime(curves: Curve[]) {
  return Math.max(...curves.map((c) => c.steps[c.steps.length - 1].time))
}

export function atTime(curve: Curve, time: number) {
  const steps = curve.steps
  let lo = 0,
    hi = steps.length
  while (lo < hi) {
    const mid = (lo + hi) >>> 1
    if (steps[mid].time < time) lo = mid + 1
    else hi = mid
  }
  const next = steps[lo],
    exact = next?.time === time
  const point = exact ? next : steps[lo - 1]
  return {
    time,
    risk: next?.risk ?? 0,
    events: exact ? next.events : 0,
    censored: exact ? next.censored : 0,
    ...(steps[0].incidence
      ? {
          incidence: next
            ? {
                target: point?.incidence?.target ?? 0,
                other: point?.incidence?.other ?? 0,
                competing: exact ? next.incidence!.competing : 0,
              }
            : null,
        }
      : {}),
    survival: next ? (point?.survival ?? 1) : null,
    lower: next ? (point?.lower ?? null) : null,
    upper: next ? (point?.upper ?? null) : null,
  }
}
export function riskTicks(max: number) {
  const power = 10 ** Math.floor(Math.log10(max / 6))
  const spacing =
    [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].map((n) => n * power).find((n) => n >= max / 6) ?? max
  const ticks = [0]
  for (let i = 1; i <= 6; i++) {
    const t = Number((i * spacing).toPrecision(12))
    if (t >= max) break
    ticks.push(t)
  }
  if (max - ticks[ticks.length - 1] < max / 11) ticks.pop()
  return [...ticks, max]
}
export function survivalReport(table: Dataset, plan: SurvivalPlan) {
  const curves = checkSurvival(table, plan).map(plan.competing ? aalenJohansen : kaplanMeier)
  return {
    schema: plan.risks
      ? 'solvio.incidence.v2'
      : plan.competing
        ? 'solvio.incidence.v1'
        : plan.comparison
          ? 'solvio.survival.v2'
          : 'solvio.kaplan-meier.v1',
    sha256: table.sha256,
    synthetic: isSurvivalExample(table),
    plan,
    curves,
    ...(plan.risks ? { models: riskModels(table, plan, curves, plan.risks) } : {}),
    inference: plan.comparison ? comparisons(table, plan, curves, plan.comparison) : undefined,
  }
}
export type SurvivalReport = ReturnType<typeof survivalReport>
export function eventCSV(report: SurvivalReport) {
  const { plan } = report
  return (
    [
      [
        'Source SHA-256',
        'Example',
        'Endpoint',
        'Origin',
        'Time unit',
        'Cohort',
        'Time',
        'At risk before',
        'Events',
        'Censored',
        ...(plan.competing
          ? [
              'Competing event',
              'Competing count',
              'Other cumulative incidence',
              'Event-free probability',
              'Target cumulative incidence',
            ]
          : ['Survival']),
        'Lower 95%',
        'Upper 95%',
      ],
      ...report.curves.flatMap((c) =>
        c.steps.map((s) => [
          report.sha256,
          report.synthetic ? 'Synthetic' : '',
          plan.endpoint,
          plan.origin,
          plan.unit,
          c.name,
          s.time,
          s.risk,
          s.events,
          s.censored,
          ...(s.incidence
            ? [
                plan.competing!.name,
                s.incidence.competing,
                s.incidence.other,
                s.survival,
                s.incidence.target,
              ]
            : [s.survival]),
          s.lower,
          s.upper,
        ]),
      ),
    ]
      .map((row) => row.map(csvCell).join(','))
      .join('\r\n') + '\r\n'
  )
}
export function readSurvival(table: Dataset, text: string) {
  if (text.length > 4000000) throw Error('Select a smaller run JSON.')
  const raw = JSON.parse(text)
  if (!table.sha256 || raw?.sha256 !== table.sha256)
    throw Error('Select the original table. The file fingerprint differs or is unavailable.')
  const p = raw.plan as SurvivalPlan
  if (!p?.columns) throw Error('Missing survival settings.')
  const { event, censored, unit, origin, endpoint } = p
  const columns = Object.fromEntries(
    kmKeys.map((k) => [k, p.columns[k]]),
  ) as SurvivalPlan['columns']
  const plan: SurvivalPlan = { columns, event, censored, unit, origin, endpoint }
  if (p.competing) plan.competing = { code: p.competing.code, name: p.competing.name }
  if (p.risks) {
    const { fineGray, causeSpecific, reference, covariates } = p.risks
    plan.risks = {
      fineGray,
      causeSpecific,
      reference,
      covariates,
      ...(p.risks.uncertainty ? { uncertainty: true } : {}),
    }
  }
  if (p.comparison) {
    const { logRank, cox, reference, covariates } = p.comparison
    plan.comparison = {
      logRank,
      cox,
      reference,
      covariates,
      ...(p.comparison.kmCheck ? { kmCheck: true } : {}),
    }
  }
  const result = survivalReport(table, plan)
  if (result.models || (result.inference && raw.inference)) {
    // Recompute the fit. Permit floating-point drift only for derived test and
    // model quantities. Counts, times, settings and degrees of freedom stay exact.
    const normalize = (expected: unknown, saved: unknown) => {
      if (!expected || typeof expected !== 'object' || !saved || typeof saved !== 'object') return
      const fields = saved as Record<string, unknown>
      for (const [key, value] of Object.entries(expected)) {
        const other = fields[key]
        if (
          typeof value === 'number' &&
          typeof other === 'number' &&
          key !== 'df' &&
          Math.abs(value - other) <= 1e-9 * Math.abs(value)
        ) {
          fields[key] = value
        } else normalize(value, other)
      }
    }
    normalize(result.inference, raw.inference)
    normalize(result.models, raw.models)
  }
  // Math.exp and Math.log1p can round differently across JS engines. Normalize
  // only recalculated probabilities within tolerance, never counts or times.
  result.curves.forEach((curve, i) =>
    curve.steps.forEach((step, j) => {
      const saved = raw.curves?.[i]?.steps?.[j]
      for (const field of ['survival', 'lower', 'upper'] as const) {
        const expected = step[field],
          actual = saved?.[field]
        if (
          expected !== null &&
          typeof actual === 'number' &&
          actual >= 0 &&
          actual <= 1 &&
          Math.abs(expected - actual) <= 1e-12 * expected
        )
          saved[field] = expected
      }
    }),
  )
  const stable = (data: unknown) =>
    JSON.stringify(data, (_, v) =>
      v && typeof v === 'object' && !Array.isArray(v)
        ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
        : v,
    )
  if (stable(result) !== stable(raw))
    throw Error('Saved run differs from the recalculation. Use the original JSON.')
  return result.plan
}
