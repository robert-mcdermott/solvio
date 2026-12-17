import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { parseTable } from '../src/dataset.ts'
import {
  atTime,
  checkSurvival,
  eventCSV,
  initialSurvival,
  kaplanMeier,
  medianPlateau,
  readSurvival,
  riskTicks,
  statusCodes,
  survivalExample,
  survivalReport,
  wantsSurvival,
} from '../src/survival.ts'

const input = (text = survivalExample) => ({
  ...parseTable(text, ','),
  name: 'unpublished.csv',
  sha256: 'a'.repeat(64),
})
const table = input()
const plan = initialSurvival(table)
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-12, a + ' differs from ' + b)
const fixture = input(
  'ID,Days,Status,Cohort\np1,0,0,A\np2,1,1,A\np3,2,1,A\np4,2,1,A\np5,2,0,A\np6,3,0,A\np7,4,1,A\np8,5,1,A',
)
const options = { ...plan, unit: 'days' }

test('hand calculation with tied censoring and events uses the entire pre-event risk set', () => {
  const c = survivalReport(fixture, options).curves[0]
  assert.equal(c.median, 4)
  assert.deepEqual(
    c.steps.map((s) => [s.risk, s.events, s.censored]),
    [
      [8, 0, 1],
      [7, 1, 0],
      [6, 2, 1],
      [3, 0, 1],
      [2, 1, 0],
      [1, 1, 0],
    ],
  )
  near(c.steps[2].survival, 4 / 7)
  near(c.steps[2].lower, 0.1718660155287752)
  assert.deepEqual(atTime(c, 2), c.steps[2])
  near(atTime(c, 2.5).survival, 4 / 7)
  assert.equal(atTime(c, 2.5).risk, 3)
  assert.equal(atTime(c, 2.5).events, 0)
  assert.equal(atTime(c, 0).lower, null)
  assert.equal(atTime(c, 5).survival, 0)
  assert.equal(atTime(c, 5).upper, null)
  assert.equal(atTime(c, 6).risk, 0)
  assert.equal(atTime(c, 6).survival, null)
})
test('the first 50% crossing is stable for a large uncensored cohort', () => {
  const observations = Array.from({ length: 10000 }, (_, i) => ({ time: i + 1, event: true }))
  const curve = kaplanMeier({ name: 'A', observations })
  assert.equal(curve.median, 5000)
  near(curve.steps[4999].survival, 0.5)
  near(curve.steps[9998].survival, 0.0001)
  assert.equal(curve.steps[9999].survival, 0)
})

test('preselect log-rank only for explicit requests with multiple cohorts', () => {
  assert.equal(
    initialSurvival(table, 'Compare curves with a log-rank test').comparison.logRank,
    true,
  )
  assert.equal(initialSurvival(table, 'Plot curves without log-rank').comparison, undefined)
  const single = input('id,time,event,arm\n1,3,1,A\n2,5,0,A\n')
  assert.equal(initialSurvival(single, 'Use log rank').comparison, undefined)
})

test('the alternative median spans censor-only times and requires a later drop', () => {
  const curve = (events) =>
    kaplanMeier({
      name: 'Group',
      observations: events.map((event, i) => ({ time: i + 1, event })),
    })
  const observed = curve([true, true, false, true])
  assert.equal(observed.median, 2)
  assert.match(medianPlateau(observed, 'days'), /midpoint convention gives 3 days/)
  assert.equal(medianPlateau(curve([true, true, false, false]), 'days'), null)
  assert.equal(medianPlateau(curve([true, true, true]), 'days'), null)
  assert.equal(medianPlateau(curve([false, false]), 'days'), null)
})

