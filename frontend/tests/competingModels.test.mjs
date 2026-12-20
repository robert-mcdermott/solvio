import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { parseTable } from '../src/dataset.ts'
import { initialSurvival, survivalReport, readSurvival } from '../src/survival.ts'
const question = 'Fit Fine–Gray and cause-specific Cox models by arm adjusting for age.'
function analyze(data) {
  const t = { ...parseTable(data, ','), sha256: 'a'.repeat(64) }
  const plan = {
    ...initialSurvival(t, question),
    event: '1',
    competing: { name: 'Death', code: '2' },
    censored: '0',
    origin: 'Entry',
    unit: 'months',
    endpoint: 'Progression',
  }
  assert.deepEqual(plan.risks.covariates, [4])
  return [t, survivalReport(t, plan)]
}
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-7, a + ' vs ' + b)
test('public mgus2 competing models agree with R coefficients, standard errors and standardized incidence', (t) => {
  const run = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
 if(!requireNamespace("survival",quietly=TRUE))quit(status=77)
 library(survival)
 options(digits=16)
 d=with(mgus2,data.frame(id=id,time=ifelse(pstat==1,ptime,futime),status=ifelse(pstat==1,1,2*death),arm=as.numeric(sex!=sex[1]),age=age))
 write.csv(d,row.names=FALSE)
 cat('REFERENCE\\n')
 f=finegray(Surv(time,factor(status))~arm+age+id,d,etype="1")
 m=coxph(Surv(fgstart,fgstop,fgstatus)~arm+age+cluster(id),f,weights=fgwt,ties='breslow',control=coxph.control(eps=1e-11))
 for(model in list(m,coxph(Surv(time,status==1)~arm+age,d),coxph(Surv(time,status==2)~arm+age,d)))cat(coef(model),sqrt(diag(vcov(model))),'\\n')
 h=basehaz(m,centered=FALSE)
 for(i in c(0,1))cat(sapply(h$hazard[h$time<=120 & h$time %in% d$time[d$status==1]],function(v)mean(1-exp(-v*exp(coef(m)[1]*i+coef(m)[2]*d$age)))),'\\n')
 `,
    ],
    { encoding: 'utf8' },
  )
  if (run.error?.code === 'ENOENT' || run.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(run.status, 0, run.stderr)
  const [data, ref] = run.stdout.split('REFERENCE\n')
  const [table, report] = analyze(data.trim())
  const refs = ref
    .trim()
    .split('\n')
    .map((line) => line.trim().split(/\s+/).map(Number))
  const { gray, target, other } = report.models
  ;[gray, target, other].forEach((fit, i) => {
    assert.equal(fit.error, '')
    fit.result.coefficients.forEach((c, j) => {
      close(c.estimate, refs[i][j])
      close(c.se, refs[i][j + 2])
    })
  })
  const { times, values } = gray.result.adjusted
  for (let i = 0; i < 2; i++) {
    assert.equal(refs[i + 3].length, times.filter((time) => time <= 120).length)
    refs[i + 3].forEach((v, j) => close(v, values[i][j]))
  }
  assert.deepEqual(readSurvival(table, JSON.stringify(report)), report.plan)
  gray.result.adjusted.values[0][0] += 0.01
  assert.throws(() => readSurvival(table, JSON.stringify(report)), /differs/)
})

import { modelNotes, modelsCSV, adjustedAt } from '../src/competingModels.ts'
import { survivalSummary } from '../src/resultSummary.ts'
import { survivalData } from '../src/chatFigures.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'

const fixture = (sparse = false) =>
  [
    'id,time,status,arm,age',
    ...Array.from({ length: 100 }, (_, i) =>
      [
        'private' + i,
        1 + ((i * 7 + (i % 11)) % 23),
        (sparse ? i % 4 === 0 : i % 7 < 2) ? 2 : Number(i % 5 !== 0),
        'AB'[i % 2],
        40 + ((i * 19) % 37),
      ].join(','),
    ),
  ].join('\n')
test('keeps standardized estimates with chat and supports either model separately', async () => {
  const [table, report] = analyze(fixture())
  const { models, plan, curves } = report
  for (const fit of Object.values(models)) assert.equal(fit.error, '')
  const adj = models.gray.result.adjusted
  assert.equal(adjustedAt(adj, 0, 0), 0)
  for (const values of adj.values) {
    assert.ok(values.every((v, i) => v >= 0 && v <= 1 && (!i || v >= values[i - 1])))
  }
  const figure = survivalData(report, 12)
  assert.deepEqual(figure.adjusted, adj)
  const snapshot = survivalSummary(report, 12)
  assert.match(snapshot.text, /participant sandwich/)
  assert.match(snapshot.text, /Cause-specific · Death/)
  assert.doesNotMatch(JSON.stringify([snapshot, figure, modelsCSV(models, plan)]), /private0/)
  const settings = { kind: 'survival', plan, time: 12 }
  const record = await makeRecord({ input: table.sha256, report, settings })
  const replay = await reproduce(table, { ...snapshot, run: record, figure })
  assert.deepEqual(replay.figure, figure)
  const solo = initialSurvival(
    table,
    'Estimate age-adjusted cumulative incidence with Fine-Gray by arm',
  )
  assert.ok(solo.risks.fineGray && !solo.risks.causeSpecific)
  const cause = initialSurvival(table, 'Fit cause-specific hazards by arm')
  assert.ok(cause.risks.causeSpecific && !cause.risks.fineGray)
  assert.equal(initialSurvival(table, 'Plot cumulative incidence by arm').risks, undefined)
  assert.throws(
    () => survivalReport(table, { ...plan, risks: { ...plan.risks, covariates: [2] } }),
    /distinct/,
  )
})
test('retains observed incidence and reports an unestimable competing hazard', () => {
  const [, report] = analyze(fixture(true))
  const { models, plan, curves } = report
  assert.ok(models.target.result)
  assert.equal(models.other.result, null)
  assert.ok(models.gray.result)
  assert.match(modelNotes(models, plan, curves, 12).join(' '), /Death unavailable/)
  assert.match(modelsCSV(models, plan), /no events/)
  const incomplete = parseTable(fixture().replace(',A,40', ',A,'), ',')
  assert.throws(() => survivalReport(incomplete, plan), /numeric and complete/)
})
