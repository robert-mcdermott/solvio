import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { parseTable } from '../src/dataset.ts'
import {
  survivalExample,
  legacySurvivalExample,
  initialSurvival,
  survivalReport,
  readSurvival,
  wantsSurvival,
} from '../src/survival.ts'
import { chiTail, inferenceCSV } from '../src/survivalInference.ts'

const input = (text = survivalExample) => ({ ...parseTable(text, ','), sha256: 'b'.repeat(64) })
const source = input()
const plan = initialSurvival(source)
const comparison = { logRank: true, cox: true, reference: 'Cohort A', covariates: [4] }
function run(t = source, patch = {}) {
  return survivalReport(t, { ...plan, comparison: { ...comparison, ...patch } })
}
function near(actual, expected, tolerance = 1e-8) {
  assert.ok(
    Number.isFinite(actual) &&
      Math.abs(actual - expected) <= tolerance * Math.max(1, Math.abs(expected)),
    actual + ' differs from ' + expected,
  )
}
test('known survival quantiles and small upper tails', () => {
  for (const [df, q] of [
    3.841458820694124, 5.991464547107979, 7.814727903251179, 9.487729036781154, 11.070497693516351,
    12.591587243743977,
  ].entries())
    near(chiTail(q, df + 1), 0.05, 1e-13)
  near(chiTail(100, 1) / 1.5239706048321e-23, 1, 1e-12)
  assert.equal(chiTail(0, 3), 1)
  assert.throws(() => chiTail(-1, 1))
})
test('tied log-rank failures use finite-population covariance and censoring after events', () => {
  const t = input('ID,Months,Death,Cohort\n1,1,1,A\n2,1,1,A\n3,1,0,B\n4,2,1,B')
  const { logRank, cox } = run(t, { cox: false, reference: '', covariates: [] }).inference
  assert.equal(cox, null)
  assert.deepEqual(logRank.result.expected, [1, 2])
  near(logRank.result.statistic, 3)
  near(logRank.result.p, 0.08326451666355)
})
test('adjusted example, reference reversal and per-unit scaling', () => {
  const { logRank, cox } = run().inference
  near(logRank.result.statistic, 2.08153990196)
  near(logRank.result.p, 0.1490897036269)
  const fit = cox.result
  near(fit.coefficients[0].hr, 0.525436957596)
  near(fit.coefficients[0].lower, 0.213831841678)
  near(fit.coefficients[0].upper, 1.291126682728)
  near(fit.coefficients[1].se, 0.034802669665)
  near(fit.coefficients[1].p, 0.07574828848)
  near(fit.likelihoodRatio.statistic, 5.33374570854)
  near(fit.ph.p, 0.814142104244)
  const reversed = run(source, { reference: 'Cohort B' }).inference.cox.result
  near(reversed.coefficients[0].hr * fit.coefficients[0].hr, 1)
  near(reversed.coefficients[0].lower * fit.coefficients[0].upper, 1)
  const t = input()
  for (const r of t.rows) r[4] = String(Number(r[4]) / 10)
  near(run(t).inference.cox.result.coefficients[1].hr, fit.coefficients[1].hr ** 10)
})
test('numeric-only regression works without a cohort and disallows a log-rank test', () => {
  const p = {
    ...plan,
    columns: { ...plan.columns, group: -1 },
    comparison: { ...comparison, reference: '', logRank: false },
  }
  assert.ok(survivalReport(source, p).inference.cox.result)
  assert.throws(() => survivalReport(source, { ...p, comparison }), /cohort column/)
  assert.throws(
    () => survivalReport(source, { ...p, comparison: { ...p.comparison, covariates: [] } }),
    /one to six/,
  )
})
test('invalid predictor mappings, missing values, unsupported settings and collinearity are explicit', () => {
  for (const patch of [
    { covariates: [0] },
    { covariates: [1] },
    { covariates: [4, 4] },
    { covariates: [9] },
    { reference: 'unknown' },
    { cox: 'yes' },
  ])
    assert.throws(() => run(source, patch))
  const t = input()
  t.rows[2][4] = 'NA'
  assert.throws(() => run(t), /Data row 3/)
  t.rows.forEach((r) => (r[4] = '1'))
  assert.throws(() => run(t), /constant/)
  t.rows.forEach((r) => (r[4] = r[3] === 'Cohort A' ? '1' : '0'))
  const out = run(t)
  assert.match(out.inference.cox.error, /collinear/)
  assert.ok(out.inference.logRank.result)
  assert.equal(out.curves.length, 2)
})
test('non-estimable tests do not replace curves or invent hazard ratios', () => {
  const t = input()
  for (const r of t.rows) if (r[3] === 'Cohort A') r[2] = '0'
  assert.match(run(t).inference.cox.error, /no events/)
  const separated = input()
  for (const [i, r] of separated.rows.entries()) {
    r[1] = String(i + 1)
    r[2] = '1'
  }
  assert.equal(
    survivalReport(separated, {
      ...plan,
      censored: '',
      comparison: { ...comparison, covariates: [] },
    }).inference.cox.result,
    null,
  )
  separated.rows.forEach((r) => (r[1] = '1'))
  const result = survivalReport(separated, { ...plan, censored: '', comparison }).inference
  assert.equal(result.logRank.result, null)
  assert.equal(result.cox.result, null)
  separated.rows.forEach((r) => (r[2] = '0'))
  const noEvents = survivalReport(separated, { ...plan, event: '', comparison })
  assert.equal(noEvents.inference.logRank.result, null)
  assert.equal(noEvents.inference.cox.result, null)
})
test('legacy runs replay and comparison exports contain no participant IDs or raw baseline values', () => {
  const v1 = input(legacySurvivalExample)
  const old = survivalReport(v1, initialSurvival(v1))
  assert.equal(old.schema, 'solvio.kaplan-meier.v1')
  assert.deepEqual(readSurvival(v1, JSON.stringify(old)), plan)
  const t = input()
  t.rows[0][0] = 'secret ID'
  t.rows[0][4] = '68.486723'
  t.columns[4] = '=age'
  const report = run(t)
  const text = JSON.stringify(report)
  const csv = inferenceCSV(report)
  assert.match(csv, /"'=age"/)
  assert.doesNotMatch(csv + text, /secret ID|68\.486723/)
  assert.ok(parseTable(csv, ',').rows.length > 5)
  assert.deepEqual(readSurvival(t, text), report.plan)
  report.inference.cox.result.coefficients[0].hr += 0.01
  assert.throws(() => readSurvival(t, JSON.stringify(report)), /differs/)
  assert.ok(wantsSurvival('Fit a Cox proportional hazards model'))
  assert.ok(wantsSurvival('Run the log-rank test'))
})
test('R survival reference for four cohorts with simultaneous failures, censoring and baseline predictors', (t) => {
  const fixture = input()
  fixture.rows = Array.from({ length: 160 }, (_, i) => [
    'P' + i,
    String((i * 7 + (i % 11)) % 23),
    i % 5 === 0 ? '0' : '1',
    'Cohort ' + 'ABCD'[i % 4],
    String(40 + ((i * 19) % 37)),
  ])
  const result = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
    if(!requireNamespace("survival",quietly=TRUE))quit(status=77)
    library(survival)
    d=read.csv(file("stdin"),header=FALSE)
    y=Surv(d$V2,d$V3)
    lr=survdiff(y~V4,d)
    fit=coxph(y~V4+V5,d,ties="efron",x=TRUE,control=coxph.control(eps=1e-11,timefix=FALSE))
    z=cox.zph(fit,transform="identity",terms=FALSE)$table
    km=cox.zph(fit,transform="km",terms=FALSE)$table
    cat(sprintf("%.16g",c(lr$chisq,lr$pvalue,lr$exp,summary(fit)$logtest[1],coef(fit),sqrt(diag(vcov(fit))),summary(fit)$coefficients[,5],z[,1],z[,3],km[,1],km[,3])))
  `,
    ],
    {
      input: fixture.rows.map((r) => r.join(',')).join('\n') + '\n',
      encoding: 'utf8',
      timeout: 15000,
    },
  )
  if (result.error?.code === 'ENOENT' || result.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(result.status, 0, result.stderr)
  const { logRank, cox } = run(fixture, { kmCheck: true }).inference
  const fit = cox.result,
    cs = fit.coefficients,
    z = [...cs.map((c) => c.ph), fit.ph],
    km = [...fit.km.individual, fit.km.global]
  const calculated = [
    logRank.result.statistic,
    logRank.result.p,
    ...logRank.result.expected,
    fit.likelihoodRatio.statistic,
    ...cs.map((c) => c.estimate),
    ...cs.map((c) => c.se),
    ...cs.map((c) => c.p),
    ...z.map((v) => v.statistic),
    ...z.map((v) => v.p),
    ...km.map((v) => v.statistic),
    ...km.map((v) => v.p),
  ]
  const reference = result.stdout.trim().split(/\s+/).map(Number)
  assert.equal(calculated.length, reference.length)
  reference.forEach((n, i) => near(calculated[i], n, 1e-7))
})