test('example, independent strata and no extrapolation', () => {
  const r = survivalReport(table, plan)
  assert.ok(r.synthetic)
  assert.deepEqual(
    r.curves.map((c) => [c.n, c.events, c.median]),
    [
      [18, 12, 14],
      [18, 8, 22],
    ],
  )
  assert.deepEqual(riskTicks(24), [0, 4, 8, 12, 16, 20, 24])
  assert.deepEqual(
    r.curves.map((c) => atTime(c, 12).risk),
    [9, 12],
  )
  assert.equal(atTime(r.curves[1], 24).censored, 2)
  assert.equal(atTime(r.curves[0], 0).survival, 1)
  const pooled = survivalReport(table, { ...plan, columns: { ...plan.columns, group: -1 } })
  assert.equal(pooled.curves[0].n, 36)
  for (const max of [0.031, 2.5, 10, 1e-90, 1e90, 112]) {
    const ticks = riskTicks(max)
    assert.equal(ticks[0], 0)
    assert.equal(ticks.at(-1), max)
    assert.ok(ticks.every((v, i) => !i || v > ticks[i - 1]))
  }
})
test('all censored, events at zero, and first time at or below one half', () => {
  const t = input('ID,Days,Status,Cohort\na,1,lost,A\nb,3,lost,A')
  const all = survivalReport(t, { ...options, event: '', censored: 'lost' }).curves[0]
  assert.equal(all.median, null)
  assert.equal(all.events, 0)
  assert.equal(atTime(all, 3).survival, 1)
  assert.equal(atTime(all, 3.1).survival, null)
  const events = survivalReport(input('ID,Days,Status,Cohort\na,0,1,A\nb,3,1,A'), {
    ...options,
    censored: '',
  }).curves[0]
  assert.equal(events.median, 0)
  assert.equal(atTime(events, 0).survival, 0.5)
  assert.equal(atTime(events, 3).survival, 0)
})
test('status mapping is explicit for uploads and every row is checked', () => {
  assert.deepEqual(statusCodes(fixture, 2), ['0', '1'])
  assert.equal(initialSurvival(fixture).event, '')
  assert.equal(initialSurvival(fixture).unit, '')
  for (const [patch, reason] of [
    [{ event: '0' }, /once/],
    [{ event: '' }, /once/],
    [{ unit: 'months' }, /header/],
    [{ columns: { ...plan.columns, id: 1 } }, /different/],
    [{ columns: { ...plan.columns, time: -1 } }, /Choose/],
    [{ origin: '' }, /origin/],
    [{ endpoint: 'a\u202eb' }, /origin/],
  ])
    assert.throws(() => checkSurvival(fixture, { ...options, ...patch }), reason)
  for (const [column, value, reason] of [
    [0, 'S2', /Same participant/],
    [0, 'N/A', /ID/],
    [1, '-1', /nonnegative/],
    [1, '1e-400', /nonnegative/],
    [1, 'NA', /nonnegative/],
    [2, '', /status/],
    [2, '2', /two status/],
    [3, '', /cohort/],
  ]) {
    const t = input()
    t.rows[0][column] = value
    assert.throws(() => checkSurvival(t, plan), reason)
  }
  const t = input()
  t.rows.forEach((r, i) => (r[3] = 'group' + i))
  assert.throws(() => checkSurvival(t, plan), /four cohorts/)
  t.rows.forEach((r) => {
    r[3] = 'a'
    r[1] = '0'
  })
  assert.throws(() => checkSurvival(t, plan), /positive/)
})
test('CSV neutralizes formula text and replay rebuilds the aggregate without IDs or unrelated fields', () => {
  const t = input(
    'ID,Days,Status,Cohort,Notes\nsecret-id,2,1,=x,private\nother-id,2,0,=x,unrelated',
  )
  const r = survivalReport(t, options)
  const csv = eventCSV(r)
  assert.match(csv, /"'=x"/)
  const json = JSON.stringify(r)
  assert.doesNotMatch(csv + json, /secret-id|other-id|private|unrelated|unpublished/)
  assert.deepEqual(readSurvival(t, json), options)
  assert.throws(() => readSurvival({ ...t, sha256: null }, json), /fingerprint/)
  assert.throws(() => readSurvival({ ...t, sha256: 'x' }, json), /fingerprint/)
  for (const patch of [{ schema: 'wrong' }, { curves: [] }, { synthetic: true }, { extra: 5 }]) {
    assert.throws(() => readSurvival(t, JSON.stringify({ ...r, ...patch })), /differs/)
  }
  t.rows[0][1] = '3'
  assert.throws(() => readSurvival(t, json), /differs/)
})
test('replay accepts cross-engine probability rounding only, with exact follow-up and counts', () => {
  function replay(changes) {
    const saved = survivalReport(table, plan)
    Object.assign(saved.curves[0].steps[0], changes)
    return readSurvival(table, JSON.stringify(saved))
  }
  const point = survivalReport(table, plan).curves[0].steps[0]
  assert.deepEqual(
    replay({ survival: point.survival + Number.EPSILON, lower: point.lower - Number.EPSILON }),
    plan,
  )
  for (const patch of [
    { risk: point.risk + 1e-13 },
    { time: point.time + 1e-13 },
    { lower: null },
    { upper: 1.1 },
    { survival: point.survival - 1e-8 },
  ]) {
    assert.throws(() => replay(patch), /differs/)
  }
})
test('recognizes explicit survival chart requests', () => {
  for (const q of [
    'Kaplan–Meier',
    'Kaplan-Meier curves',
    'KM plot',
    'Survival analysis',
    'Show numbers at risk',
  ])
    assert.ok(wantsSurvival(q))
  assert.ok(!wantsSurvival('Find survival papers'))
})

// Additional independent reference on machines equipped with R. No package installation.
test('agreement with survival::survfit on tied, uneven and censored follow-up', (t) => {
  const groups = [...checkSurvival(table, plan), ...checkSurvival(fixture, options)]
  const data = groups.flatMap((g, i) =>
    g.observations.map((o) => [i, o.time, Number(o.event)].join(',')),
  )
  const result = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
    if (!requireNamespace("survival",quietly=TRUE)) quit(status=77)
    library(survival)
    d <- read.csv(file("stdin"),header=FALSE)
    for (g in split(d,d$V1)) {
      fit <- survfit(Surv(V2,V3) ~ 1, data=g, timefix=FALSE,conf.type="log-log")
      write.table(cbind(g$V1[1],fit$time,fit$n.risk,fit$n.event,fit$n.censor,fit$surv,fit$lower,fit$upper),
        row.names=FALSE,col.names=FALSE,sep=",")
    }
  `,
    ],
    { input: data.join('\n') + '\n', encoding: 'utf8', timeout: 15000 },
  )
  if (result.error?.code === 'ENOENT' || result.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(result.status, 0, result.stderr)
  const lines = result.stdout.trim().split('\n')
  const curves = groups.map(kaplanMeier)
  assert.equal(lines.length, curves.flatMap((c) => c.steps).length)
  for (const line of lines) {
    const [i, time, risk, events, censored, survival, lower, upper] = line.split(',').map(Number)
    const step = atTime(curves[i], time)
    assert.deepEqual([step.risk, step.events, step.censored], [risk, events, censored])
    near(step.survival, survival)
    if (survival > 0 && survival < 1) {
      near(step.lower, lower)
      near(step.upper, upper)
    }
  }
})
