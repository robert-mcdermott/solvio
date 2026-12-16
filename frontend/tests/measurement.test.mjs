import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  selectedPairs,
  pairCounts,
  selectedValues,
  measurementRequest,
} from '../src/measurementData.ts'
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

test('paired workflow keeps zeros, drops partial values and separates missing visits', () => {
  const table = {
    columns: ['Key', 'Initial', 'Final'],
    rows: [
      ['p1', '0', '5'],
      ['p2', 'NA', '9'],
      ['p3', '6', ''],
      ['p4', 'null', 'N/A'],
      ['p5', '7', '0'],
    ],
  }
  const pairs = selectedPairs(table, 'Key', 'Initial', 'Final')
  assert.deepEqual(pairs, [[0, 5], 'missingBaseline', 'missingFollowup', 'missingBoth', [7, 0]])
  assert.deepEqual(pairCounts(pairs), {
    included: 2,
    missingBaseline: 1,
    missingFollowup: 1,
    missingBoth: 1,
  })
  assert.deepEqual(selectedPairs(table, 'Key', 'Final', 'Initial')[0], [5, 0])
  assert.throws(() => selectedPairs(table, 'Initial', 'Initial', 'Final'), /distinct/)
  assert.throws(() => selectedPairs(table, 'Key', 'Final', 'Final'), /distinct/)
  table.rows[1][0] = ' p1 '
  assert.throws(() => selectedPairs(table, 'Key', 'Initial', 'Final'), /Repeated/)
  table.rows[1][0] = 'NA'
  assert.throws(() => selectedPairs(table, 'Key', 'Initial', 'Final'), /Missing participant/)
  table.rows[1] = ['p2', '', 'invalid']
  assert.throws(() => selectedPairs(table, 'Key', 'Initial', 'Final'), /row 2/)
  table.rows[1] = ['p2', '1e12', '-1e12']
  assert.throws(() => selectedPairs(table, 'Key', 'Initial', 'Final'), /range/)
})
test('paired analysis requests open a workflow without intercepting literature questions', () => {
  assert.equal(measurementRequest('Run a paired change workflow'), true)
  assert.equal(measurementRequest('Analyze paired outcomes'), true)
  assert.equal(measurementRequest('Find studies of paired outcomes'), false)
})
