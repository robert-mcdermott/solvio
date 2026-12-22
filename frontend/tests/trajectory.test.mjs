import { siteResult } from '../src/trajectorySites.ts'
import { partitions, validateParticipants, cvSummary, scenarios } from '../src/trajectoryChecks.ts'
import { basis } from '../src/trajectoryFit.ts'
import test from 'node:test'
import assert from 'node:assert/strict'
import { mixedGoal, mixedPlan, runMixed } from '../src/mixed.ts'
import { trajectoryPoint } from '../src/trajectory.ts'
import { outcomeFollowup } from '../src/regressionPlan.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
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
  assert.equal(figure.fits.length, 6)
  assert.match(trajectoryPoint(figure, 10).label, /5\.403/)
  const span = figure.groups[0].last
  assert.ok(individuals.every((v, i) => Math.abs((2 * v.slope) / span - Math.sin(i * 2)) < 0.2))
  const settings = { kind: 'mixed', plan }
  const run = await makeRecord({ settings, report, input: data.sha256 })
  const saved = { ...snapshot, figure, run }
  assert.doesNotMatch(JSON.stringify(saved), /private-|individuals|assignedIds/)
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
  assert.equal(f.skipped.filter((s) => s.reason === 'support').length, 5)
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
    plan: { ...mixedPlan(data, prompt), compare: undefined, investigate: undefined, delta: 5 },
  })
  assert.equal(revision.settings.plan.compare, true)
  assert.equal(revision.settings.plan.delta, null)
})

test('natural spline is continuous across knots with linear tails and analytic rates', () => {
  for (const t of [-1.5, -1, -1 / 3, 0, 1 / 3, 1, 1.5]) {
    const h = 1e-5
    const left = basis(4, t - h),
      right = basis(4, t + h)
    basis(4, t, true).forEach((v, i) =>
      assert.ok(Math.abs((right[i] - left[i]) / (2 * h) - v) < 1e-8),
    )
  }
  assert.deepEqual(basis(4, 1, true), basis(4, 2, true))
})
test('validation refits training scales, curve and selection without seeing withheld participants', () => {
  const data = study()
  const rows = Array.from({ length: 32 }, (_, i) => ({
    id: 'private-' + i,
    arm: 0,
    values: data.rows
      .slice(i * 6, i * 6 + 6)
      .filter((r) => r[2] !== 'NA')
      .map((r) => [+r[1], +r[2]]),
  }))
  const groups = [{ repeated: 32 }]
  const assignment = partitions(rows, 1)
  assert.deepEqual(assignment, partitions([...rows].reverse(), 1).reverse())
  const original = validateParticipants(rows, groups)
  assert.equal(
    original.reduce((s, f) => s + f.n, 0),
    32,
  )
  assert.ok(cvSummary(original).rmse > 0)
  rows[0].values.push([15, 2000])
  const refit = validateParticipants(rows, groups)
  const k = assignment[0]
  assert.deepEqual(
    original[k].scores.map((v) => v.aic),
    refit[k].scores.map((v) => v.aic),
  )
  assert.notEqual(original[k].scores[0].loss, refit[k].scores[0].loss)
  assert.equal(original[k].outside + 1, refit[k].outside)
  assert.equal(cvSummary([...original.slice(0, 4), { selected: null, scores: [] }]).rmse, null)
})
test('only a confirmed common schedule fills absent rows and legacy records replay without checks', () => {
  const data = study()
  const plan = mixedPlan(data, prompt)
  const legacy = runMixed(data, { ...plan, investigate: undefined }).figure
  assert.equal(legacy.check, undefined)
  assert.equal(legacy.fits.length, 4)
  for (const [i, row] of data.rows.entries()) row[1] = String(i % 6)
  data.rows = data.rows.filter((_, i) => i % 12 !== 5)
  const explicit = runMixed(data, plan).figure
  const shared = runMixed(data, { ...plan, sharedSchedule: true }).figure
  assert.equal(explicit.check.missing.blocks[0].terminal, 0)
  assert.equal(shared.check.missing.blocks[0].terminal, 16)
  assert.equal(shared.check.missing.blocks[0].gaps, 11)
  assert.equal(shared.effect, explicit.effect)
  assert.deepEqual(shared.check.folds, explicit.check.folds)
  assert.equal(scenarios(shared.check, shared.fits[0]).length, 3)
})
test('terminal loss can reverse the direction of a small change', () => {
  const data = study()
  for (const [i, row] of data.rows.entries()) {
    const person = Math.floor(i / 6),
      k = i % 6
    row[1] = String(k)
    row[2] =
      k === 5 && person % 2 === 0
        ? 'NA'
        : String(10 + Math.cos(person) * 4 + Math.sin(person * 4 + k * 2))
  }
  const plan = mixedPlan(
    data,
    'Compare spline trajectories and test prediction on held-out participants',
  )
  const result = runMixed(data, plan)
  assert.equal(result.figure.check.missing.blocks[0].early, 16)
  assert.match(result.snapshot.text, /direction is sensitive at one SD/)
  assert.match(result.snapshot.text, /original 95% interval already includes zero/)
})

