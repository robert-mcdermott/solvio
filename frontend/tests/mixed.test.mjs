import assert from 'node:assert/strict'
import test from 'node:test'
import { mixedGoal, mixedPlan, mixedSummary, runMixed } from '../src/mixed.ts'
import { proposeRevision } from '../src/chatRevisions.ts'
import { makeRecord, replayCalculation } from '../src/chatReplay.ts'
import { outcomeFollowup } from '../src/regressionPlan.ts'
import { suggestTool } from '../src/toolSuggestions.ts'

const q = 'Fit a mixed-effects model for score in my CSV. Check dropout.'
function balanced(scale = 2) {
  const rows = []
  for (let i = 0; i < 8; i++) {
    for (let k = 0; k < 3; k++) {
      rows.push([
        'private-' + i,
        String(k * 7),
        String(5 + k + scale * (i < 4 ? -1 : 1) + (i % 2 ? 1 : -1) * [1, -2, 1][k]),
      ])
    }
  }
  return {
    name: 'measurements.csv',
    columns: ['participant_id', 'day', 'score'],
    rows,
    sha256: 'a'.repeat(64),
  }
}
const plan = mixedPlan(balanced(), q)
test('mixed model fits known within and between variance, change, and the zero boundary', () => {
  const { figure: f } = runMixed(balanced(), plan)
  assert.ok(Math.abs(f.noise - 3.2) < 1e-9)
  assert.ok(Math.abs(f.random - (32 / 7 - 3.2 / 3)) < 1e-9)
  assert.ok(Math.abs(f.arms[0].change - 2) < 1e-10)
  assert.ok(Math.abs(f.arms[0].v11 - 0.8) < 1e-10)
  assert.equal(runMixed(balanced(0), plan).figure.random, 0)
  assert.equal(mixedSummary(f).weight, 0)
  assert.ok(!JSON.stringify(f).includes('private-'))
})
test('separate gaps and terminal loss, replay and vary the shift without changing the model', async () => {
  const data = balanced()
  data.rows[1][2] = 'NA'
  data.rows[5][2] = ''
  data.rows.splice(8, 1)
  const result = runMixed(data, plan)
  const a = result.figure.arms[0]
  assert.equal(a.gap, 1)
  assert.equal(a.visits[2].terminal, 2)
  assert.equal(a.baselineGap, null)
  assert.equal(mixedSummary(result.figure).weight, 0.25)
  const settings = { kind: 'mixed', plan }
  const run = await makeRecord({ settings, report: result.report, input: data.sha256 })
  const saved = { ...result.snapshot, figure: result.figure, run }
  const { rebuilt } = await replayCalculation(data, saved)
  assert.deepEqual(rebuilt.figure, result.figure)
  const next = proposeRevision('Set the dropout shift to 20', settings)
  const updated = runMixed(data, next.settings.plan)
  assert.deepEqual(updated.figure.arms, result.figure.arms)
  assert.match(updated.snapshot.text, /range reaches zero/)
  result.figure.noise += 1
  await assert.rejects(replayCalculation(data, saved), /differs/)
})
test('decline invalid schedules, missing baselines, changing arms and binary outcomes', () => {
  const d = balanced()
  d.rows.push(d.rows[0])
  assert.throws(() => runMixed(d, plan), /Duplicate visit/)
  d.rows.pop()
  d.rows[0][2] = 'NA'
  assert.throws(() => runMixed(d, plan), /first scheduled/)
  const other = balanced()
  other.columns.push('arm')
  other.rows.forEach((r, i) => r.push(i % 2 ? 'B' : 'A'))
  assert.throws(() => runMixed(other, { ...plan, group: 3 }), /changes groups/)
  other.rows.forEach((r, i) => (r[2] = String(i % 2)))
  assert.throws(() => runMixed(other, plan), /continuous outcome/)
})
test('route analysis requests and follow-ups while leaving literature questions alone', () => {
  assert.equal(suggestTool(q, []).id, 'plan_browser')
  assert.ok(mixedGoal('Compare repeated measures by group in my file'))
  assert.ok(!mixedGoal('Search PubMed for studies using longitudinal models', true))
  assert.ok(outcomeFollowup('Could dropout reverse this result?', false, true))
  assert.ok(!outcomeFollowup('Search for studies of longitudinal change', false, true))
})
