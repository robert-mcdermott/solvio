import { test } from 'node:test'
import assert from 'node:assert/strict'
import { selectedValues, measurementRequest } from '../src/measurementData.ts'
import { chatMenu } from '../src/skillCatalog.ts'
import { workflowFollowup } from '../src/nfcore.ts'

test('measurement extracts just one column and keeps missing positions', () => {
  const table = {
    columns: ['ID', 'Score'],
    rows: ['1.2', 'NA', 'n/a', 'Null', '', '0', '-1e-2'].map((value) => ['private', value]),
  }
  assert.deepEqual(selectedValues(table, 'Score'), [1.2, null, null, null, null, 0, -0.01])
  assert.throws(() => selectedValues(table, 'ID'), /row 1/)
  assert.throws(() => selectedValues(table, 'Unknown'), /Select/)
})
test('a bad measurement is never silently dropped', () => {
  for (const value of ['NA', 'NaN', '2 mg', 'Infinity', '<4', '1,200', '1e-15', '1e13']) {
    assert.throws(() => selectedValues({ columns: ['A'], rows: [['1'], [value]] }, 'A'))
  }
  assert.throws(
    () => selectedValues({ columns: ['A'], rows: Array(2001).fill(['1']) }, 'A'),
    /2,000/,
  )
})
test('project workflows open a review and text never approves a run', () => {
  assert.deepEqual(chatMenu('/work', true, false, true), [])
  assert.equal(chatMenu('/work', true, false, true, false, true, true, true)[0][0], '/workflow')
  assert.equal(measurementRequest('Run my project workflow with a CSV'), true)
  assert.equal(measurementRequest('Find studies that run a project workflow'), false)
  assert.match(workflowFollowup('go ahead', { action: 'measure', runner: {} }), /Approve and run/)
  assert.match(workflowFollowup('run it', { action: 'measure' }), /Refresh review/)
  assert.match(workflowFollowup('start it', { action: 'runMean' }), /Review another run/)
})
