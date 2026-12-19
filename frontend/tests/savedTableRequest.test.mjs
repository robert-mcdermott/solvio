import { test } from 'node:test'
import assert from 'node:assert/strict'
import { savedTableRequest, latestTableWorkflows } from '../src/savedTableRequest.ts'

test('identify saved workflow requests without taking over new analyses or pipeline launches', () => {
  for (const q of [
    'Can you apply my saved workflow "Lipid review" to another table?',
    'Please run the saved table workflow called Lipid review with my CSV',
    'Reuse saved workflow Lipid review on a new cohort.',
    'Open our saved workflow “Lipid review”',
  ])
    assert.equal(savedTableRequest(q), 'Lipid review')
  assert.equal(savedTableRequest('List saved table workflows in this project'), '')
  assert.equal(savedTableRequest('Reuse the saved workflow with another cohort'), '')
  for (const q of [
    'Explain my saved workflow',
    'Run a Nextflow pipeline',
    'Create a workflow',
    'Summarize age and count arm in my CSV',
  ])
    assert.equal(savedTableRequest(q), undefined)
})

test('latest workflow selection keeps namesakes distinct and excludes other artifacts', () => {
  const items = [
    { series: 'a', title: 'BMI', operation: 'workflow', version: 1 },
    { series: 'b', title: 'BMI', operation: 'workflow', version: 3 },
    { series: 'a', title: 'BMI', operation: 'workflow', version: 2 },
    { series: 'b', title: 'BMI', operation: 'workflow', version: 1 },
    { series: 'c', title: 'BMI', operation: 'nf-mean', version: 1 },
  ]
  assert.deepEqual(latestTableWorkflows(items), [items[2], items[1]])
})
