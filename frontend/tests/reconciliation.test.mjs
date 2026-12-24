import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { makeRecord } from '../src/chatReplay.ts'
import { runRegression } from '../src/regression.ts'
import { reconcile } from '../src/reconciliation.ts'

async function study(binary = false) {
  const lines = ['score,glucose,weight,age_years,prior_score,sex']
  for (let i = 0; i < 240; i++) {
    const age = 20 + (i % 40)
    const glucose = 70 + ((i * 23) % 60)
    const w = ((i * 47) % 61) + 50
    const previous = i % 5 === 0 ? 'NA' : (i * 43) % 31
    const noise = ((i * 13) % 23) - 11
    const y = binary
      ? ((i * 71) % 239) / 239 < (glucose - 50) / 100
        ? 'yes'
        : 'no'
      : (age <= 29 ? -4 : 6) * (glucose - 100) + 0.5 * w + noise
    lines.push([y, glucose, w, age, previous, age <= 29 ? 'female' : 'male'].join(','))
  }
  const table = {
    name: 'ignored.csv',
    sha256: 'a'.repeat(64),
    delimiter: ',',
    ...parseTable(lines.join('\n'), ','),
  }
  const plan = { outcome: 'c1', exposure: 'c2', adjust: ['c3'], ...(binary ? { event: 0 } : {}) }
  const { snapshot, figure, report } = runRegression(table, plan)
  const run = await makeRecord({
    input: table.sha256,
    settings: { kind: 'regression', plan },
    report,
  })
  return { table, saved: { ...snapshot, figure, run } }
}

const proposal = (changes) => ({
  source: 1,
  pmid: '1',
  passage: 'test',
  context: [],
  changes,
  published: { estimate: -2, lower: -3, upper: -1 },
})

test('restrict ages, recover a reversal and separate adjustment from sample selection', async () => {
  const { table, saved } = await study()
  const before = JSON.stringify(saved)
  const report = await reconcile(table, saved, [
    proposal({ age: { low: 20, high: 29 }, adjust: ['prior score'] }),
  ])
  const [age, adjust] = report.results[0].checks
  assert.match(report.conclusion, /Ages 20/)
  assert.ok(report.original.lower > 0)
  assert.equal(age.fit.n, 60)
  assert.ok(age.fit.upper < 0)
  const bySex = await reconcile(table, saved, [proposal({ sex: 'female' })])
  assert.equal(bySex.results[0].checks[0].fit.n, 60)
  assert.match(bySex.conclusion, /recorded as female/)
  assert.match(age.interpretation, /reverses/)
  assert.equal(adjust.control.n, 192)
  assert.equal(adjust.fit.n, 192)
  assert.notEqual(adjust.control.estimate, report.original.estimate)
  assert.equal(JSON.stringify(saved), before)
  assert.ok(!JSON.stringify(report).includes('ignored.csv'))
})

test('separate exposure definition from a unit change and fail closed on absent covariates', async () => {
  const { table, saved } = await study()
  const report = await reconcile(table, saved, [
    proposal({
      adjust: ['not measured'],
      threshold: { inclusive: true, value: 95, unit: 'mg/dl' },
    }),
    proposal({ exposureScale: { factor: 0.01, original: 'mg/dl', target: 'g/l' }, adjust: [] }),
  ])
  const [missing, cut] = report.results[0].checks
  assert.match(missing.interpretation, /No unique/)
  assert.equal(missing.fit, undefined)
  // R lm(score ~ I(glucose >= 95) + weight) and confint.
  assert.ok(Math.abs(cut.fit.estimate - 102.503462022781) < 1e-8)
  assert.ok(Math.abs(cut.fit.lower - 81.507186251047) < 1e-8)
  assert.ok(Math.abs(cut.fit.upper - 123.499737794515) < 1e-8)
  const [crude, scale] = report.results[1].checks
  assert.equal(crude.fit.estimate, saved.figure.intervals[1].estimate)
  assert.ok(Math.abs(scale.fit.lower - report.original.lower * 100) < 1e-7)
})

test('preserve event coding and check the multiplicative odds scale', async () => {
  const { table, saved } = await study(true)
  const p = proposal({
    exposureScale: { factor: 0.1, original: 'mg/dl', target: 'per 10 mg/dl' },
    adjust: ['prior score'],
  })
  p.published =
    saved.figure.intervals[0].estimate > 1
      ? { estimate: 0.5, lower: 0.2, upper: 0.8 }
      : { estimate: 2, lower: 1.2, upper: 3 }
  const report = await reconcile(table, saved, [p])
  const [adjust, scale] = report.results[0].checks
  assert.equal(adjust.control.n, 192)
  // R glm with yes as event, binomial link and exp(confint.default).
  assert.ok(Math.abs(adjust.fit.estimate - 1.0493719292986) < 1e-7)
  assert.ok(Math.abs(scale.fit.estimate - 1.6013159593864) < 1e-7)
  assert.ok(Math.abs(scale.fit.lower - 1.3539615449945) < 1e-7)
  assert.ok(Math.abs(scale.fit.upper - 1.8938594018902) < 1e-7)
  assert.ok(Math.abs(scale.fit.estimate - report.original.estimate ** 10) < 1e-8)
})

test('do not fit a sparse subset or accept a different input, edited chart or aligned study', async () => {
  const { table, saved } = await study()
  const checks = [proposal({ threshold: { inclusive: false, value: 129, unit: 'mg/dl' } })]
  assert.equal((await reconcile(table, saved, checks)).results[0].checks[0].fit, undefined)
  await assert.rejects(
    reconcile({ ...table, sha256: 'b'.repeat(64) }, saved, checks),
    /original file/,
  )
  await assert.rejects(
    reconcile(table, saved, [{ ...checks[0], published: { lower: 1, upper: 2, estimate: 1.5 } }]),
    /opposing/,
  )
  saved.figure.intervals[0].estimate += 1
  await assert.rejects(reconcile(table, saved, checks), /differs/)
})
