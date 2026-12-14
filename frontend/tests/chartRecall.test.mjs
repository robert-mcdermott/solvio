import { test } from 'node:test'
import assert from 'node:assert/strict'
import { recallSource, plotRequest, recoverExample, restorePlot } from '../src/chartRecall.ts'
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
