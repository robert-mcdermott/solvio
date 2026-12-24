import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { makeRecord, recalculate } from '../src/chatReplay.ts'
import { calculateForChat, chatCalculationGoal } from '../src/chatCalculation.ts'
import { parseTable } from '../src/dataset.ts'
import { reconcile, interpret } from '../src/reconciliation.ts'

const proposal = (changes, ratio = false) => ({
  source: 1,
  pmid: '1',
  passage: 'controlled conflict',
  context: [],
  changes,
  published: ratio
    ? { estimate: 0.6, lower: 0.3, upper: 0.9 }
    : { estimate: -2, lower: -3, upper: -1 },
})
async function save(table, settings, validation) {
  const { snapshot, report, figure } = recalculate(table, settings, true, undefined, validation)
  return {
    ...snapshot,
    figure,
    run: await makeRecord({ input: table.sha256, settings, report }),
  }
}

const dataset = (columns, rows, key = 'a') => ({
  name: 'study.csv',
  columns,
  rows: rows.map((r) => r.map(String)),
  delimiter: ',',
  sha256: key.repeat(64),
})
const mixed = {
  kind: 'mixed',
  plan: { subject: 0, time: 1, outcome: 2, group: -1, delta: null },
}

test('whole participants, missing visits and incompatible baseline measurements', async () => {
  const rows = []
  for (let i = 0; i < 60; i++)
    for (let day = 0; day < 4; day++) {
      const y = 20 + (i % 7) + day * (i < 12 ? -2 : 4) + Math.sin(i + day)
      rows.push([i, day, i >= 40 && day === 3 ? 'NA' : y, i < 12 ? 'female' : 'male', 20 + i + day])
    }
  const table = dataset(['id', 'day', 'score', 'sex', 'age'], rows)
  const saved = await save(table, mixed)
  const report = await reconcile(table, saved, [
    proposal({
      age: { low: 20, high: 40 },
      sex: 'female',
      completeVisits: true,
    }),
  ])
  const [age, sex, complete] = report.results[0].checks
  assert.match(age.interpretation, /varies within/)
  assert.equal(sex.fit.n, 12)
  assert.ok(sex.fit.upper < 0)
  assert.match(report.conclusion, /female/)
  assert.equal(complete.fit.n, 40)
  assert.equal(report.original.n, 60)
  assert.ok(complete.fit.lower > 0)
  assert.match(complete.interpretation, /selection bias/)
})
test('repeat the identical restriction with aligned fields in a second cohort', async () => {
  function cohort(key, flip) {
    const rows = []
    for (let i = 0; i < 160; i++) {
      const x = (i * 13) % 29
      const age = 20 + (i % 40)
      const score =
        10 +
        x * (flip && age < 30 ? -3 : 6) +
        Math.round(100 * Math.sin(i)) / 100 +
        (key === 'b' ? 4 : 0)
      rows.push([score.toFixed(2), x, age, key + i, (i * 13) % 17])
    }
    const table = dataset(['score', 'dose', 'age', 'id', 'weight'], rows, key)
    if (key === 'b') {
      table.columns.reverse()
      table.rows.forEach((r) => r.reverse())
    }
    return table
  }
  const table = cohort('a', true)
  for (const flip of [false, true]) {
    const second = cohort('b', flip)
    const question = 'Regress score on dose adjusting for weight, then validate on a second cohort.'
    assert.equal(chatCalculationGoal('Do not ' + question), false)
    assert.equal(
      chatCalculationGoal(question.replace('weight', 'weight and check interactions')),
      false,
    )
    const saved = await calculateForChat(table, question, second)
    assert.equal(saved.run.settings.plan.external, second.sha256)
    assert.equal(await calculateForChat(table, question), undefined)
    assert.equal(
      await calculateForChat(table, question.replace('weight', 'weight and income'), second),
      undefined,
    )
    const checks = [proposal({ age: { low: 20, high: 29 } })]
    const result = await reconcile(table, saved, checks, second)
    assert.equal(result.cohorts.idsChecked, true)
    assert.equal(result.results[0].checks[1].fit.n, 40)
    assert.equal(result.results[0].checks[1].fit.upper < 0, flip)
    assert.match(result.conclusion, flip ? /same reversal appeared/ : /No reversal was verified/)
    await assert.rejects(
      reconcile(table, saved, checks, { ...second, sha256: 'e'.repeat(64) }),
      /unchanged validation/,
    )
  }
})
test('flagged proportional hazards prevent definitive interpretations', () => {
  const before = { estimate: 2, lower: 1.2, upper: 3, n: 100 }
  const target = proposal({}, true).published
  assert.match(interpret(before, { ...target, n: 60, caution: true }, target, 1), /unresolved/)
})
// The estimates for the comparison papers are deliberately simulated. Public data and
// independent fits come directly from installed R packages, with no network access.
const available =
  spawnSync('Rscript', [
    '--vanilla',
    '-e',
    'quit(status=if(requireNamespace("survival",quietly=TRUE)&&requireNamespace("nlme",quietly=TRUE))0 else 1)',
  ]).status === 0
