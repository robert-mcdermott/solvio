import { test } from 'node:test'
import assert from 'node:assert/strict'
import { searchResults } from '../src/resultSearch.ts'
import {
  savedResults,
  recallSource,
  plotRequest,
  recoverExample,
  restorePlot,
} from '../src/chartRecall.ts'
import { expressionExample, initialExpression, analyzeExpression } from '../src/expression.ts'
import { expressionSummary } from '../src/resultSummary.ts'
import { readDataset } from '../src/dataset.ts'
import { modelSummary } from '../src/chatFigures.ts'
const table = await readDataset(new File([expressionExample], 'sample.csv'), true)
const report = analyzeExpression(table, initialExpression(table))
const selected = report.genes.find((g) => g.name === 'CDH3')
const snapshot = expressionSummary(report, { alpha: 0.05, minimum: 1 }, selected)
const result = { id: 'r', status: 'complete', plan: { savedAnalysis: true }, attachment: snapshot }
const follow = { id: 'f', status: 'complete', plan: { analysisRef: 'r' } }
const question = 'create a differential expression volcano plot'

test('retrieve the active result after a linked question without asking the model', () => {
  for (const q of [
    question,
    'Show me the volcano plot again',
    'Can you plot it again?',
    'display that chart',
    'show the plot',
  ]) {
    assert.equal(recallSource([result, follow], undefined, q)?.turn.id, 'r')
  }
  assert.equal(recallSource([result, follow], undefined, question, 'missing'), undefined)
  assert.equal(recallSource([result, follow], 'other', question), undefined)
  assert.equal(recallSource([{ ...result, status: 'running' }], undefined, question), undefined)
  assert.equal(
    recallSource(
      [result, { ...follow, plan: {}, question: 'A different task' }],
      undefined,
      'show the plot',
    ),
    undefined,
  )
  assert.equal(recallSource([result], undefined, 'Show survival curves'), undefined)
  for (const q of [
    'Explain the volcano plot',
    'write R code to create a volcano plot',
    'show the plot with a new cutoff',
    'make a new plot',
    'do not show the plot',
  ])
    assert.equal(plotRequest(q), undefined)
})

test('match the legacy summary to bundled data including the selected gene before reconstructing', async () => {
  const recovered = await recoverExample(snapshot)
  assert.equal(recovered.figure.genes.length, 600)
  assert.equal(recovered.figure.genes[recovered.figure.initial].name, 'CDH3')
  assert.equal(recovered.run.input, table.sha256)
  assert.equal(modelSummary(recovered).figure, undefined)
  assert.equal(await recoverExample({ ...snapshot, text: snapshot.text + ' different' }), undefined)
  assert.equal(
    await recoverExample({ ...snapshot, chart: { ...snapshot.chart, synthetic: false } }),
    undefined,
  )
  assert.equal(
    await recoverExample({
      ...snapshot,
      chart: { ...snapshot.chart, rows: snapshot.chart.rows.slice(1) },
    }),
    undefined,
  )
})

test('a stored run requires the original file and matching recalculation to restore its chart', async () => {
  const { run, figure } = await recoverExample(snapshot)
  const summary = { ...snapshot, run }
  const restored = await restorePlot(summary, table)
  assert.deepEqual(restored.figure, figure)
  await assert.rejects(restorePlot(summary, { ...table, sha256: 'bad' }), /original file/)
  await assert.rejects(restorePlot({ ...summary, text: 'modified' }, table), /differs/)
})

const other = {
  ...result,
  id: 'other',
  attachment: { ...snapshot, chart: { ...snapshot.chart, title: 'Correlation' } },
}
test('named recall finds an older chart and offers a choice when the context is ambiguous', () => {
  const second = { ...result, id: 'v2' }
  assert.equal(recallSource([result, other], undefined, question).turn.id, 'r')
  assert.equal(recallSource([result, other], undefined, 'show that plot').turn.id, 'other')
  assert.deepEqual(recallSource([result, second, other], undefined, question).choices, ['r', 'v2'])
  assert.equal(recallSource([result, second, other, follow], undefined, question).turn.id, 'r')
  assert.equal(recallSource([result, second, other], undefined, question, 'v2').turn.id, 'v2')
  assert.deepEqual(recallSource([result, other], undefined, question, 'other').choices, ['r'])
})

test('find a gene beyond the short summary in the correct saved chart without extrapolating', async () => {
  const attachment = await recoverExample(snapshot)
  const complete = { ...result, attachment }
  const index = attachment.figure.genes.findIndex((g) => g.name === 'ESR1')
  assert.ok(index >= 0 && !snapshot.chart.rows.some((r) => r.label === 'ESR1'))
  const q = 'Show ESR1 on the volcano plot'
  const hit = recallSource([complete, other], undefined, q)
  assert.equal(hit.turn.id, 'r')
  assert.equal(hit.index, index)
  assert.deepEqual(recallSource([result], undefined, q), { choices: ['r'], query: 'ESR1' })
  assert.equal(recallSource([complete], undefined, q + ' with a new cutoff'), undefined)
  assert.equal(recallSource([complete], undefined, 'Give me R code to ' + q), undefined)
  const entries = savedResults(
    [complete, { ...complete, id: 'v2', plan: { savedAnalysis: true, replayOf: 'r' } }],
    undefined,
  )
  const [revision, original] = searchResults(entries, ' esr1 ')
  assert.equal(revision.number, 2)
  assert.equal(revision.parent, original.number)
  assert.equal(revision.point.index, index)
  assert.match(revision.point.detail, /adjusted p/)
  assert.equal(searchResults(entries, 'volcano', ['v2'])[0].number, 2)
  assert.equal(searchResults(entries, 'SIM')[0].point, undefined)
  assert.equal(searchResults(entries, 'no_such_gene').length, 0)
})

test('expression estimates use the active contrast and never substitute a different study', async () => {
  const attachment = await recoverExample(snapshot)
  const complete = { ...result, attachment }
  for (const q of [
    'What is the adjusted p-value for gene ESR1?',
    'Show me the log2 fold change for probe ESR1.',
    'What was the raw p value for feature ESR1 in my expression results?',
  ]) {
    const hit = recallSource([complete], undefined, q)
    assert.equal(attachment.figure.genes[hit.index].name, 'ESR1')
    const current = { ...result, id: 'v2' }
    assert.deepEqual(recallSource([complete, current], undefined, q), {
      choices: ['v2'],
      query: 'ESR1',
    })
  }
  for (const q of ['Explain the results for gene ESR1', 'Show results for gene ESR1 in PubMed'])
    assert.equal(recallSource([complete], undefined, q), undefined)
})

test('restrict the result index to completed analyses of this project and searchable summary labels', () => {
  const entries = savedResults(
    [
      result,
      follow,
      { ...result, id: 'private', project_origin: 'p' },
      { ...result, id: 'failed', status: 'failed' },
      { ...result, id: 'copy', plan: { analysisRef: 'r' } },
    ],
    undefined,
  )
  assert.deepEqual(
    entries.map((e) => e.turn.id),
    ['r'],
  )
  assert.equal(searchResults(entries, 'CDH3')[0].point.label, 'CDH3')
  assert.equal(searchResults(entries, 'ESR1').length, 0)
  assert.equal(searchResults(entries, 'synthetic')[0].point, undefined)
})
