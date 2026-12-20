import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compareSavedVersions, savedTableRequest, latestTableWorkflows } from '../src/savedTableRequest.ts'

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

test('inspect saved inputs and compare version history without proposing a new run', () => {
  const question = 'Could you compare the last two versions of my saved workflow “Lipid review”?'
  assert.equal(savedTableRequest(question), 'Lipid review')
  assert.equal(compareSavedVersions(question), true)
  assert.equal(savedTableRequest('Show the steps for our saved table workflow Lipid review'), 'Lipid review')
  assert.equal(savedTableRequest('Compare versions of saved workflow'), '')
  assert.equal(compareSavedVersions('Open my saved workflow Lipid review'), false)
  assert.equal(savedTableRequest('Compare versions of my Nextflow pipeline'), undefined)
})
