import test from 'node:test'
import assert from 'node:assert/strict'
import { calculateForChat, chatCalculationGoal } from '../src/chatCalculation.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { factorRequest, factorPlan, factorStudy } from '../src/factorStudy.ts'
import { factorScript } from '../src/factorScript.ts'

const question =
  'Inspect this table and investigate what predicts score. Compare competing explanations and tell me what holds up.'
function data(seed = 203) {
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  return {
    name: 'private.csv',
    sha256: 'a'.repeat(64),
    delimiter: ',',
    columns: [
      'participant_id',
      'score',
      'exposure',
      'age',
      'noise',
      'post_score',
      'note',
      'X',
      'label',
      'sampleID',
    ],
    rows: Array.from({ length: 180 }, (_, i) => {
      const age = 20 + 50 * random()
      const exposure = 0.6 * age + 30 * random()
      const score = 2 * age - exposure + 8 * random()
      return [
        'subject-' + i,
        score,
        exposure,
        age,
        random(),
        score,
        'private note ' + i,
        i + 1,
        i % 2,
        200 + i,
      ].map((x) => (typeof x === 'number' ? String(+x.toFixed(6)) : x))
    }),
  }
}

test('inspect unfamiliar columns, challenge crude direction and report adjusted evidence', async () => {
  const table = data()
  const result = await calculateForChat(table, question)
  const plan = result.run.settings.plan
  assert.deepEqual(plan, { outcome: 1, predictors: [2, 3, 4], automatic: true })
  const { report } = factorStudy(table, plan)
  assert.ok(report.factors[0].crude > 0 && report.factors[0].adjusted < 0)
  assert.deepEqual(report.dependencies, [{ name: 'exposure', restored: ['age'] }])
  assert.deepEqual(
    report.factors.map((r) => r.backed),
    [true, true, false],
  )
  // A known null column passed Holm and four folds by chance in this fixture.
  const noise = report.factors[2]
  assert.ok(noise.holm < 0.05 && noise.wins >= 4 && noise.gain > 0)
  assert.ok(noise.positive < 488)
  assert.match(result.text, /sensitive to test rows/)
  assert.match(result.text, /leaving out age restored/)
  assert.doesNotMatch(JSON.stringify(result), /subject-|private|post_score|sampleID/)
  assert.equal((await calculateForChat(table, question)).run.output, result.run.output)
})

test('a revision reproduces the saved result and compares models on the same eligible rows', async () => {
  const t = data()
  for (const row of t.rows.slice(0, 40)) row[4] = 'N/A'
  const original = await calculateForChat(
    t,
    'Which factors best predict score using exposure and age?',
  )
  assert.match(original.text, /180 of 180/)
  const proposal = proposeRevision('What if we add noise and compare?', original.run.settings)
  const edited = (await previewRevision(t, original, proposal)).snapshot
  assert.match(edited.text, /on the same 140 complete rows/)
  assert.deepEqual(edited.run.settings.plan.previous, [2, 3])
  const drop = proposeRevision('What happens if we leave out noise?', edited.run.settings)
  const restored = (await previewRevision(t, edited, drop)).snapshot
  assert.match(restored.text, /on the same 140 complete rows/)
  assert.deepEqual(restored.run.settings.plan.predictors, [2, 3])
  assert.deepEqual(original.run.settings.plan.predictors, [2, 3])
  assert.equal(proposeRevision('drop noise but do not save', edited.run.settings), undefined)
  await assert.rejects(previewRevision({ ...t, sha256: 'b'.repeat(64) }, original, proposal))
  const changed = structuredClone(original)
  changed.chart.rows[0].value += 1
  await assert.rejects(previewRevision(t, changed, proposal))
})

