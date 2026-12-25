import test from 'node:test'
import assert from 'node:assert/strict'
import { cohortGoal, planCohorts, sharedFields } from '../src/cohortPlanning.ts'
import { planPipeline } from '../src/workflowPipeline.ts'
import { parseTable } from '../src/dataset.ts'
import { reproduce } from '../src/chatReplay.ts'

const q = 'Investigate whether score tracks dose across this table and this table.'
const pins = ['a', 'b'].map((id) => ({ id, number: 1, format: 'csv' }))
function sample(rev, dir = 1) {
  const fields = ['score', 'dose', 'participant_id']
  const data = Array.from({ length: 40 }, (_, i) => [
    dir * 3 * i + ((i * 5) % 9),
    i,
    rev ? 100 + i : i,
  ])
  return {
    ...parseTable(
      [fields, ...data].map((row) => (rev ? row.reverse() : row).join(',')).join('\n'),
      ',',
    ),
    delimiter: ',',
    sha256: (rev ? 'b' : 'a').repeat(64),
    name: 'sample.csv',
  }
}
const a = sample(false),
  b = sample(true, -1)
const ask = async (request) => {
  assert.deepEqual(request.columns, [
    { label: 'score', kind: 'continuous', id: 'c1' },
    { label: 'dose', kind: 'continuous', id: 'c2' },
  ])
  assert.equal(request.cohorts, 2)
  assert.ok(!JSON.stringify(request).includes('sample.csv'))
  return { method: 'curve', outcome: 'c1', exposure: 'c2', adjust: [] }
}
test('opposite associations trigger project review with verified pairs in source order', async () => {
  const { result, review } = await planCohorts(a, b, pins, q, true, ask)
  assert.ok(review)
  assert.match(result.text, /opposite Pearson directions/)
  assert.equal(result.run.settings.plan.second.steps[0].x, 'c3')
  const { stages } = await planPipeline(a, result, b)
  assert.equal(stages.length, 2)
  assert.ok(stages.every((s) => s.rows === 40 && s.analysis.verifyR))
  await assert.rejects(reproduce(a, result, sample(false)), /fingerprints/)
})
test('automatic checks can remain in the browser or respect an explicit execution choice', async () => {
  const same = sample(true)
  assert.equal((await planCohorts(a, same, pins, q, true, ask)).review, false)
  assert.equal((await planCohorts(a, b, pins, q + ' Use the browser.', true, ask)).review, false)
  assert.equal((await planCohorts(a, same, pins, q + ' Verify with R.', true, ask)).review, true)
  const local = await planCohorts(a, b, pins, q, false, ask)
  assert.equal(local.review, false)
  assert.match(local.result.text, /unavailable/)
  await assert.rejects(planCohorts(a, b, pins, q + ' Verify with R.', false, ask), /shared R/)
})
test('incompatible columns, duplicate files and unsupported designs cannot silently become cohort comparisons', async () => {
  assert.throws(() => sharedFields(a, a), /different datasets/)
  assert.throws(
    () => sharedFields(a, { ...b, columns: ['participant_id', 'dose_kg', 'score'] }),
    /units/,
  )
  for (const suffix of [
    'Use paired samples',
    'Adjust for sex using Python',
    'Pool rows',
    'Join on ID',
    'Filter to group A',
    'Use Python in the browser',
    'Fit survival models',
  ])
    assert.equal(cohortGoal(q + ' ' + suffix), undefined, suffix)
  await assert.rejects(
    planCohorts(a, b, pins, q, true, async () => ({
      method: 'curve',
      outcome: 'c2',
      exposure: 'c1',
      adjust: [],
    })),
    /full objective/,
  )
})
