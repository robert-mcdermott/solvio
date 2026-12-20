import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { unmatchedTerms } from '../src/regressionPlan.ts'
import { requestedFollowUp, wantsSurvival } from '../src/survival.ts'
import { parseTable } from '../src/dataset.ts'
import { atTime, eventCSV, initialSurvival, survivalReport, readSurvival } from '../src/survival.ts'
import { survivalSummary } from '../src/resultSummary.ts'
import { survivalData, selectedValue } from '../src/chatFigures.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { makeRecord } from '../src/chatReplay.ts'
import { reportRequest } from '../src/investigationPlan.ts'
const csv = 'id,time,status\na,1,1\nb,1,2\nc,1,0\nd,2,1\ne,3,2\nf,4,0'
const table = { ...parseTable(csv, ','), sha256: 'a'.repeat(64) }
const plan = {
  ...initialSurvival(table),
  event: '1',
  censored: '0',
  competing: { code: '2', name: 'Death' },
  endpoint: 'Relapse',
  origin: 'Diagnosis',
  unit: 'months',
}
const report = survivalReport(table, plan)
test('respect tied failure sets, competing deaths and censoring in chat and replay', async () => {
  const c = report.curves[0]
  assert.equal(atTime(c, 0).incidence.target, 0)
  assert.equal(atTime(c, 1).incidence.target, 1 / 6)
  assert.equal(atTime(c, 1).incidence.other, 1 / 6)
  assert.equal(atTime(c, 1).risk, 6)
  assert.equal(atTime(c, 5).incidence, null)
  assert.ok(Math.abs(atTime(c, 2).incidence.target - 7 / 18) < 1e-9)
  for (const s of c.steps)
    assert.ok(Math.abs(s.survival + s.incidence.target + s.incidence.other - 1) < 1e-12)
  assert.deepEqual(readSurvival(table, JSON.stringify(report)), plan)
  assert.match(eventCSV(report), /Target cumulative incidence/)
  const figure = survivalData(report, 2)
  assert.match(
    selectedValue(survivalSummary(report, 2).chart, figure, 2).detail,
    /competing incidence/,
  )
  const settings = { kind: 'survival', time: 2, plan }
  const run = await makeRecord({ input: table.sha256, settings, report })
  const saved = { ...survivalSummary(report, 2), figure, run }
  const next = await previewRevision(
    table,
    saved,
    proposeRevision('Show cumulative incidence at 3 months', settings),
  )
  assert.equal(next.snapshot.figure.initial, 3)
  assert.ok(reportRequest('Create a report across both outcomes with figures').figures)
})
test('reject ambiguous codes and ordinary survival comparisons with competing risks', () => {
  for (const patch of [
    { competing: undefined },
    { censored: '2' },
    { event: '0' },
    { comparison: { logRank: true } },
    { competing: { name: '', code: '2' } },
  ])
    assert.throws(() => survivalReport(table, { ...plan, ...patch }))
})
test('Aalen–Johansen probabilities and pointwise interval widths agree with R survival', (t) => {
  const result = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
 if(!requireNamespace('survival',quietly=TRUE))quit(status=77)
 library(survival)
 d=read.csv(file('stdin'))
 m=survfit(Surv(time,factor(status))~1,d,conf.type="plain")
 cat(sprintf("%.16g",c(m$pstate[,2],m$lower[,2],m$upper[,2])))
 `,
    ],
    { encoding: 'utf8', input: csv + '\n' },
  )
  if (result.error?.code === 'ENOENT' || result.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(result.status, 0, result.stderr)
  const steps = report.curves[0].steps
  const values = [
    ...steps.map((s) => s.incidence.target),
    ...steps.map((s) => s.lower),
    ...steps.map((s) => s.upper),
  ]
  const ref = result.stdout.trim().split(/\s+/).map(Number)
  assert.equal(ref.length, values.length)
  ref.forEach((v, i) => assert.ok(Math.abs(values[i] - v) < 1e-8, values[i] + ' vs ' + v))
})

test('public mgus2 progression and death before progression agree with R at every observed time', (t) => {
  const result = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
 if(!requireNamespace("survival",quietly=TRUE))quit(status=77)
 library(survival)
 d=with(mgus2,data.frame(id=id,time=ifelse(pstat==1,ptime,futime),status=ifelse(pstat==1,1,2*death)))
 m=survfit(Surv(time,factor(status))~1,d,conf.type="plain")
 write.csv(d,row.names=FALSE)
 cat("REFERENCE\\n")
 write.table(cbind(m$time,m$pstate[,2],m$pstate[,3],m$lower[,2],m$upper[,2]),row.names=FALSE,col.names=FALSE)
 `,
    ],
    { encoding: 'utf8' },
  )
  if (result.error?.code === 'ENOENT' || result.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(result.status, 0, result.stderr)
  const [data, ref] = result.stdout.split('REFERENCE\n')
  const cohort = parseTable(data.trim(), ',')
  const curve = survivalReport(cohort, { ...plan, endpoint: 'Progression' }).curves[0]
  assert.equal(curve.n, 1384)
  assert.equal(curve.events, 115)
  const lines = ref.trim().split('\n')
  assert.equal(lines.length, curve.steps.length)
  lines.forEach((line, i) => {
    const [time, target, other, lower, upper] = line.split(' ').map(Number)
    const s = curve.steps[i]
    assert.equal(s.time, time)
    assert.ok(Math.abs(s.incidence.target - target) < 1e-9)
    assert.ok(Math.abs(s.incidence.other - other) < 1e-9)
    if (s.lower !== null) {
      assert.ok(Math.abs(s.lower - lower) < 1e-8)
      assert.ok(Math.abs(s.upper - upper) < 1e-8)
    }
  })
})

test('honor a single matching horizon, ask for review on ambiguous or different units', () => {
  assert.equal(wantsSurvival('Estimate overall survival at 6 months'), true)
  assert.equal(requestedFollowUp('Estimate overall survival at 6 months', 'months').time, 6)
  assert.equal(requestedFollowUp('Estimate by 1 year', 'years').time, 1)
  assert.ok(requestedFollowUp('Estimate after 12 months', 'days').warning)
  assert.ok(requestedFollowUp('Estimate at 1 year and at 2 years', 'years').warning)
  assert.equal(requestedFollowUp('at diagnosis', 'months').time, undefined)
})
test('surface missing adjustment terms and keep age in a time-to-event analysis', () => {
  const data = parseTable('id,time,status,arm,age\na,1,1,A,50\nb,2,0,B,48', ',')
  const goal = 'Analyze time to relapse by arm controlling for age and sex'
  assert.equal(wantsSurvival(goal), true)
  const proposed = initialSurvival(data, goal)
  assert.deepEqual(proposed.comparison.covariates, [4])
  assert.equal(unmatchedTerms(goal, ['arm', 'age']), 'sex')
})
