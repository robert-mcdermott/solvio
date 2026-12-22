import { externalTrajectory } from './trajectoryIntent.ts'
import { compare } from './trajectory.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, boundedMeasurement } from './descriptive.ts'
import { isSample, snapshot } from './resultSummary.ts'
import { privateColumn } from './tableGuide.ts'

export type MixedPlan = {
  subject: number
  time: number
  outcome: number
  group: number
  delta: number | null
  compare?: true
  investigate?: true
  pool?: true
  external?: string
  site?: string
  sharedSchedule?: true
  timeUnit?: string
  outcomeUnit?: string
}
type Visit = { n: number; mean: number; terminal: number }
type Bucket = {
  last: number[]
  m: number
  n: number
  x: number
  y: number
  xx: number
  xy: number
  yy: number
}
type Group = {
  name: string
  n: number
  visits: Visit[]
  buckets: Bucket[]
  ss: number
  gap: number
  baselineGap: number | null
  baselineMeans: [number, number] | null
}
type Fit = { base: number; change: number; v00: number; v01: number; v11: number }
export type MixedFigure = {
  kind: 'mixed'
  times: number[]
  time: string
  outcome: string
  center: number
  delta: number
  noise: number
  random: number
  arms: (Group & Fit)[]
}
const sum = (a: number[]) => a.reduce((v, w) => v + w, 0)
export const fmtMixed = (v: number) => String(+v.toPrecision(5))
const z = 1.959963984540054
export function mixedGoal(q: string, attached = false) {
  return (
    /\b(?:mixed[ -](?:effects?|models?)|(?:natural |cubic )?splines?|(?:participant|subject)[ -]level cross[ -]validation|random (?:intercepts?|slopes?)|(?:quadratic|nonlinear) (?:trajector(?:y|ies)|growth|trends?)|irregular (?:visits?|times?|schedules?)|longitudinal|repeated[ -](?:measures?|measurements?|visits?)|missing visits?|informative dropout|(?:trajectories|trends?|change[ds]?|vary|varied) (?:over time|across visits))\b/i.test(
      q,
    ) &&
    (attached ||
      /\b(?:fit|run|investigate|evaluate|impute|use multiple imputation|perform multiple imputation|train|validate|analy[sz]e|model my|plot|compare|csv|tsv|dataset|my data|our data)\b/i.test(
        q,
      )) &&
    !/\b(?:pubmed|literature|studies|papers?|publications?|review articles?|explain how|what is|write code|don't|do not|never|instead of|docker|podman|slurm|nextflow)\b/i.test(
      q,
    )
  )
}
export function mixedPlan(t: Dataset, q: string): MixedPlan {
  const mentioned = (name: string) =>
    q
      .toLowerCase()
      .split(/[^a-z0-9_]+/)
      .includes(name.toLowerCase())
  const find = (re: RegExp) => {
    const matches = t.columns.flatMap((v, i) => (re.test(v.replace(/[ _-]/g, '')) ? [i] : []))
    const specific = matches.filter((i) => mentioned(t.columns[i]))
    return specific.length === 1 ? specific[0] : matches.length === 1 ? matches[0] : -1
  }
  const subject = find(
    /^(?:(?:patient|participant|person|subject|child|individual|rat|mouse)(?:id)?|id|pid)$/i,
  )
  const time = find(
    /^(?:time|visit|day|week|month|year|age|timepoint|visitday|visitweek|visitnumber|days|weeks|months|years)$/i,
  )
  const group = /\b(?:no group(?:ing)?|without group(?:ing)?|overall only)\b/i.test(q)
    ? -1
    : find(/^(?:arm|group|sex|treatment|condition|treatmentarm|cohort)$/i)
  const times = new Map<number, number>()
  if (time >= 0)
    for (const row of t.rows) {
      const at = boundedMeasurement(row[time], 17)
      if (at !== null) times.set(at, (times.get(at) ?? 0) + 1)
    }
  const irregular = times.size > 40 || (times.size >= 3 && [...times.values()].some((n) => n < 3))
  const choices = t.columns
    .map((_, i) => i)
    .filter(
      (i) =>
        ![subject, time, group].includes(i) &&
        !privateColumn(t.columns[i]) &&
        t.rows.every((r) => isMissing(r[i], 'common') || boundedMeasurement(r[i], 17) !== null),
    )
  const named = choices.filter((i) => mentioned(t.columns[i]))
  return {
    subject,
    time,
    group,
    outcome: named.length === 1 ? named[0] : choices.length === 1 ? choices[0] : -1,
    delta: null,
    ...(compareGoal(q) ||
    (time >= 0 &&
      !/\b(?:dropout|scheduled|common schedule|random intercept)\b/i.test(q) &&
      irregular)
      ? {
          compare: true as const,
          investigate: true as const,
          pool: /\b(?:without|avoid|skip|no) (?:multiple )?imput\w*/i.test(q)
            ? undefined
            : (true as const),
        }
      : {}),
  }
}
export function compareGoal(q: string) {
  if (
    externalTrajectory(q) ||
    /\b(?:multiple imputations?|imput\w*|pool(?:ed)? uncertainty|pool(?:ed)? intervals?)\b/i.test(q)
  )
    return true
  return /\b(?:missing visits?|(?:dropout|missingness) (?:bias|affect|change|alter|reverse)|splines?|cross[ -]validat\w*|held[ -]out|random slopes?|individual slopes?|participant[ -]specific slopes?|non[ -]?linear|quadratic|irregular|uneven|unbalanced|varying (?:times|schedules)|different (?:times|schedules)|curvature|model comparison|compare (?:the )?(?:longitudinal |trajectory )?(?:mixed[ -]effects? )?models?|best (?:fit|model)|aic)\b/i.test(
    q,
  )
}
export type Person = { name: string; values: Map<number, number | null> }
function summarize(name: string, people: Person[], times: number[], center: number) {
  const n = people.length
  if (n < 8)
    throw Error(
      'Use at least eight participants per group. Small samples still need careful review.',
    )
  const buckets = new Map<number, Bucket>()
  let gap = 0,
    ss = 0
  const ended: number[] = [],
    retained: number[] = []
  const visits = times.map(() => ({ n: 0, mean: 0, terminal: 0 }))
  for (const person of people) {
    const v = times.map((t) => person.values.get(t) ?? null)
    if (v[0] === null)
      throw Error(
        'Every participant needs an observed outcome at the first scheduled time. Check the ID, time and common schedule.',
      )
    const last = v.reduce<number>((a, y, i) => (y === null ? a : i), 0)
    ;(last === v.length - 1 ? retained : ended).push(v[0])
    let x = 0,
      y = 0,
      m = 0
    if (v.slice(0, last).includes(null)) gap++
    v.forEach((value, i) => {
      const r = visits[i]
      if (i > last) r.terminal++
      if (value === null) return
      r.n++
      r.mean += (value - r.mean) / r.n
      x += (times[i] - times[0]) / (times.at(-1)! - times[0])
      y += value - center
      ss += (value - center) ** 2
      m++
    })
    const b = buckets.get(m) ?? {
      m,
      last: times.map(() => 0),
      n: 0,
      x: 0,
      y: 0,
      xx: 0,
      xy: 0,
      yy: 0,
    }
    b.last[last]++
    b.n++
    b.x += x
    b.y += y
    b.xx += x * x
    b.xy += x * y
    b.yy += y * y
    buckets.set(m, b)
  }
  if (visits.some((v) => v.n < 3))
    throw Error(
      'Each scheduled time needs at least three observed participants per group. Check groups and use common scheduled times.',
    )
  const baselineGap =
    ended.length >= 3 && retained.length >= 3
      ? sum(ended) / ended.length - sum(retained) / retained.length
      : null
  return {
    name,
    n,
    gap,
    visits,
    buckets: [...buckets.values()].sort((a, b) => a.m - b.m),
    ss,
    baselineGap,
    baselineMeans:
      baselineGap === null
        ? null
        : ([sum(ended) / ended.length, sum(retained) / retained.length] as [number, number]),
  }
}