function reference(source) {
  const [csv, expected] = execFileSync('Rscript', ['--vanilla', '-e', source], {
    encoding: 'utf8',
  })
    .trim()
    .split('EXPECTED ')
  const { columns, rows } = parseTable(csv.trim(), ',')
  return {
    table: dataset(columns, rows),
    values: expected.trim().split(/\s+/).map(Number),
  }
}
function close(fit, values) {
  assert.ok(fit)
  for (const [i, k] of ['estimate', 'lower', 'upper'].entries())
    assert.ok(Math.abs(fit[k] - values[i]) < 1e-6, k + ' ' + fit[k] + ' vs ' + values[i])
}
test(
  'NCCTG lung data · Cox risk sets, same-row control and adjusted interval vs R',
  { skip: !available },
  async () => {
    const { table, values } = reference(String.raw`
 library(survival)
 d<-data.frame(id=seq_len(nrow(lung)),days=lung$time,status=lung$status,performance=lung$ph.karno,age=lung$age,ecog=lung$ph.ecog)
 d<-subset(d,!is.na(performance))
 write.csv(d,row.names=FALSE)
 d<-na.omit(d)
 estimate<-function(f) c(exp(coef(f)[1]),exp(confint(f)[1,]))
 options(digits=15)
 cat("EXPECTED ",estimate(coxph(Surv(days,status)~performance+age,d)),estimate(coxph(Surv(days,status)~performance+ecog,d)))
 `)
    const settings = {
      kind: 'survival',
      time: 100,
      plan: {
        columns: { id: 0, time: 1, status: 2, group: -1 },
        event: '2',
        censored: '1',
        unit: 'days',
        origin: 'entry',
        endpoint: 'death',
        comparison: {
          cox: true,
          logRank: false,
          reference: '',
          covariates: [3, 4],
        },
      },
    }
    const saved = await save(table, settings)
    const check = proposal({ adjust: ['ecog'], age: { low: 40, high: 70 } }, true)
    check.published = { estimate: 2, lower: 1.2, upper: 3 }
    const result = await reconcile(table, saved, [check])
    const [age, adjust] = result.results[0].checks
    assert.ok(age.fit.n < result.original.n)
    assert.match(adjust.fit.diagnostic, /PH score/)
    assert.ok(adjust.control.n < result.original.n)
    close(adjust.control, values)
    close(adjust.fit, values.slice(3))
  },
)
test(
  'Orthodont · change per year and female participant interval vs R REML',
  { skip: !available },
  async () => {
    const { table, values } = reference(String.raw`
 library(nlme)
 d<-data.frame(id=Orthodont$Subject,year=Orthodont$age,distance=Orthodont$distance,sex=tolower(Orthodont$Sex))
 write.csv(d,row.names=FALSE)
 estimate<-function(df){
  f<-lme(distance~year,random=~1|id,data=df)
  b<-fixef(f)[2]
  c(b,b+qnorm(c(.025,.975))*sqrt(vcov(f)[2,2]))
 }
 options(digits=15)
 cat("EXPECTED ",estimate(d),estimate(subset(d,sex=="female")))
 `)
    const saved = await save(table, mixed)
    const result = await reconcile(table, saved, [proposal({ sex: 'female' })])
    assert.equal(result.original.n, 27)
    close(result.original, values)
    const check = result.results[0].checks[0]
    assert.equal(check.fit.n, 11)
    close(check.fit, values.slice(3))
  },
)
test(
  'NAFLD · local adjustment from a methods clue with no numerical target vs R',
  { skip: !available },
  async () => {
    const { table, values } = reference(String.raw`
 library(survival)
 d<-subset(nafld1,id==case.id & !is.na(bmi))
 x<-data.frame(id=seq_len(nrow(d)),weeks=ceiling(d$futime/7),status=d$status,
 obesity=as.integer(d$bmi>=30),age=d$age,sex=d$male)
 write.csv(x,row.names=FALSE)
 estimate<-function(f) c(exp(coef(f)[1]),exp(confint(f)[1,]))
 crude<-coxph(Surv(weeks,status)~obesity,x)
 stopifnot(cox.zph(crude)$table[1,"p"]<0.05)
 options(digits=15)
 cat("EXPECTED ",estimate(crude),estimate(coxph(Surv(weeks,status)~obesity+age+sex,x)))
 `)
    const settings = {
      kind: 'survival',
      time: 100,
      plan: {
        columns: { id: 0, time: 1, status: 2, group: -1 },
        event: '1',
        censored: '0',
        unit: 'weeks',
        origin: 'entry',
        endpoint: 'mortality',
        comparison: {
          cox: true,
          logRank: false,
          reference: '',
          covariates: [3],
        },
      },
    }
    const saved = await save(table, settings)
    const probe = {
      probe: 'baseline',
      source: 1,
      pmid: '1',
      passage: 'Methods',
      context: [],
      changes: { adjust: ['age', 'sex'] },
    }
    const result = await reconcile(table, saved, [probe])
    const check = result.results[0].checks[0]
    close(check.control, values)
    close(check.fit, values.slice(3))
    assert.equal(check.fit.n, 2989)
    assert.match(check.interpretation, /interval includes 1/)
    assert.match(check.interpretation, /proportional hazards diagnostics require review/)
    await assert.rejects(
      reconcile(table, saved, [{ ...probe, changes: { adjust: ['age', 'id'] } }]),
      /Unexpected/,
    )
    const bad = dataset(
      table.columns,
      table.rows.map((r, i) => (i ? r : [...r.slice(0, 5), '9'])),
    )
    await assert.rejects(reconcile(bad, await save(bad, settings), [probe]), /binary/)
  },
)
