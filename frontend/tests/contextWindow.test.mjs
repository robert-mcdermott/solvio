import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compactDraft, estimateInput, historyFor, tokenEstimate } from '../src/contextWindow.ts'
import {
  tableSummary,
  expressionSummary,
  forestSummary,
  survivalSummary,
  snapshot,
  isSample,
} from '../src/resultSummary.ts'
import { parseTable, sampleTable } from '../src/dataset.ts'
import { correlate } from '../src/correlation.ts'
import { initialExpression, analyzeExpression, expressionExample } from '../src/expression.ts'
import { initialSurvival, survivalExample, survivalReport } from '../src/survival.ts'
import { initialPlan, reviewStudies, exampleStudies, reportFor } from '../src/forest.ts'

const model = { id: 'research', version: 'key' }
const turn = (id, fields = {}) => ({
  id: String(id),
  route: model.id,
  contextVersion: model.version,
  status: 'complete',
  plan: {},
  tools: [],
  sources: [],
  mode: 'chat',
  question: 'Endpoint ' + id,
  answer: 'Check [1] the units',
  ...fields,
})
const history = (...t) => historyFor(t, undefined, model)
test('rolling history and compact excerpts have separate limits and skip non-dialogue entries', () => {
  const turns = Array.from({ length: 23 }, (_, i) =>
    turn(i, { answer: 'Check [1] ' + 'μ'.repeat(5000), attachment: { text: 'no raw rows' } }),
  )
  const h = history(
    ...turns,
    turn(23, { plan: { savedAnalysis: true } }),
    turn(24, { plan: { reviewOf: 1 } }),
    turn(25, { status: 'running' }),
  )
  assert.equal(h.total, 23)
  assert.equal(h.recent.length, 5)
  assert.equal(h.basis.length, 20)
  const draft = compactDraft(h)
  assert.ok(draft.length <= 4000)
  assert.match(draft, /T1 · Endpoint 3/)
  assert.match(draft, /T20 · Endpoint 22/)
  assert.doesNotMatch(draft, /raw rows|\[1\]/)
  assert.equal(tokenEstimate('μμβ'), 2)
  assert.ok(estimateInput(300, 'ask', null, h).prior > 0)
  assert.equal(estimateInput(300, 'ask', null, h, { fresh: true }).prior, 0)
})
test('brief boundaries reject project selections, changed routes, plots and web context', () => {
  for (const props of [
    { route: 'other' },
    { contextVersion: 'old' },
    { project_origin: 'p' },
    { project_context: { notes: 'private' } },
    { mode: 'collection' },
    { tools: ['Web search'] },
    { sources: [{ kind: 'Web search' }] },
    { plan: { scatter: true } },
  ]) {
    const h = history(turn(1), turn(2, props), turn(3))
    assert.deepEqual(
      h.basis.map((t) => t.id),
      ['3'],
    )
  }
  const t = turn(1, { plan: { brief: { text: 'Check denominator' } } })
  const h = history(turn(0), t, turn(2, { plan: { briefRef: '1' } }))
  assert.equal(h.active, t)
  assert.match(compactDraft(h), /Check denominator/)
  assert.equal(h.recent.length, 2)
  assert.equal(history(t, turn(3, { plan: { fresh: true } })).active, undefined)
})
const table = (text) => ({
  ...parseTable(text, ','),
  name: 'private-file.csv',
  sha256: 'dont-include',
})
test('snapshots reject invalid estimates, bound rows and omit original data', () => {
  const rows = Array.from({ length: 10 }, (_, i) => ({ label: 'G' + i, value: i }))
  const s = snapshot('Outcome', 'Units', rows, [], false)
  assert.equal(s.chart.rows.length, 8)
  assert.match(s.text, /first 8 of 10/)
  assert.throws(() => snapshot('A', 'B', [{ label: 'C', value: Infinity }], [], false))
  assert.throws(() => snapshot('A', 'B', rows, ['x'.repeat(4000)], false))
  const t = table(sampleTable)
  assert.equal(isSample(t), true)
  t.rows[0][0] = 'confidential-subject'
  t.name = 'synthetic-patients.csv'
  assert.equal(isSample(t), false)
  const saved = tableSummary(correlate(t, 1, 2, 'common', '', 'points'), false)
  assert.match(saved.text, /13 observed · 3 missing/)
  assert.equal(saved.chart.rows.length, 2)
  assert.doesNotMatch(JSON.stringify(saved), /subject|patients|dont-include/)
})
test('gene focus, adjusted counts and direction survive without sample columns', () => {
  const t = table(expressionExample)
  const report = analyzeExpression(t, initialExpression(t))
  const result = expressionSummary(report, { alpha: 0.05, minimum: 1 }, report.genes[10])
  assert.equal(result.chart.rows[0].label, report.genes[10].name)
  assert.match(result.text, /38 higher · 39 lower · 523 other/)
  assert.match(result.text, /Basal-like vs Luminal/)
  assert.ok(result.chart.synthetic)
  assert.ok(!result.text.includes(t.columns[1]))
})
test('survival and forest snapshots retain time and intervals without source records', () => {
  const t = table(survivalExample)
  const report = survivalReport(t, initialSurvival(t))
  const survival = survivalSummary(report, 3)
  assert.match(survival.text, /95% CI/)
  assert.match(survival.chart.axis, /at 3/)
  const studies = table(exampleStudies)
  const forest = forestSummary(
    reportFor(reviewStudies(studies, initialPlan(studies, true), true), []),
  )
  assert.match(forest.text, /no pooling/)
  for (const result of [survival, forest])
    assert.doesNotMatch(JSON.stringify(result), /private-file|dont-include/)
})

test('recovered answers stay with the selected figure and out of compact briefs', () => {
  const ref = { artifact: 'result', manifest: 'original' }
  const rows = [
    turn(1),
    turn(2, { plan: { savedAnalysis: true, recoveredRef: ref } }),
    turn(3, { plan: { analysisRef: '2', recoveredRef: ref } }),
  ]
  const linked = historyFor(rows, undefined, model, ref)
  assert.deepEqual(linked.recent, [rows[2]])
  assert.deepEqual(linked.basis, [])
  assert.deepEqual(history(...rows).recent, [])
  assert.deepEqual(history(...rows).basis, [])
  assert.deepEqual(historyFor(rows, undefined, model, { ...ref, manifest: 'changed' }).recent, [])
})

test('project comparisons keep follow-up history within one selection, including index zero', () => {
  const ref = { kind: 'expression', artifact: 'comparison', manifest: 'signed' }
  const replies = [1, 0, 0].map((analysisFocus, i) =>
    turn(i, { project_origin: 'study', plan: { recoveredRef: ref, analysisFocus } }),
  )
  const selected = historyFor(replies, 'study', model, ref, 0)
  assert.deepEqual(selected.recent, [replies[2], replies[1]])
  assert.deepEqual(selected.basis, [])
  assert.deepEqual(historyFor(replies, 'study', model, ref).recent, [])
  assert.deepEqual(historyFor(replies, 'study', model, ref, 1).recent, [])
  assert.deepEqual(historyFor(replies, 'other', model, ref, 0).recent, [])
})