test('pooled contrasts preserve missing patterns, covariance and replay in a separate cohort', async () => {
  const train = study(true),
    plan = mixedPlan(train, 'Fit longitudinal models for score using multiple imputation')
  const { figure, report, snapshot } = runMixed(train, plan)
  const settings = { kind: 'mixed', plan }
  const saved = {
    ...snapshot,
    figure,
    run: await makeRecord({ settings, report, input: train.sha256 }),
  }
  const { estimates, variances, pooled } = figure.pooled
  assert.equal(estimates.length, 20)
  const [main, low, high] = pooled
  const avg = estimates.reduce((s, v) => s + v, 0) / 20
  assert.ok(Math.abs(main.estimate - avg) < 1e-9)
  assert.ok(Math.abs(main.within - variances.reduce((s, v) => s + v[0], 0) / 20) < 1e-9)
  assert.ok(Math.abs(main.between - estimates.reduce((s, v) => s + (v - avg) ** 2, 0) / 19) < 1e-9)
  assert.ok(low.estimate < main.estimate && main.estimate < high.estimate)
  assert.ok(main.between > 0 && main.df > 0 && main.df < 32)
  assert.ok(low.within !== high.within)
  const choice = proposeRevision('Can you validate this on a second cohort?', settings)
  assert.ok(choice.external)
  const validation = {
    ...train,
    sha256: '1'.repeat(64),
    rows: train.rows.map(([id, t, y, g]) => ['new-' + id, t, y, g]),
  }
  validation.rows.push(['new-only', '100', '-98765', 'A'])
  const result = await previewRevision(train, saved, choice, validation)
  const f = result.snapshot.figure
  assert.equal(f.external[0].outside, 1)
  assert.equal(f.external[0].unscored, 1)
  assert.equal(f.external[0].missing + f.external[1].missing, 11)
  assert.deepEqual(f.pooled, figure.pooled)
  assert.deepEqual(f.fits, figure.fits)
  assert.doesNotMatch(JSON.stringify(result.snapshot), /new-only|private-/)
  assert.ok(result.snapshot.text.length <= 4000)
  const replay = await replayCalculation(train, result.snapshot, validation)
  assert.deepEqual(replay.rebuilt.figure, f)
  await assert.rejects(
    replayCalculation(train, result.snapshot, { ...validation, sha256: '2'.repeat(64) }),
    /fingerprint/,
  )
  const changed = {
    ...validation,
    sha256: '3'.repeat(64),
    rows: validation.rows.map(([id, t, y, g]) => [id, t, y === 'NA' ? y : String(+y + 20), g]),
  }
  const updated = runMixed(train, { ...plan, external: changed.sha256 }, changed).figure
  assert.deepEqual(updated.pooled, f.pooled)
  assert.deepEqual(updated.check, f.check)
  for (const [i, a] of f.external.entries())
    assert.ok(Math.abs((updated.external[i].signed - a.signed) / a.participants + 20) < 1e-9)
})
test('validation rejects ambiguous IDs, missing columns, incompatible groups and extrapolation', () => {
  const t = study(true),
    p = { ...mixedPlan(t, prompt), external: 'a'.repeat(64) }
  const v = { ...t, sha256: p.external }
  const run = (rows) => runMixed(t, p, { ...v, rows })
  assert.throws(() => run(t.rows), /overlap/)
  const independent = t.rows.map(([id, ...row]) => ['val' + id, ...row])
  assert.throws(() => run([...independent, independent[0]]), /one row/)
  assert.throws(() => run([...independent, ['new', '5', '10', 'C']]), /group labels/)
  assert.throws(() => run(independent.map(([id, x, y, g]) => [id, String(+x + 40), y, g])), /eight/)
  assert.throws(() => runMixed(t, p, { ...v, columns: ['subject', 'week', 'new', 'arm'] }), /score/)
  assert.throws(() => runMixed(t, p), /validation table/)
})
test('missing visits outside observed support do not enter the pooled fit', () => {
  const t = study(),
    p = mixedPlan(t, prompt)
  const f = runMixed(t, p).figure
  t.rows.push(['private-1', '999', 'NA'])
  const extra = runMixed(t, p).figure
  assert.equal(extra.check.missing.blocks[0].excluded, 1)
  assert.deepEqual(f.pooled, extra.pooled)
  t.rows = t.rows.filter((r) => r[2] !== 'NA')
  assert.equal(runMixed(t, p).figure.pooled, undefined)
})

