import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { bandAt, curveChecks, maximumDeviation } from '../src/curveChecks.ts'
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
 m0=coxph(Surv(fgstart,fgstop,fgstatus)~arm+cluster(id),f,weights=fgwt,ties='breslow',control=coxph.control(eps=1e-11))
 h0=basehaz(m0,centered=FALSE)
 for(i in c(0,1))cat(1-exp(-h0$hazard[h0$time<=120 & h0$time %in% d$time[d$status==1]]*exp(coef(m0)[1]*i)),'\\n')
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
  const { times, values, checks } = gray.result.adjusted
  assert.equal(checks.attempted, 500)
  assert.ok(checks.valid >= 450 && checks.radius > 0 && checks.through > 0)
  for (let i = 0; i < 2; i++) {
    assert.equal(refs[i + 3].length, times.filter((time) => time <= 120).length)
    refs[i + 3].forEach((v, j) => close(v, values[i][j]))
    assert.equal(refs[i + 5].length, refs[i + 3].length)
    refs[i + 5].forEach((v, j) => close(v, checks.reduced[i][j]))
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

test('bootstrap compares steps on a shared grid and withholds sparse or failed fits', () => {
  const base = {
    times: [1, 2, 4],
    values: [
      [0.2, 0.3, 0.4],
      [0.25, 0.5, 0.9],
    ],
  }
  const draw = {
    times: [1, 4],
    values: [
      [0.1, 0.4],
      [0.2, 0.3],
    ],
  }
  close(maximumDeviation(base, draw, 2), 0.3)
  close(maximumDeviation(base, draw, 4), 0.6)
  const [table, { plan, curves, models }] = analyze(fixture())
  const adj = models.gray.result.adjusted
  assert.equal(bandAt(adj, 0, 0), null)
  assert.equal(bandAt(adj, adj.checks.through + 1, 0.6), null)
  assert.equal(bandAt(adj, adj.checks.through, 1)[1], 1)
  assert.equal(bandAt(adj, adj.times[0], 0)[0], 0)
  const fail = () => {
    throw Error('unstable')
  }
  const b = curveChecks(table, plan, curves, plan.risks, adj, fail)
  assert.equal(b.valid, 0)
  assert.equal(b.radius, null)
  assert.match(b.reason, /90%/)
  assert.match(b.sensitivityError, /unstable/)
  const { uncertainty, ...legacy } = plan.risks
  const old = survivalReport(table, { ...plan, risks: legacy })
  assert.equal(old.models.gray.result.adjusted.checks, undefined)
  assert.deepEqual(old.models.gray.result.adjusted.values, adj.values)
})

test('simultaneous band agrees with independent R refits on tied, censored follow-up', (t) => {
  const run = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
    if(!requireNamespace("survival",quietly=TRUE))quit(status=77)
    library(survival)
    d=read.csv(file("stdin"))
    d$arm=as.numeric(d$arm=="B")
    arms=split(seq_len(nrow(d)),d$arm)
    horizon=min(sapply(arms,function(idx) sort(d$time[idx],decreasing=TRUE)[10]))
    grid=sort(unique(d$time[d$status==1 & d$time<=horizon]))
    predictCurves=function(rows){
      rows$id=seq_len(nrow(rows))
      f=finegray(Surv(time,factor(status))~arm+age+id,rows,etype="1")
      m=coxph(Surv(fgstart,fgstop,fgstatus)~arm+age+cluster(id),f,weights=fgwt,
              ties="breslow",control=coxph.control(eps=1e-11))
      h=basehaz(m,centered=FALSE)
      H=c(0,h$hazard)[1+findInterval(grid,h$time)]
      sapply(0:1,function(i) rowMeans(1-exp(-outer(H,exp(coef(m)[1]*i+coef(m)[2]*rows$age)))))
    }
    original=predictCurves(d)
    state=1729
    resample=function(idx){
      sapply(idx,function(x){
        state<<-(state*48271)%%2147483647
        idx[1+floor(length(idx)*(state/2147483647))]
      })
    }
    delta=replicate(500,{
      ids=lapply(arms,resample)
      if(all(sapply(ids,function(i)max(d$time[i])>=horizon && any(d$status[i]==1)))){
        max(abs(original-predictCurves(d[unlist(ids),])))
      }else NA_real_
    })
    options(digits=16)
    cat(horizon,sum(is.finite(delta)),quantile(delta,.95,type=1,na.rm=TRUE))
  `,
    ],
    { input: fixture() + '\n', encoding: 'utf8' },
  )
  if (run.error?.code === 'ENOENT' || run.status === 77)
    return t.skip('Optional R survival reference unavailable')
  assert.equal(run.status, 0, run.stderr)
  const [horizon, valid, radius] = run.stdout.trim().split(/\s+/).map(Number)
  const [, report] = analyze(fixture())
  const b = report.models.gray.result.adjusted.checks
  assert.equal(b.through, horizon)
  assert.equal(b.valid, valid)
  close(b.radius, radius)
})