test('explicit restrictions and unsupported designs do not silently become simpler models', async () => {
  for (const suffix of [
    ' only for women',
    ' without saving',
    ' where age > 45',
    ' and search PubMed',
    ' using Python',
  ])
    assert.equal(chatCalculationGoal('What predicts score' + suffix), false)
  for (const s of [
    'What predicts survival time to event?',
    'What predicts score? Validate on an independent cohort',
    'What predicts score? Fit nonlinear interactions',
    'What predicts score from storage?',
    'What predicts score? Remove outliers',
  ])
    assert.equal(factorRequest(s), undefined)
  const t = data()
  await assert.rejects(calculateForChat(t, 'What predicts unknown?'), /column name/)
  await assert.rejects(
    calculateForChat(t, 'What predicts score using post_score and age?'),
    /eligible/,
  )
  t.rows[1][0] = t.rows[0][0]
  await assert.rejects(calculateForChat(t, question), /repeated identifiers/)
})

test('stop for excessive candidates, sparse events, duplicate roles and broken revision metadata', async () => {
  const t = data()
  const plan = factorPlan(t, { outcome: 'score' })
  assert.throws(
    () => factorStudy(t, { ...plan, automatic: false, previous: [2, 3, 4] }),
    /one factor/,
  )
  assert.throws(() => factorStudy(t, { ...plan, predictors: [2, 2] }), /distinct/)
  assert.throws(() => factorScript({ ...plan, predictors: ['1);stop()', 2] }), /position/)
  for (const [i, r] of t.rows.entries()) r[1] = i < 3 ? 'yes' : 'no'
  await assert.rejects(calculateForChat(t, question), /too few events/)
  for (let j = 0; j < 5; j++) {
    t.columns.push('lab' + j)
    for (const [i, r] of t.rows.entries()) r.push(String(i % 17))
  }
  assert.throws(() => factorPlan(t, { outcome: 'score' }), /8 candidate/)
})

const externalQuestion =
  'What predicts score in this table? Validate these predictors on this table and explain what holds up.'
function cohorts(seed = 923, marker = 'b') {
  const cohort = (seed, marker) => {
    const t = data(seed)
    t.sha256 = marker.repeat(64)
    t.columns.pop()
    t.rows.forEach((r, i) => {
      r.pop()
      r[0] = marker + i
    })
    return t
  }
  return [cohort(203, 'a'), cohort(seed, marker)]
}

test('only training determines eligibility, models, coefficient estimates and held-out checks', async () => {
  const [t, v] = cohorts()
  const initial = await calculateForChat(t, externalQuestion, v)
  assert.deepEqual(initial.run.settings.plan.predictors, [2, 3, 4])
  const p = initial.run.settings.plan
  const a = factorStudy(t, p, v).report
  assert.ok(a.diagnostics[0].retained)
  // Introduce a severe shift in validation outcomes and a validation-only candidate.
  v.sha256 = 'c'.repeat(64)
  v.columns.push('surprise')
  for (const r of v.rows) {
    r[1] = (200 - Number(r[1])).toFixed(6)
    r.push('85')
  }
  const second = await calculateForChat(
    t,
    'What predicts score in this table and does it generalize to this table?',
    v,
  )
  const b = factorStudy(t, second.run.settings.plan, v).report
  assert.deepEqual(b.factors, a.factors)
  assert.deepEqual(second.chart.training, initial.chart.training)
  assert.ok(b.mse > b.nullMse && !b.diagnostics.some((r) => r.retained))
  assert.match(second.text, /failed to beat/)
  assert.doesNotMatch(second.text, /surprise/)
  assert.throws(() => factorStudy(t, p, v), /original/)
})

test('match by header, reject overlap even on incomplete records and stop on incompatible coding', async () => {
  const [t, v] = cohorts()
  const initial = await calculateForChat(t, externalQuestion, v)
  v.columns.reverse()
  v.rows.forEach((r) => r.reverse())
  assert.deepEqual((await calculateForChat(t, externalQuestion, v)).chart, initial.chart)
  v.rows[0][v.columns.indexOf('age')] = 'NA'
  v.rows[0][v.columns.indexOf('participant_id')] = 'A0'
  await assert.rejects(calculateForChat(t, externalQuestion, v), /disjoint/)
  v.rows[0][v.columns.indexOf('participant_id')] = 'B0'
  v.rows[0][v.columns.indexOf('score')] = 'high'
  await assert.rejects(calculateForChat(t, externalQuestion, v), /coding/)
  v.columns[v.columns.indexOf('score')] = 'score (mm)'
  await assert.rejects(calculateForChat(t, externalQuestion, v), /header/)
  const copy = structuredClone(t)
  copy.sha256 = v.sha256
  copy.rows.reverse().forEach((r, i) => (r[0] = 'new' + i))
  await assert.rejects(calculateForChat(t, externalQuestion, copy), /same analysis rows/)
  await assert.rejects(calculateForChat(t, externalQuestion, t), /distinct/)
})

