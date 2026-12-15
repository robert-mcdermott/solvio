import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import {
  cohortFile,
  cohortReview,
  cohortCsv,
  cohortPoint,
  cohortSummary,
  visitCounts,
  smd,
  wantsCohort,
  exampleCohortPlan as plan,
} from '../src/cohort.ts'
import { makeRecord, recalculate, reproduce } from '../src/chatReplay.ts'
import { plotRequest } from '../src/chartRecall.ts'
import { selectedValue } from '../src/chatFigures.ts'
import { proposeRevision } from '../src/chatRevisions.ts'

const sample = await readDataset(cohortFile())
const read = (text) => readDataset(new File([text], 'private.csv'))
const result = cohortReview(sample, plan)

test('Table 1 uses per-field denominators and the second group minus the first', () => {
  assert.deepEqual(result.groups.sizes, [12, 4])
  const [age, fatigue, north, south] = result.balance
  assert.deepEqual([age.a.value, age.b.value], [55.25, 65.25])
  assert.deepEqual([fatigue.a.n, fatigue.b.n], [11, 4])
  assert.ok(Math.abs(smd(age) - 1.1275776352182685) < 1e-12)
  assert.ok(Math.abs(smd(fatigue) - 2.3411761542085556) < 1e-12)
  assert.ok(Math.abs(smd(north) + 0.5345224838248488) < 1e-12)
  assert.equal(smd(north), -smd(south))
  assert.match(cohortPoint(result, 4).detail, /11\/12 available/)
  assert.doesNotMatch(JSON.stringify(result) + cohortCsv(result), /P01|P02|Participant,/)
})
test('visit patterns partition participants, track returns and follow the specified order', () => {
  const { complete, none, trailing, afterGap, rows } = visitCounts(result)
  assert.deepEqual([complete, none, trailing, afterGap], [9, 1, 3, 3])
  assert.deepEqual(
    rows.map((v) => [v.missing, v.resumed]),
    [
      [2, 0],
      [4, 1],
      [4, 2],
    ],
  )
  assert.match(cohortCsv(result), /MRR/)
  assert.match(cohortSummary(result, true).text, /1→2 = 1 \/ 1, 2→3 = 2 \/ 2/)
  const reverse = cohortReview(sample, { ...plan, visits: [6, 5, 4] })
  assert.equal(visitCounts(reverse).rows[1].label, 'Week 8')
  assert.equal(visitCounts(reverse).rows[2].resumed, 3)
})
test('measurement coverage and complete participants use different denominators', () => {
  const { measurements, complete } = visitCounts(result)
  assert.deepEqual(measurements, { recorded: 38, total: 48 })
  assert.equal(complete, 9)
  assert.equal(result.total, 16)
  const one = cohortReview(sample, { ...plan, visits: [6] })
  assert.deepEqual(visitCounts(one).measurements, { recorded: 12, total: 16 })
  const baseline = cohortReview(sample, { ...plan, visits: [] })
  assert.deepEqual(visitCounts(baseline).measurements, { recorded: 0, total: 0 })
})

test('visit-only review keeps zero, all-missing visits and valid blank-only measurements', async () => {
  const table = await read('id,w1,w2,w3\n001,0,,1\n002,,NA,\n003,1,NULL,0')
  const p = { ...plan, by: null, numeric: [], categories: [], visits: [1, 2, 3] }
  const f = cohortReview(table, p)
  assert.equal(f.groups, null)
  assert.deepEqual(
    visitCounts(f).rows.map((v) => v.missing),
    [1, 3, 1],
  )
  assert.equal(visitCounts(f).afterGap, 2)
  assert.equal(cohortSummary(f, false).chart.rows[1].value, 3)
  assert.throws(() => cohortReview(table, { ...p, missing: 'blank' }), /Expected a number/)
})
test('two labeled groups, missing categories and constant values do not invent SMDs', async () => {
  const t = await read(
    'ID,Arm,Age,Site,Measure\n1,B,40,=north,0\n2,B,40,,\n3,A,50,=north,\n4,A,50,=north,',
  )
  const p = { ...plan, split: 'levels', by: 1, numeric: [2, 4], categories: [3], visits: [] }
  const f = cohortReview(t, p)
  assert.deepEqual(f.groups.names, ['B', 'A'])
  assert.equal(f.balance[2].a.n, 1)
  assert.deepEqual(f.balance.map(smd), [null, null, null])
  assert.equal(f.balance[1].b.value, null)
  assert.match(cohortCsv(f), /'=north/)
  assert.equal(cohortSummary(f, false).chart.axis, 'Participants by group')
  const bad = await read('ID,Arm,x\n1,A,0\n2,,5')
  assert.throws(
    () => cohortReview(bad, { ...p, numeric: [2], categories: [] }),
    /group label is missing/,
  )
})
test('reject duplicate units and conflicting or empty selections', () => {
  for (const value of ['', sample.rows[0][0], 'NA']) {
    const t = structuredClone(sample)
    t.rows[2][0] = value
    assert.throws(() => cohortReview(t, plan), /participant ID/)
  }
  for (const patch of [
    { numeric: [0] },
    { numeric: [1, 4] },
    { by: 1 },
    { by: null },
    { visits: [5, 5] },
    { visits: [], numeric: [], categories: [] },
    { by: 1, numeric: [2] },
    { visits: [8] },
  ])
    assert.throws(() => cohortReview(sample, { ...plan, ...patch }))
})
test('replay and chart selection use aggregate data only', async () => {
  const settings = { kind: 'cohort', plan }
  const { snapshot, figure, report } = recalculate(sample, settings, true)
  const run = await makeRecord({ input: sample.sha256, settings, report })
  const saved = { ...snapshot, figure, run }
  assert.equal((await reproduce(sample, saved)).snapshot.text, snapshot.text)
  assert.equal(selectedValue(saved.chart, figure, 2).label, 'Week 12')
  assert.match(selectedValue(saved.chart, figure, 3).detail, /1.1276/)
  assert.equal(plotRequest('Show the cohort review'), 'cohort')
  assert.equal(
    proposeRevision('Use blank-only missing values', settings).settings.plan.missing,
    'blank',
  )
  assert.ok(wantsCohort('Compare baseline characteristics and missingness across visits'))
  assert.ok(!wantsCohort('Compare baseline fatigue by site'))
  assert.doesNotMatch(JSON.stringify(saved), /P01|P16|synthetic-cohort\.csv/)
  saved.figure.patterns[0].count = 3
  await assert.rejects(reproduce(sample, saved), /differs/)
})
