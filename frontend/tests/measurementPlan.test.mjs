import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  measurementIntent,
  measurementPlan,
  pairedExample,
  visitsExample,
  requestedSchedule,
} from '../src/measurementPlan.ts'
import { schema, projection } from '../src/dataPlans.ts'
import { parseTable, sampleTable } from '../src/dataset.ts'
import { studyExample, visitGrid, contrast } from '../src/longitudinal.ts'
import { selectedPairs, pairCounts } from '../src/measurementData.ts'

const paired = parseTable(sampleTable, ',')
const visits = parseTable(studyExample, ',')
const proposal = { operation: 'paired', participant: 'c1', first: 'c2', second: 'c3' }

test('direct project visit requests stay distinct from search and comparison questions', () => {
  assert.equal(measurementIntent(pairedExample), 'paired')
  assert.equal(measurementIntent(visitsExample), 'visits')
  assert.equal(measurementIntent('Can you estimate change from baseline to week 12?'), 'paired')
  for (const question of [
    'Find studies of paired measurements',
    'Compare longitudinal cohorts',
    'Show longitudinal studies of symptoms',
    'Explain how to estimate paired change',
    'Show papers about paired outcomes',
    'Compare verified results',
  ]) {
    assert.equal(measurementIntent(question), undefined)
  }
})

test('the proposed roles resolve to original headers after relabeling or omitting columns', () => {
  const fields = schema(paired).slice(0, 3)
  fields[0].label = 'Participant'
  const payload = projection(
    pairedExample,
    fields,
    { id: 'default', model: 'ergo:cloud', provider: 'ollama' },
    'default',
  )
  assert.deepEqual(Object.keys(payload).sort(), [
    'columns',
    'model',
    'provider',
    'question',
    'reasoning',
    'route',
  ])
  assert.deepEqual(
    payload.columns.map((f) => f.label),
    ['Participant', 'Baseline fatigue', 'Week 8 fatigue'],
  )
  const mapping = measurementPlan(proposal, fields, paired, pairedExample)
  assert.equal(mapping.participant, 'ID')
  assert.equal(
    pairCounts(selectedPairs(paired, mapping.participant, mapping.first, mapping.second)).included,
    13,
  )
  assert.throws(() => measurementPlan(proposal, fields.slice(1), paired, pairedExample))
})

test('a complete explicit visit schedule reproduces the synthetic contrast', () => {
  const mapping = measurementPlan(
    { ...proposal, operation: 'visits' },
    schema(visits),
    visits,
    visitsExample,
  )
  const grid = visitGrid(visits, mapping.participant, mapping.first, {
    ...mapping.schedule,
    endpoint: mapping.second,
  })
  assert.deepEqual(grid.schedule, {
    days: [0, 28, 56, 84],
    tolerance: 3,
    target: 84,
    endpoint: 'Fatigue',
  })
  assert.equal(pairCounts(contrast(grid)).included, 11)
})

test('never guess missing, overlapping or ambiguous study days', () => {
  for (const q of [
    'Use visits 1, 2 and 3',
    visitsExample.replace('±3 days', ''),
    visitsExample.replace('±3', '±14'),
    visitsExample.replace('Compare day 84', 'Compare day 90'),
    visitsExample.replace('0, 28', '0, 56'),
    visitsExample.replace('0, 28', '7, 28'),
    visitsExample.replace('56, 84', '56, 84.5'),
    visitsExample + ' Compare day 56 with baseline.',
    visitsExample + ' Use ±5 days.',
    visitsExample.replace('56, 84', '56, 84 and 100'),
    visitsExample + ' Also check days 0, 15, 45.',
  ])
    assert.equal(requestedSchedule(q), undefined, q)
})

test('ambiguous roles stay blank and unexpected decisions never become workflow inputs', () => {
  const fields = schema(paired)
  const map = (patch) => measurementPlan({ ...proposal, ...patch }, fields, paired, pairedExample)
  assert.equal(map({ second: null }).second, '')
  for (const patch of [
    { approved: true },
    { operation: 'runMean' },
    { operation: 'unclear' },
    { operation: 'unsupported' },
    { second: 'c4' },
    { first: 'c3' },
    { first: 'c3', second: 'c2' },
    { participant: 'c0' },
  ])
    assert.throws(() => map(patch))
  fields[2].label = fields[1].label.toUpperCase()
  assert.equal(map({}).first, '')
  assert.equal(map({}).second, '')
})

test('a model cannot silently choose among multiple numbered follow-ups', () => {
  const table = parseTable('ID,baseline,week_8,week_12\nA,21,19,14\nB,20,15,13\n', ',')
  const map = (question) => measurementPlan(proposal, schema(table), table, question).second
  assert.equal(map('Estimate paired change'), '')
  assert.equal(map('Compare week 12 to baseline'), '')
  assert.equal(map('Compare week 8 and week 12'), '')
  assert.equal(map('Estimate change from baseline at week 8'), 'week_8')
})