test('new cohort requests and explanations of saved estimates use different chat actions', () => {
  const data = study(),
    plan = mixedPlan(data, prompt)
  assert.equal(mixedGoal('Use multiple imputation for my longitudinal measurements'), true)
  assert.equal(mixedPlan(data, prompt + ' without imputation').pool, undefined)
  for (const q of [
    'Could you validate it externally?',
    'Does this model replicate in an independent cohort?',
    'Test it on a second data set',
  ]) {
    assert.equal(outcomeFollowup(q, false, false, true), false)
    assert.equal(proposeRevision(q, { kind: 'mixed', plan }).external, true)
  }
  for (const q of [
    'What was the external bias?',
    'How did the model perform in the second cohort?',
    'Did imputation change the conclusion?',
  ]) {
    assert.equal(outcomeFollowup(q, false, false, true), true)
    assert.equal(proposeRevision(q, { kind: 'mixed', plan }), undefined)
  }
})

function multiSite() {
  const t = study(true)
  const train = {
    ...t,
    columns: [...t.columns, 'hospital'],
    rows: t.rows.map((r) => [...r, 'North-private']),
  }
  const plan = mixedPlan(train, 'Investigate longitudinal models for score across institutions')
  const v = {
    ...train,
    sha256: '7'.repeat(64),
    columns: ['hospital', ...t.columns],
    rows: ['East-private', 'West-private', 'South-private'].flatMap((site, j) =>
      t.rows.map(([id, time, y, g]) => [
        site,
        'held-' + j + id,
        time,
        y === 'NA' ? y : String(+y + (j === 0 ? -13 : 13)),
        g,
      ]),
    ),
  }
  return { train, plan, v, p: { ...plan, external: v.sha256, site: 'c1' } }
}
test('site correction is learned strictly outside the target, preserves training and warns of harm', async () => {
  const { train, v, p, plan } = multiSite()
  const { figure, report, snapshot } = runMixed(train, plan)
  const settings = { kind: 'mixed', plan }
  const saved = {
    ...snapshot,
    figure,
    run: await makeRecord({ settings, input: train.sha256, report }),
  }
  const q = 'Investigate generalization across different hospitals'
  const proposal = proposeRevision(q, settings)
  assert.ok(proposal.sites)
  const result = await previewRevision(train, saved, proposal, v, undefined, 'c1')
  const updated = result.snapshot.figure
  assert.deepEqual(updated.fits, figure.fits)
  assert.deepEqual(updated.pooled, figure.pooled)
  assert.doesNotMatch(JSON.stringify(result.snapshot), /-private|held-[012]private|private-\d/)
  const { transfer } = updated
  const a = siteResult(transfer, 0)
  assert.equal(a.full.status, 'Higher error')
  assert.ok(a.full.rmse > a.partial.rmse && a.partial.rmse > a.rmse)
  assert.ok(a.standardized !== null && a.gapError !== null)
  assert.match(result.snapshot.text, /Avoid a common correction/)
  const changed = structuredClone(v)
  for (const r of changed.rows)
    if (r[0] === 'East-private' && r[3] !== 'NA') r[3] = String(+r[3] + 26)
  const next = runMixed(train, p, changed).figure.transfer
  assert.equal(siteResult(next, 0).full.offset, a.full.offset)
  assert.equal(siteResult(next, 0).full.status, 'Lower error')
  assert.notEqual(siteResult(next, 1).full.offset, siteResult(transfer, 1).full.offset)
  const replay = await replayCalculation(train, result.snapshot, v)
  assert.deepEqual(replay.rebuilt.figure.transfer, transfer)
})
test('recorded terminal gaps, missing rows, precision and range checks use the correct denominators', () => {
  const { train, v, p } = multiSite()
  for (const [i, r] of v.rows.entries()) {
    if (r[0] !== 'East-private') continue
    if (i % 6 === 5) r[3] = 'NA'
    if (r[3] !== 'NA') r[3] = String(Math.round(+r[3]))
  }
  v.rows.push(
    ['East-private', 'absent', '1', 'NA', 'A'],
    ['East-private', 'outside', '15', '500', 'B'],
  )
  const s = runMixed(train, p, v).figure.transfer.sites[0]
  assert.deepEqual([s.n, s.unscored, s.terminal, s.missing, s.outside], [32, 2, 32, 44, 1])
  assert.equal(s.whole, s.observations)
  assert.equal(s.withGaps, 32)
})
test('reject reused sites, participants at multiple institutions, inadequate support and invalid mappings', () => {
  const { train, v, p } = multiSite()
  const run = (rows) => runMixed(train, p, { ...v, rows })
  assert.throws(() => run([...v.rows, ['north-PRIVATE', 'x', '1', '1', 'A']]), /different sites/)
  assert.throws(
    () => run([...v.rows, ['West-private', v.rows[0][1], '12', '1', 'A']]),
    /multiple sites/,
  )
  assert.throws(() => run([...v.rows, ['Tiny', 'x', '1', '1', 'A']]), /fewer than eight/)
  assert.throws(() => run(v.rows.map((r) => ['Single', ...r.slice(1)])), /2 to 12/)
  assert.throws(() => runMixed(train, { ...p, site: 'c5' }, v), /separate site/)
  assert.throws(() => runMixed(train, { ...p, external: undefined }), /validation table/)
})