// Profile REML for V_i / sigma² = I + r 11'. Separate 2×2 blocks
// parameterize the group-by-time interaction. Time spans [0,1].
function estimate(groups: Group[], times: number[], center: number) {
  const xs = times.map((t) => (t - times[0]) / (times.at(-1)! - times[0]))
  const df = sum(groups.map((g) => sum(g.visits.map((v) => v.n)) - 2))
  function profile(r: number) {
    let rss = 0,
      logdet = 0,
      trace = 0,
      quad = 0
    const fits = groups.map((g) => {
      let a = 0,
        b = 0,
        c = 0,
        d = 0,
        e = 0,
        h = g.ss
      g.visits.forEach((v, i) => {
        const x = xs[i],
          y = v.n * (v.mean - center)
        a += v.n
        b += v.n * x
        c += v.n * x * x
        d += y
        e += x * y
      })
      for (const u of g.buckets) {
        const k = r / (1 + u.m * r)
        a -= k * u.n * u.m * u.m
        b -= k * u.m * u.x
        c -= k * u.xx
        d -= k * u.m * u.y
        e -= k * u.xy
        h -= k * u.yy
        logdet += u.n * Math.log1p(u.m * r)
      }
      const det = a * c - b * b
      const base = (c * d - b * e) / det,
        change = (a * e - b * d) / det
      rss += h - base * d - change * e
      logdet += Math.log(det)
      for (const u of g.buckets) {
        const w = 1 / (1 + u.m * r)
        trace +=
          w * u.n * u.m - (w * w * (c * u.n * u.m * u.m - 2 * b * u.m * u.x + a * u.xx)) / det
        quad +=
          w *
          w *
          (u.yy +
            base ** 2 * u.n * u.m ** 2 +
            change ** 2 * u.xx -
            2 * base * u.m * u.y -
            2 * change * u.xy +
            2 * base * change * u.m * u.x)
      }
      return { base: base + center, change, v00: c / det, v01: -b / det, v11: a / det }
    })
    const noise = rss / df
    return { r, fits, noise, score: trace - quad / noise, objective: df * Math.log(noise) + logdet }
  }
  let best = profile(0)
  let previous = best
  for (let step = -15; step <= 20; step++) {
    const cur = profile(2 ** step)
    if (previous.score < 0 && cur.score >= 0) {
      let lo = previous.r,
        hi = cur.r
      for (let j = 0; j < 52; j++) {
        const mid = (lo + hi) / 2
        if (profile(mid).score < 0) lo = mid
        else hi = mid
      }
      const root = profile(hi)
      if (root.objective < best.objective) best = root
    }
    previous = cur
  }
  if (
    !Number.isFinite(best.objective) ||
    best.noise <= (sum(groups.map((g) => g.ss)) * 1e-10) / df ||
    previous.objective < best.objective ||
    previous.score <= 0
  )
    throw Error(
      'The model has too little residual variation or no stable variance estimate. Check the outcomes and visit schedule.',
    )
  const { noise, r } = best
  return {
    noise,
    random: r * noise,
    arms: groups.map((g, i) => {
      const { v00, v01, v11, ...coef } = best.fits[i]
      return { ...g, ...coef, v00: v00 * noise, v01: v01 * noise, v11: v11 * noise }
    }),
  }
}
export function mixedPoint(f: MixedFigure, g: Fit, i: number) {
  const x = (f.times[i] - f.times[0]) / (f.times.at(-1)! - f.times[0])
  return fittedPoint(g, x)
}
export function fittedPoint(g: Fit, x: number) {
  const fit = g.base + x * g.change
  const half = z * Math.sqrt(g.v00 + 2 * x * g.v01 + x * x * g.v11)
  return { fit, lower: fit - half, upper: fit + half }
}
export function mixedSummary(f: MixedFigure) {
  const [a, b] = f.arms
  const change = b ? b.change - a.change : a.change
  const half = z * Math.sqrt(a.v11 + (b?.v11 ?? 0))
  const weight = sum(f.arms.map((g) => g.visits.at(-1)!.terminal / g.n))
  const effect = b ? b.name + ' minus ' + a.name : 'Overall'
  const range = f.times.at(-1)! - f.times[0]
  const delta = weight * f.delta
  const fmt = fmtMixed
  const notes = [
    'Results',
    effect +
      ' change from ' +
      f.time +
      ' ' +
      f.times[0] +
      ' to ' +
      f.times.at(-1) +
      ' in ' +
      f.outcome +
      ' was ' +
      fmt(change) +
      ' (approximate 95% CI ' +
      fmt(change - half) +
      ' to ' +
      fmt(change + half) +
      '). ' +
      (Math.abs(change) <= half ? 'The interval includes zero.' : 'The interval excludes zero.'),
    ...f.arms.map(
      (g) =>
        g.name +
        ' · ' +
        g.n +
        ' participants, ' +
        sum(g.visits.map((v) => v.n)) +
        ' measurements. Slope ' +
        fmt(g.change / range) +
        ' per unit of ' +
        f.time +
        ' (95% CI ' +
        fmt((g.change - z * Math.sqrt(g.v11)) / range) +
        ' to ' +
        fmt((g.change + z * Math.sqrt(g.v11)) / range) +
        ').',
    ),
    'Sensitivity',
    ...f.arms.map(
      (g) =>
        g.name +
        ' · ' +
        g.visits.at(-1)!.terminal +
        ' missing at the final visit, ' +
        g.gap +
        ' with an earlier gap followed by a return.' +
        (g.baselineGap !== null
          ? ' Baseline mean difference (missing final minus observed final) ' +
            fmt(g.baselineGap) +
            '.'
          : ''),
    ),
    weight
      ? 'If missing final outcomes differ from model expectations by up to ±' +
        fmt(f.delta) +
        ' outcome units' +
        (b ? ' in opposite directions by group' : '') +
        ', the change estimate ranges from ' +
        fmt(change - delta) +
        ' to ' +
        fmt(change + delta) +
        '. ' +
        (delta >= Math.abs(change)
          ? 'This range reaches zero.'
          : 'This range stays on one side of zero.') +
        ' A shift of ' +
        fmt(Math.abs(change) / weight) +
        ' reaches zero. The range reflects the assumed shifts alone. It excludes sampling uncertainty.'
      : 'Everyone has a final measurement. No terminal shift is applied.',
    'Methods',
    'Gaussian random intercept per participant, shared variance components, linear time' +
      (b ? ', group and group × time' : '') +
      '. Restricted maximum likelihood on observed outcomes under missing at random conditional on modeled data. Intraclass correlation ' +
      fmt(f.random / (f.random + f.noise)) +
      '. Random intercept SD ' +
      fmt(Math.sqrt(f.random)) +
      ', residual SD ' +
      fmt(Math.sqrt(f.noise)) +
      '. Independent participants and constant residual variance assumed.',
    'Diagnostics',
    'Final absence may reflect administrative censoring or missed visits. Observed data alone cannot identify informative dropout. Check the schedule, linearity and plausibility of the assumed shift. Pointwise Wald intervals can be unreliable with few participants.' +
      (f.random === 0 ? ' Random-intercept variance estimated at zero.' : ''),
  ]
  return { notes, change, effect, weight }
}
export function runMixed(table: Dataset, p: MixedPlan, validation?: Dataset) {
  if (p.site && !p.external) throw Error('Site checks require a separate validation table.')
  if ((validation || p.external) && !p.investigate)
    throw Error('Select trajectory comparison before validating another cohort.')
  const { subject, time, outcome, group } = p
  const indices = [subject, time, outcome, ...(group === -1 ? [] : [group])]
  if (
    new Set(indices).size !== indices.length ||
    indices.some((i) => !Number.isInteger(i) || !table.columns[i])
  )
    throw Error('Choose distinct participant, time, outcome and optional group columns.')
  if (
    [outcome, time, group].some(
      (i) => i >= 0 && (privateColumn(table.columns[i]) || table.columns[i].length > 64),
    )
  )
    throw Error('Use short, non-identifying time, outcome and group labels.')
  const people = new Map<string, Person>(),
    schedule = new Set<number>(),
    levels = new Set<string>(),
    distinct = new Set<number>()
  let center = 0,
    n = 0
  for (const row of table.rows) {
    const id = row[subject],
      name = group === -1 ? 'All participants' : row[group]
    const t = boundedMeasurement(row[time], 17),
      y = boundedMeasurement(row[outcome], 17)
    if (
      isMissing(id, 'common') ||
      isMissing(name, 'common') ||
      name.length > 48 ||
      t === null ||
      Math.abs(t) > 1e8
    )
      throw Error(
        'Check participant IDs, numeric visit times and short, consistent group labels. These fields cannot be missing.',
      )
    if ((y === null && !isMissing(row[outcome], 'common')) || (y !== null && Math.abs(y) > 1e12))
      throw Error('Use a numeric continuous outcome. Missing values can be blank, NA, N/A or NULL.')
    const person = people.get(id) ?? { name, values: new Map<number, number | null>() }
    if (person.name !== name)
      throw Error('A participant changes groups. Use one fixed group per participant.')
    if (person.values.has(t))
      throw Error('Duplicate visit. Supply one row per participant and time.')
    person.values.set(t, y)
    people.set(id, person)
    schedule.add(t)
    levels.add(name)
    if (y !== null) {
      center += (y - center) / ++n
      distinct.add(y)
    }
  }
  if (distinct.size < 3)
    throw Error('Choose a continuous outcome with more than two distinct measurements.')
  if (group !== -1 && levels.size !== 2)
    throw Error('Select a two-level group or fit a single trend with no grouping.')
  if (p.compare) return compare(table, p, people, center, validation)
  if (schedule.size < 3 || schedule.size > 40)
    throw Error('Use 3 to 40 shared, scheduled times in one numeric unit.')
  const times = [...schedule].sort((a, b) => a - b)
  const groups = [...levels].sort().map((name) =>
    summarize(
      name,
      [...people.values()].filter((v) => v.name === name),
      times,
      center,
    ),
  )
  const model = estimate(groups, times, center)
  const delta = p.delta ?? Math.sqrt(model.noise)
  if (!(delta > 0 && delta <= 1e12))
    throw Error('Set a positive final outcome shift in outcome units.')
  const figure: MixedFigure = {
    kind: 'mixed',
    time: table.columns[time] + (p.timeUnit?.trim() ? ' (' + p.timeUnit.trim() + ')' : ''),
    outcome:
      table.columns[outcome] + (p.outcomeUnit?.trim() ? ' (' + p.outcomeUnit.trim() + ')' : ''),
    times,
    center,
    delta,
    ...model,
  }
  if (figure.time.length > 64 || figure.outcome.length > 64)
    throw Error('Use shorter labels and units (64 characters combined).')
  const { notes, change, effect } = mixedSummary(figure)
  const result = snapshot(
    'Longitudinal mixed-effects model',
    figure.outcome + ' · change over follow-up',
    [{ label: effect, value: change }],
    notes,
    isSample(table),
  )
  return { snapshot: result, figure, report: figure }
}