test('missing inputs, case mix and outcome coding trigger explicit checks', async () => {
  const [t, v] = cohorts()
  v.rows.slice(0, 30).forEach((r) => (r[3] = 'NULL'))
  v.rows.slice(30, 60).forEach((r) => (r[3] = '91'))
  const res = await calculateForChat(t, externalQuestion, v)
  assert.match(res.text, /Missingness shifts.*age 16/)
  assert.match(res.text, /RMSE outside/)
  for (const table of [t, v])
    table.rows.forEach((r, i) => {
      r[1] = i % 2 ? 'Yes' : 'No'
    })
  v.rows[0][1] = '1'
  await assert.rejects(calculateForChat(t, externalQuestion, v), /coding/)
  assert.equal(await calculateForChat(t, externalQuestion), undefined)
  assert.equal(await calculateForChat(t, externalQuestion + ' Do not save.', v), undefined)
})

const correction =
  'What predicts score in this table? Calibrate on this table and test on this table.'
function shifted(seed, marker, amount) {
  const t = cohorts(seed, marker)[1]
  t.rows.forEach((r) => {
    r[1] = (+r[1] + amount).toFixed(6)
  })
  return t
}

test('third cohort can overturn a proposal but cannot change calibration or fitted parameters', async () => {
  const t = cohorts()[0],
    c = shifted(923, 'b', 20)
  const check = async (test) => {
    const snapshot = await calculateForChat(t, correction, c, test)
    const result = factorStudy(t, snapshot.run.settings.plan, c, test)
    assert.doesNotMatch(snapshot.text, /private note|subject-/)
    return result.report
  }
  const success = await check(shifted(607, 'c', 20))
  const failure = await check(shifted(607, 'd', -20))
  assert.equal(success.verdict, 'improved')
  assert.equal(failure.verdict, 'worse')
  assert.ok(success.proposal.qualified)
  assert.ok(success.proposal.selected.coefficients.intercept > 15)
  assert.deepEqual(success.proposal, failure.proposal)
  assert.deepEqual(success.factors, failure.factors)
  assert.deepEqual(success.before, failure.before)
  assert.ok(success.change.lower > 0 && failure.change.upper < 0)
})

test('three-file checks cover overlap with either earlier input and unchanged replay identities', async () => {
  const [t, c] = cohorts()
  const third = shifted(609, 'c', 10)
  const result = await calculateForChat(t, correction, c, third)
  const plan = result.run.settings.plan
  assert.throws(() => factorStudy(t, plan, c), /distinct/)
  assert.throws(() => factorStudy(t, plan, third, c), /distinct/)
  for (const previous of [t, c]) {
    await assert.rejects(calculateForChat(t, correction, c, previous), /distinct/)
    const copy = structuredClone(previous)
    copy.sha256 = 'd'.repeat(64)
    copy.rows.reverse().forEach((r, i) => (r[0] = 'duplicate-' + i))
    await assert.rejects(calculateForChat(t, correction, c, copy), /repeats/)
    const partial = structuredClone(third)
    partial.rows[0][0] = previous.rows[0][0]
    partial.rows[0][1] = 'NA'
    await assert.rejects(calculateForChat(t, correction, c, partial), /disjoint/)
  }
  assert.equal(await calculateForChat(t, correction, c), undefined)
  assert.equal(await calculateForChat(t, correction + ' Do not save.', c, third), undefined)
  assert.equal(await calculateForChat(t, externalQuestion, c, third), undefined)
})
