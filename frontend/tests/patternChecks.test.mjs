import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import {
  investigationDraft,
  unmatchedAdjustments,
  multivariableGoal,
  unsupportedRegression,
} from '../src/regressionPlan.ts'
import { runRegression } from '../src/regression.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { regressionScript } from '../src/studyScript.ts'
import { conclusion } from '../src/patternChecks.ts'

function table(row, n = 120) {
  const rows = Array.from({ length: n }, (_, i) =>
    row(i, (i % 15) - 7, i % 2, Math.sin(7 * i))
      .map((v) => (typeof v === 'number' ? +v.toFixed(7) : v))
      .join(','),
  )
  return {
    ...parseTable(['score,dose,site,age', ...rows].join('\n'), ','),
    sha256: 'b'.repeat(64),
    delimiter: ',',
    name: 'table.csv',
  }
}
const data = table((i, x, g, e) => [
  x * x + 7 * x * g + 3 * g + e,
  x,
  g ? 'west' : 'east',
  20 + (i % 13),
])
const plan = {
  outcome: 'c1',
  exposure: 'c2',
  adjust: ['c3', 'c4'],
  investigation: true,
  patterns: 'both',
  refine: true,
}
const analyze = (d, p = plan) => runRegression(d, p).figure.comparison.checks

