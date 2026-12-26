import { test } from 'node:test'
import assert from 'node:assert/strict'
import { libraryIntent, matchesMetadata, exactColumns } from '../src/libraryDiscovery.ts'
import { referenceChoices } from '../src/fileReferences.ts'

const study = {
  name: 'panel.csv',
  mention: '@lab/panel.csv',
  description: 'Baseline cohort',
  columns: ['id', 'treatment_arm', 'CRP', 'stage'],
}
test('natural discovery combines field names and notes without guessing short words', () => {
  for (const q of [
    'What datasets do we have?',
    'Which datasets contain CRP and treatment arm?',
    'What data do I have with CRP?',
    'Show my recent CSV files',
    'Which ones also have CRP?',
    'Search my library for baseline CRP',
    'What datasets are in this project?',
  ]) {
    const goal = libraryIntent(q, true)
    assert.equal(goal?.kind, 'search', q)
    assert.ok(matchesMetadata(study, goal.query, true), q)
  }
  assert.ok(!matchesMetadata(study, 'age', true))
  assert.ok(!matchesMetadata(study, 'CRP bilirubin', true))
  assert.ok(matchesMetadata({ ...study, name: 'visits.xlsx' }, 'Excel', true))
  assert.deepEqual(referenceChoices([study], '@crp'), [study])
  assert.ok(!exactColumns(study, ['arm', 'CRP']))
  assert.ok(exactColumns(study, ['treatment_arm', 'crp']))
})
test('only explicitly requested data plots or current matches can resolve implicitly', () => {
  assert.deepEqual(libraryIntent('Using my data, plot CRP by arm'), {
    kind: 'plot',
    columns: ['CRP', 'arm'],
    goal: 'Plot CRP by arm in ',
  })
  assert.equal(libraryIntent('Plot CRP by arm using the second file', true).index, 1)
  for (const q of [
    'Plot CRP by arm',
    'Plot CRP by arm using that file',
    'Search PubMed for CRP',
    'Which public datasets contain CRP?',
    'What data support this finding?',
    'Find datasets online about asthma',
    'Do not delete @lab/panel.csv',
    'Remove the column age from @lab/panel.csv',
    'Plot CRP in @lab/panel.csv',
  ])
    assert.equal(libraryIntent(q), undefined, q)
})
test('management keeps named targets separate from analysis', () => {
  for (const [q, kind] of [
    ['Upload files', 'upload'],
    ['Describe it as intake visits', 'describe'],
    ['Show versions of @lab/panel.csv', 'versions'],
    ['Download @lab/panel.csv#v2', 'download'],
    ['Rename @lab/panel.csv to test.csv', 'rename'],
    ['Delete the second file', 'delete'],
    ['What columns are in @lab/panel.csv?', 'details'],
  ])
    assert.equal(libraryIntent(q, true)?.kind, kind, q)
})
