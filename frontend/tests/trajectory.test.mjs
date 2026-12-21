import test from 'node:test'
import assert from 'node:assert/strict'
import { mixedGoal, mixedPlan, runMixed } from '../src/mixed.ts'
import { trajectoryPoint } from '../src/trajectory.ts'
import { outcomeFollowup } from '../src/regressionPlan.ts'
import { proposeRevision } from '../src/chatRevisions.ts'
import { makeRecord, replayCalculation } from '../src/chatReplay.ts'

const prompt =
  'Compare longitudinal models for score in my CSV with irregular visits and random slopes'
function study(grouped = false) {
  const rows = []
  for (let i = 0; i < 32; i++) {
    const arm = grouped && i >= 16
    for (let k = 0; k <= 5; k++) {
      const t = k + i * 0.013 + (arm ? 1 : 0)
      const y =
        20 +
        4 * Math.cos(i) +
        t * (2 + Math.sin(i * 2) + (arm ? 1 : 0)) +
        0.5 * t * t +
        0.3 * Math.sin(13 * i + 3 * k)
      rows.push([
        'private-' + i,
        String(t),
        i % 3 === 1 && k === 2 ? 'NA' : String(y),
        ...(grouped ? [arm ? 'B' : 'A'] : []),
      ])
    }
  }
  return {
    name: 'study.csv',
    sha256: '0'.repeat(64),
    columns: ['subject', 'week', 'score', ...(grouped ? ['arm'] : [])],
    rows,
  }
}
test('irregular times, quadratic trajectories and shrunken slopes stay reproducible with local tracks only', async () => {
  const data = study()
  const plan = mixedPlan(data, prompt)
  assert.equal(plan.compare, true)
  const { individuals, figure, report, snapshot } = runMixed(data, plan)
  assert.equal(figure.selected, 'quadraticSlope')
  assert.equal(figure.groups[0].distinct, 181)
  assert.equal(figure.omitted, 11)
  assert.equal(figure.fits.length, 4)
  assert.match(trajectoryPoint(figure, 10).label, /5\.403/)
  const span = figure.groups[0].last
  assert.ok(individuals.every((v, i) => Math.abs((2 * v.slope) / span - Math.sin(i * 2)) < 0.2))
  const settings = { kind: 'mixed', plan }
  const run = await makeRecord({ settings, report, input: data.sha256 })
  const saved = { ...snapshot, figure, run }
  assert.doesNotMatch(JSON.stringify(saved), /private-|individuals|terminal/)
  const { rebuilt } = await replayCalculation(data, saved)
  assert.deepEqual(rebuilt.figure, figure)
  figure.effect += 1
  await assert.rejects(replayCalculation(data, saved), /differs/)
})
test('group comparison uses common support and is invariant to time origin, units and order', () => {
  const data = study(true),
    plan = mixedPlan(data, prompt)
  const f = runMixed(data, plan).figure
  const [a, b] = f.groups
  assert.equal(f.selected, 'quadraticSlope')
  const fit = f.fits.find((v) => v.id === f.selected)
  const u = (t) => (2 * (t - a.first)) / (b.last - a.first) - 1
  const change = fit.blocks.map(
    ({ beta }) => beta[1] * (u(a.last) - u(b.first)) + beta[2] * (u(a.last) ** 2 - u(b.first) ** 2),
  )
  assert.ok(Math.abs(f.effect - change[1] + change[0]) < 1e-9)
  data.rows.reverse().forEach((row) => {
    row[1] = String(1e4 + 7 * Number(row[1]))
  })
  const g = runMixed(data, plan).figure
  assert.equal(g.selected, f.selected)
  assert.ok(Math.abs(f.effect - g.effect) < 1e-5 && Math.abs(f.half - g.half) < 1e-5)
  for (const row of data.rows) if (row[3] === 'B') row[1] = String(+row[1] + 100)
  assert.throws(() => runMixed(data, plan), /overlapping/)
})
test('withhold unsupported patterns and reject duplicates, missing histories and scheduled shifts', () => {
  const data = study(),
    plan = mixedPlan(data, prompt)
  data.rows = data.rows.filter((_, i) => i % 6 < 2)
  const f = runMixed(data, plan).figure
  assert.equal(f.selected, 'linear')
  assert.equal(f.skipped.filter((s) => s.reason === 'support').length, 3)
  assert.throws(() => runMixed(data, { ...plan, delta: 2 }), /common visit/)
  data.rows.push(data.rows[0])
  assert.throws(() => runMixed(data, plan), /Duplicate/)
  data.rows.pop()
  data.rows[0][2] = data.rows[1][2] = 'NA'
  assert.throws(() => runMixed(data, plan), /measured outcome/)
})
test('route model comparisons, revisions, saved explanations and literature separately', () => {
  const data = study()
  assert.ok(mixedGoal(prompt))
  assert.ok(!mixedGoal('Find papers about random slopes in longitudinal studies'))
  assert.ok(outcomeFollowup('Which model fit best and why?', false, false, true))
  assert.ok(!outcomeFollowup('Search papers on model comparisons', false, false, true))
  const revision = proposeRevision('Try random slopes', {
    kind: 'mixed',
    plan: { ...mixedPlan(data, prompt), compare: undefined, delta: 5 },
  })
  assert.equal(revision.settings.plan.compare, true)
  assert.equal(revision.settings.plan.delta, null)
})