test('a named modifier and a separate adjustment enter the reviewed family, without a threshold search', () => {
  const q =
    'Does the effect of dose on score vary by site adjusting for age? Also check for nonlinear effects.'
  assert.equal(multivariableGoal(q), true)
  const cols = profile(data, 'common')
  assert.equal(unmatchedAdjustments(q, cols, plan), '')
  assert.equal(unmatchedAdjustments(q.replace('site', 'stage'), cols, plan), 'stage')
  assert.deepEqual(
    investigationDraft('Does site modify the effect of dose on score adjusting for age?', cols),
    { ...plan, patterns: 'interactions' },
  )
  assert.deepEqual(
    investigationDraft(
      'Regress score on dose adjusting for site and age. Look for unexpected patterns.',
      cols,
    ),
    plan,
  )
  assert.deepEqual(investigationDraft(q, profile(data, 'common')), plan)
  assert.match(
    unsupportedRegression('Find the best cutoff for interactions', 'interactions'),
    /cutoffs/,
  )
  for (const q of [
    'Search for subgroup differences in published studies',
    'Explain nonlinear regression',
    'Are there drug interactions in this cohort?',
    'Do not check interactions in my data',
  ])
    assert.equal(multivariableGoal(q), false)
})
test('separate extensions retain the adjusted model and account for the full family', () => {
  const fit = runRegression(data, plan)
  const base = runRegression(data, { ...plan, patterns: undefined, refine: undefined })
  assert.deepEqual(fit.figure.intervals, base.figure.intervals)
  const [curve, site, age] = fit.figure.comparison.checks
  assert.ok(Math.abs(curve.test.estimate - 1) < 0.05)
  assert.ok(Math.abs(site.test.estimate - 7) < 0.1)
  assert.equal(site.points[0].level, 'east')
  assert.equal(site.points[1].count, 60)
  assert.ok(Math.abs(site.points[1].estimate - site.points[0].estimate - site.test.estimate) < 1e-9)
  assert.match(conclusion(site), /persists/)
  assert.match(conclusion(age), /Inconclusive/)
  assert.match(fit.snapshot.text, /Holm correction across 3/)
  assert.doesNotMatch(regressionScript(plan), /dose|east|west/)
})
test('withhold thin or unsupported comparisons, preserve their correction slots', () => {
  const p = { ...plan, adjust: ['c3'] }
  const check = (row, n) => analyze(table(row, n), p)
  const [binary, term] = check((i, x, g, e) => [x + e, g, +(i % 5 < 2), 20 + (i % 13)])
  assert.equal(binary.reason, 'binary')
  assert.equal(term.test.holm, Math.min(1, 2 * term.test.p))
  const [, empty] = check((i, x, g, e) => [x + e, g, +(i % 8 === 0), 20 + (i % 13)])
  assert.equal(empty.reason, 'sparse')
  const [, thin] = check((i, x, g, e) => [x + e, x, +(i < 9), 20 + (i % 13)])
  assert.equal(thin.reason, 'sparse')
  const [, unsupported] = check((i, x, g, e) => [x + e, x + 20 * g, g, 20 + (i % 13)])
  assert.equal(unsupported.reason, 'overlap')
  const [few] = check((i, x, g, e) => [x + e, i % 4, 20 + (i % 13), g])
  assert.equal(few.reason, 'variation')
  const short = check((i, x, g, e) => [x + e, x, g, 20 + (i % 13)], 29)
  assert.ok(short.every((t) => t.reason === 'sparse'))
})
test('do not promote a nominal, fragile or uncheckable result', () => {
  const result = { test: { p: 0.03, holm: 0.06, estimate: 1 } }
  assert.match(conclusion(result), /before correction only/)
  result.test.holm = 0.04
  assert.match(conclusion(result), /unresolved/)
  result.deletion = { holm: 0.01, estimate: -1 }
  assert.match(conclusion(result), /sensitive/)
  const nullData = table((i, x, g, e) => [5 * x + 2 * g + e, x, g, 20 + (i % 13)])
  assert.match(runRegression(nullData, plan).snapshot.text, /cannot establish linearity/)
})
test('follow-up expands the original family, verifies the saved fit and fingerprints all new estimates', async () => {
  const settings = { kind: 'regression', plan: { ...plan, patterns: 'curvature' } }
  const { snapshot, figure, report } = runRegression(data, settings.plan)
  const run = await makeRecord({ settings, report, input: data.sha256 })
  const request = proposeRevision('Check for subgroup differences and update the report.', settings)
  assert.deepEqual(request.settings.plan, plan)
  const revision = await previewRevision(data, { ...snapshot, figure, run }, request)
  await reproduce(data, revision.snapshot)
  revision.snapshot.figure.comparison.checks[0].points[1].estimate += 1
  await assert.rejects(reproduce(data, revision.snapshot))
})
test('avoid extrapolating binary exposure contrasts and withhold sparse binary events', () => {
  const p = { ...plan, adjust: ['c3'], patterns: 'interactions' }
  const edge = table((i, x, g, e) => [x + e, g, x + 12 * g, 20 + (i % 13)])
  assert.equal(analyze(edge, p)[0].reason, 'overlap')
  const rare = table((i, x, g) => [+(i % 9 === 0), x, g, 20 + (i % 13)])
  assert.equal(analyze(rare, { ...p, event: 1 })[0].reason, 'sparse')
})
test('allow four adjustment terms and compare log-odds after reversing the event', () => {
  const rows = Array.from({ length: 180 }, (_, i) =>
    [+(i % 7 < 3), i % 19, i % 2, i % 13, i % 11, i % 17].join(','),
  )
  const d = parseTable(['event,predictor,arm,age,baseline,score', ...rows].join('\n'), ',')
  const test = (event) => analyze(d, { ...plan, event, adjust: ['c3', 'c4', 'c5', 'c6'] })
  const a = test(1),
    b = test(0)
  assert.equal(a.length, 5)
  a.forEach((c, i) => {
    assert.ok(Math.abs(c.test.estimate + b[i].test.estimate) < 1e-8)
    assert.ok(Math.abs(c.test.holm - b[i].test.holm) < 1e-8)
    assert.ok(Math.abs(c.points[1].lower + b[i].points[1].upper) < 1e-8)
  })
})

test('conversational questions resolve named modifiers only against the verified adjustment set', async () => {
  const settings = { kind: 'regression', plan: { ...plan, patterns: undefined, refine: undefined } }
  const { snapshot, figure, report } = runRegression(data, settings.plan)
  const run = await makeRecord({ settings, report, input: data.sha256 })
  const follow = (q) =>
    previewRevision(data, { ...snapshot, figure, run }, proposeRevision(q, settings))
  const a = await follow('Does the effect vary by site?')
  assert.equal(a.snapshot.run.settings.plan.patterns, 'interactions')
  const b = await follow('Could that relationship be nonlinear?')
  assert.equal(b.snapshot.run.settings.plan.patterns, 'curvature')
  await assert.rejects(follow('Does it differ by stage?'), /adjustment from the saved model/)
})

