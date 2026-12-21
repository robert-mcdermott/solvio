import test from 'node:test'
import assert from 'node:assert/strict'
import { runRegression } from '../src/regression.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { validationGoal, multivariableGoal } from '../src/regressionPlan.ts'

const plan = {
  outcome: 'c1',
  exposure: 'c2',
  adjust: ['c3'],
  investigation: true,
  patterns: 'both',
  refine: true,
}
function cohort(test = false, drift = false) {
  const rows = Array.from({ length: 120 }, (_, i) => {
    const x = (i % 15) - 7 + (test ? 3 : 0)
    const g = (i + Number(test)) % 2
    const y = (drift ? -1 : 1) * (x * x + 7 * x * g) + 3 * g + Math.sin(7 * i + (test ? 1 : 0))
    return [y.toFixed(8), String(x), g ? 'west' : 'east', (test ? 'b' : 'a') + i]
  })
  return {
    name: 'local.csv',
    columns: ['score', 'dose', 'site', 'participant_id'],
    rows,
    delimiter: ',',
    sha256: (test ? 'b' : 'a').repeat(64),
  }
}
const train = cohort(),
  held = cohort(true)
const validate = (other) => runRegression(train, { ...plan, external: other.sha256 }, other)

test('train coding and centering survive header and category reordering, missing rows and extrapolation', () => {
  const other = cohort(true)
  other.rows.push(['NA', '4', 'west', 'b121'])
  other.columns.reverse()
  other.rows.forEach((row) => row.reverse())
  const v = validate(other).figure.external
  assert.equal(v.n, 120)
  assert.equal(v.total, 121)
  assert.equal(v.outside, 24)
  assert.equal(v.idsChecked, true)
  assert.equal(v.shifts[1].level, 'west')
  assert.ok(v.score < 1 && v.additive > 10)
  assert.ok(v.ranges.inside < 1 && v.ranges.outside < 1)
  assert.ok(v.omitted.every((loss) => loss > v.score))
  assert.ok(v.gain > v.margin)
  assert.equal(v.score, validate(held).figure.external.score)
})

test('a reversal in another cohort revises the conclusion and never changes training fits', () => {
  const a = validate(held),
    b = validate(cohort(true, true))
  assert.deepEqual(a.figure.comparison, b.figure.comparison)
  assert.deepEqual(a.figure.intervals, b.figure.intervals)
  assert.equal(a.figure.external.predicted, b.figure.external.predicted)
  assert.ok(b.figure.external.gain < 0)
  assert.match(b.snapshot.text, /did not replicate/)
  assert.match(b.snapshot.text, /failed to reduce external error/)
  assert.doesNotMatch(a.snapshot.text, /did not replicate/)
})

test('detects incompatible measurements, unknown levels, duplicates, small cohorts and overlap', () => {
  for (const [change, error] of [
    [(d) => (d.columns[1] = 'dose_mg'), /exact column/],
    [(d) => (d.rows[0][1] = 'infinite'), /Invalid number/],
    [(d) => (d.rows[1][2] = 'north'), /Unknown validation level/],
    [(d) => (d.rows[2][3] = 'a10'), /Overlapping/],
    [(d) => (d.rows[2][3] = 'b10'), /repeated/],
    [(d) => d.rows.splice(12), /20 complete/],
    [
      (d) =>
        (d.rows = train.rows
          .slice(40)
          .reverse()
          .map((r, i) => [...r.slice(0, 3), 'c' + i])),
      /match training/,
    ],
  ]) {
    const d = cohort(true)
    change(d)
    assert.throws(() => validate(d), error)
  }
  assert.throws(() => validate(train), /different validation/)
})

test('saved follow-up uses two file fingerprints and verifies the external result', async () => {
  const { snapshot, figure, report } = runRegression(train, plan)
  const settings = { kind: 'regression', plan }
  const saved = {
    ...snapshot,
    figure,
    run: await makeRecord({ input: train.sha256, settings, report }),
  }
  const proposal = proposeRevision('Validate this model on a second dataset', settings)
  assert.ok(proposal.external)
  const result = (await previewRevision(train, saved, proposal, held)).snapshot
  assert.equal(result.run.settings.plan.external, held.sha256)
  assert.equal(saved.run.settings.plan.external, undefined)
  await reproduce(train, result, held)
  await assert.rejects(reproduce(train, result, train), /fingerprint/)
  await assert.rejects(reproduce(train, result), /fingerprint/)
  result.figure.external.predicted += 2
  await assert.rejects(reproduce(train, result, held), /differs/)
  assert.equal(proposeRevision('Explain external validation', settings), undefined)
  assert.equal(validationGoal('Do not test this in another cohort'), false)
  assert.ok(multivariableGoal('Train a model on one cohort and evaluate another cohort'))
  assert.ok(multivariableGoal('Train on one cohort and evaluate on another'))
})

test('logistic validation freezes a first-level event and rejects sparse events', () => {
  const logistic = {
    ...plan,
    event: 0,
    patterns: undefined,
    refine: undefined,
    external: held.sha256,
  }
  const a = cohort(),
    b = cohort(true)
  for (const d of [a, b])
    d.rows.forEach((r, i) => {
      r[0] = i % 3 === 0 ? 'yes' : 'no'
    })
  b.rows.reverse()
  const v = runRegression(a, logistic, b).figure.external
  assert.equal(v.observed, 1 / 3)
  assert.ok(v.predicted < 0.5)
  assert.ok(Math.abs(v.constant - 2 / 9) < 1e-10)
  b.rows.forEach((r) => {
    r[0] = 'no'
  })
  assert.throws(() => runRegression(a, logistic, b), /five complete events/)
})

test('shared binary combinations are expected in distinct populations', () => {
  const a = cohort(),
    b = cohort(true)
  for (const d of [a, b])
    d.rows.forEach((r, i) => {
      r[0] = i % 5 < (i % 2 === 0 ? 2 : 3) ? 'event' : 'control'
      r[1] = i % 3 === 0 ? 'active' : 'placebo'
    })
  const v = runRegression(
    a,
    { ...plan, event: 0, refine: undefined, patterns: undefined, external: b.sha256 },
    b,
  )
  assert.equal(v.figure.external.n, 120)
})

test('a systematic offset prompts a calibration check without refitting on the second cohort', () => {
  const d = cohort(true)
  d.rows.forEach((r) => {
    r[0] = String(+(Number(r[0]) + 50).toFixed(8))
  })
  const result = validate(d)
  assert.match(result.snapshot.text, /systematic measurement offsets/)
  assert.equal(result.figure.external.predicted, validate(held).figure.external.predicted)
  assert.ok(
    validationGoal('Validate on another cohort and explain why the gains failed to replicate'),
  )
})
