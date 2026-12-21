import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { tableExecution } from '../src/execution.ts'
import {
  investigationDraft,
  multivariableGoal,
  unmatchedAdjustments,
} from '../src/regressionPlan.ts'
import { runRegression, fitSize } from '../src/regression.ts'
import { regressionScript } from '../src/studyScript.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'

const q =
  'Investigate whether score differs by arm in my CSV. Check for confounding and compare adjusted models.'
const parse = (rows) => ({
  ...parseTable(rows.join('\n'), ','),
  sha256: 'a'.repeat(64),
  delimiter: ',',
  name: 'private.csv',
})
// Both arms have overlap. The direction reverses after accounting for age.
const rows = Array.from({ length: 96 }, (_, i) => {
  const arm = i % 2,
    age = 20 + (i % 13) + 6 * arm
  const score = age * 4 - 3 * arm + Math.sin(i)
  return [
    'secret-' + i,
    score.toFixed(5),
    arm,
    age,
    (i * 5) % 17,
    (1 + Math.cos(i)).toFixed(5),
    i % 3,
  ].join(',')
})
const header = 'participant_id,score,arm,age,baseline_weight,post_response,site'
const table = parse([header, ...rows, 'secret-96,2000,0,NA,32,1,2', 'secret-97,NA,1,20,45,2,0'])
const cols = profile(table, 'common')
const plan = { outcome: 'c2', exposure: 'c3', adjust: ['c4', 'c5'], investigation: true }
test('a natural question selects an investigation and suggests baseline fields without screening p-values', () => {
  assert.equal(suggestTool(q, []).name, 'Investigate competing explanations')
  assert.equal(tableExecution(q, []).kind, 'multivariable')
  assert.deepEqual(investigationDraft(q, cols), plan)
  assert.deepEqual(
    investigationDraft('Does arm predict score after adjustment for age? Check robustness.', cols),
    { ...plan, adjust: ['c4'] },
  )
  assert.deepEqual(
    investigationDraft(
      'Could age and baseline weight explain the difference in score by arm in my data?',
      cols,
    ),
    plan,
  )
  assert.deepEqual(investigationDraft('Investigate potential confounders in my table.', cols), {
    investigation: true,
    exposure: '',
    outcome: '',
    adjust: [],
  })
  for (const x of [
    'Explain confounding in a cohort',
    'Search for studies on confounders by age',
    'Compare models in Docker on my data',
    'Do not compare adjusted models in this dataset',
    'Is score associated with arm adjusting for age?',
  ])
    assert.equal(multivariableGoal(x), false)
  const unknown = 'Compare adjusted models for score by arm adjusting for age and income.'
  assert.equal(unmatchedAdjustments(unknown, cols, investigationDraft(unknown, cols)), 'income')
  const tooMany = profile(
    parse([
      header + ',sex,bmi,batch',
      ...rows.map((r, i) => r + ',' + [i % 2, i + 1, i % 2].join(',')),
    ]),
    'common',
  )
  assert.deepEqual(investigationDraft(q, tooMany).adjust, [])
})
test('distinguishes direction reversal on common rows from changing the population', () => {
  const { figure: f, report, snapshot } = runRegression(table, plan)
  const c = f.comparison
  assert.equal(f.n, 96)
  assert.equal(c.available, 97)
  assert.deepEqual(
    f.intervals.map((t) => fitSize(f, t.label)),
    [96, 96, 96, 96, 97, 95],
  )
  assert.ok(f.intervals[0].upper < 0 && f.intervals[1].lower > 0 && f.intervals[4].estimate < 0)
  assert.match(snapshot.text, /reversed the estimated direction/)
  assert.match(snapshot.text, /sample alone/)
  assert.match(snapshot.text, /restricting the sample changed the estimate/)
  assert.match(snapshot.text, /Omitting age/)
  assert.equal(c.deltaAic[0], 0)
  assert.ok(c.deltaAic[1] > 0)
  assert.equal(c.candidates[0].omitted.estimate, f.intervals[3].estimate)
  assert.equal(c.candidates[1].omitted.estimate, f.intervals[2].estimate)
  assert.doesNotMatch(
    JSON.stringify({ report, snapshot, script: regressionScript(plan) }),
    /secret-|private.csv|residuals|pairs":|post_response/,
  )
  assert.doesNotMatch(regressionScript(plan), /baseline_weight|arm/)
})
test('up to four named adjustments keep all common-row fits and independent omission checks', () => {
  const p = { ...plan, adjust: [...plan.adjust, 'c6', 'c7'] }
  const { figure: f } = runRegression(table, p)
  assert.equal(f.intervals.length, 8)
  assert.equal(f.comparison.deltaAic.length, 6)
  const clean = parse([header, ...rows])
  for (const [i, c] of f.comparison.candidates.entries()) {
    const reduced = { ...p, adjust: p.adjust.filter((_, j) => j !== i) }
    assert.equal(c.omitted.estimate, runRegression(clean, reduced).figure.intervals[0].estimate)
  }
})
test('binary event reversal preserves AIC, flips correlations and inverts each odds ratio', () => {
  const binary = parse([
    'event,exposure,age',
    ...rows.map((_, i) => [+(i % 7 < 3), i % 2, i % 11].join(',')),
  ])
  const p = { outcome: 'c1', exposure: 'c2', adjust: ['c3'], investigation: true }
  const run = (event) => runRegression(binary, { ...p, event })
  const a = run(0),
    b = run(1)
  assert.match(a.snapshot.text, /non-collapsibility/)
  assert.equal(a.figure.odds.events + b.figure.odds.events, 96)
  assert.ok(
    Math.abs(
      a.figure.comparison.candidates[0].outcomeR + b.figure.comparison.candidates[0].outcomeR,
    ) < 1e-10,
  )
  a.figure.comparison.deltaAic.forEach((v, i) =>
    assert.ok(Math.abs(v - b.figure.comparison.deltaAic[i]) < 1e-8),
  )
  a.figure.intervals.forEach((t, i) =>
    assert.ok(Math.abs(t.lower * b.figure.intervals[i].upper - 1) < 1e-7),
  )
  assert.throws(() => run(undefined), /level counts/)
  assert.throws(() => runRegression(binary, { ...p, event: 1, adjust: [] }), /at least one/)
})
test('reject invalid designs and verify all comparison results before a revision', async () => {
  assert.throws(
    () => runRegression(parse([header, ...rows, rows[0]]), plan),
    /repeated identifiers/,
  )
  assert.throws(
    () =>
      runRegression(
        parse([
          header,
          ...rows.map((r) => r.replace(/,\d+,[^,]+,\d$/, ',' + r.split(',')[3] + ',5,1')),
        ]),
        plan,
      ),
    /dependent/,
  )
  const settings = { kind: 'regression', plan }
  const { snapshot, report, figure } = runRegression(table, plan)
  const run = await makeRecord({ settings, report, input: table.sha256 })
  const saved = { ...snapshot, figure, run }
  const revision = await previewRevision(
    table,
    saved,
    proposeRevision('Refit without age', settings),
  )
  assert.equal(revision.snapshot.figure.n, 97)
  assert.equal(revision.snapshot.run.settings.plan.investigation, true)
  assert.equal(revision.snapshot.figure.comparison.candidates.length, 1)
  assert.equal(
    proposeRevision('Using the same data, compare adjusted models of score by arm.', settings)
      .newStudy,
    true,
  )
  figure.comparison.deltaAic[1] += 1
  await assert.rejects(reproduce(table, saved))
})