test('joint model separates a proxy interaction from curvature and a real modifier', () => {
  const d = table((i, x, g, e) => [x * x + 2 * x * g + 3 * g + e, x, g, 40 + x + (i % 7)])
  const { figure, snapshot } = runRegression(d, plan)
  const { checks, refinement } = figure.comparison
  assert.ok(checks[2].test.holm < 0.05)
  assert.ok(refinement.terms[2].holm > 0.05)
  assert.match(snapshot.text, /Interaction with age · Separate signal lost support/)
  assert.ok(refinement.terms[0].holm < 0.05 && refinement.terms[1].holm < 0.05)
  assert.match(snapshot.text, /candidate for external validation/)
  assert.equal(refinement.validation.folds.length, 5)
  assert.ok(refinement.validation.folds.every((f) => f.joint < f.base && f.joint < f.omitted[0]))
})

test('a training fold that loses subgroup support blocks the entire validation', () => {
  const d = table((i, x, g, e) => [x * x + g + e, x, +(i < 10), i % 11])
  const { figure, snapshot } = runRegression(d, plan)
  assert.deepEqual(figure.comparison.refinement.validation, { reason: 'support' })
  assert.match(snapshot.text, /Held-out comparison withheld/)
  assert.doesNotMatch(snapshot.text, /candidate for external validation/)
})

test('refine legacy checked fits after fingerprint verification and preserve the requested family', async () => {
  const legacy = { ...plan, patterns: 'interactions' }
  delete legacy.refine
  const settings = { kind: 'regression', plan: legacy }
  const { snapshot, report, figure } = runRegression(data, legacy)
  assert.equal(figure.comparison.refinement, undefined)
  const run = await makeRecord({ settings, report, input: data.sha256 })
  for (const q of [
    'Refine the model and update the report.',
    'Do these findings hold up on held-out data?',
    'Test these patterns together.',
  ]) {
    const proposal = proposeRevision(q, settings)
    assert.equal(proposal.settings.plan.patterns, 'interactions')
    assert.equal(proposal.settings.plan.refine, true)
  }
  const result = await previewRevision(
    data,
    { ...snapshot, figure, run },
    proposeRevision('Cross-validate the model', settings),
  )
  const saved = result.snapshot
  await reproduce(data, saved)
  const validation = saved.figure.comparison.refinement.validation
  assert.deepEqual(Object.keys(validation.folds[0]).sort(), ['base', 'joint', 'n', 'omitted'])
  validation.folds[0].omitted[1] += 1
  await assert.rejects(reproduce(data, saved))
})

test('specific validation requests cannot silently become five shuffled folds', () => {
  for (const q of [
    '10-fold cross-validation',
    'leave-one-out testing',
    'external validation',
    'blocked folds',
  ]) {
    assert.match(unsupportedRegression(q, 'both'), /unavailable/)
  }
  assert.equal(
    unsupportedRegression('Compare predictive performance with five-fold cross-validation', 'both'),
    '',
  )
  assert.equal(
    proposeRevision('Test these patterns together and publish the report', {
      kind: 'regression',
      plan,
    }),
    undefined,
  )
})

test('long headers preserve all joint estimates within the saved narrative limit', () => {
  const names = Array.from({ length: 6 }, (_, i) => 'a'.repeat(59) + i)
  const rows = Array.from({ length: 180 }, (_, i) =>
    [+(i % 7 < 3), i % 19, i % 2, i % 13, i % 11, i % 17].join(','),
  )
  const d = parseTable([names.join(','), ...rows].join('\n'), ',')
  const { figure, snapshot } = runRegression(d, {
    ...plan,
    adjust: ['c3', 'c4', 'c5', 'c6'],
    event: 1,
  })
  assert.equal(figure.comparison.refinement.terms.length, 5)
  assert.ok(snapshot.text.length <= 4000)
  assert.match(snapshot.text, /Held-out Brier score/)
})
