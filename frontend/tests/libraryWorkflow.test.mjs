import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { runLibrarySteps } from '../src/libraryWorkflow.ts'
import { replayCalculation } from '../src/chatReplay.ts'

const csv = 'arm,CRP,age\nA,1,21\nA,3,34\nA,2,35\nB,4,NA\nB,5,31\nB,3,44'
const table = { ...parseTable(csv, ','), sha256: 'a'.repeat(64) }
const next = {
  ...parseTable('age,arm,CRP\n12,A,1\n13,A,2\n18,A,3\n25,B,1\n27,B,3\n31,B,7', ','),
  sha256: 'b'.repeat(64),
}
const query = 'Summarize CRP, compare CRP by arm, then plot CRP versus age in this table.'
const repeat = 'Repeat this workflow on this table.'
const pin = { id: 'original', format: 'csv', number: 1 }
test('composed chat results report shared denominators and reproduce against reordered files', async () => {
  const saved = await runLibrarySteps(table, query)
  saved.run.files = [pin]
  assert.equal(saved.figure.kind, 'scatter')
  assert.equal(saved.figure.pairs.length, 5)
  assert.match(saved.text, /5 shared across all steps/)
  assert.match(saved.text, /Steps use different rows/)
  await replayCalculation(table, saved)
  const result = await runLibrarySteps(next, repeat, { table, saved })
  assert.equal(result.figure.pairs.length, 6)
  assert.equal(result.run.input, next.sha256)
  assert.deepEqual(
    result.run.settings.plan.steps.map((s) => s.x),
    ['c3', 'c3', 'c1'],
  )
  assert.match(result.text, /All steps use the same observed rows/)
  await replayCalculation(next, result)
  const changed = { ...next, columns: ['age', 'arm', 'other'] }
  await assert.rejects(runLibrarySteps(changed, repeat, { table, saved }), /header/)
  await assert.rejects(
    runLibrarySteps(next, repeat, { table, saved: { ...saved, text: 'changed' } }),
    /differs/,
  )
})
test('unmatched steps, filters, identifiers and ambiguous inputs stop the entire workflow', async () => {
  for (const bad of [
    'compare CRP by sex',
    'plot CRP versus age for women',
    'summarize age where age > 30',
    'count patient ID',
    'plot age versus CRP and plot CRP versus age',
    'summarize CRP',
  ]) {
    await assert.rejects(runLibrarySteps(table, 'Summarize CRP, then ' + bad + ' in this table'))
  }
  await assert.rejects(runLibrarySteps(table, repeat))
  const grouped = await runLibrarySteps(table, 'Using this table, count arm and compare CRP by arm')
  assert.equal(grouped.figure.kind, 'grouped')
})
