import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import {
  calculate,
  checkPlan,
  coverage,
  localPlan,
  modelPlan,
  projection,
  schema,
} from '../src/dataPlans.ts'

const data = await readDataset(new File([sampleTable], 'private-name.csv'))
const fields = schema(data)
const scatter = { operation: 'scatter', x: 'c2', y: 'c3', missing: 'common' }
const plan = { ...scatter, unit: '', yUnit: '' }

test('chat reviews axis order and complete cases before running a scatter plot', () => {
  for (const question of [
    'Plot Survey score versus Follow-up (months). Treat NA as missing.',
    'Plot scores against follow-up, omit N/A',
    'Plot follow-up and score. Ignore null',
  ]) {
    const draft = localPlan(question, fields)
    assert.deepEqual(draft, { plan, notice: '' })
    assert.equal(checkPlan(data, draft.plan), '')
    assert.equal(coverage(data, draft.plan), '13 of 16 complete pairs')
    assert.equal(calculate(data, draft.plan).report.observed, 13)
  }
})

test('group comparison follow-up reuses the outcome and unit, preserving the first plan', () => {
  const previous = Object.freeze({ ...plan, unit: 'months', yUnit: 'points' })
  for (const q of ['Compare by Group', 'Compare Survey score by Group']) {
    const { plan: next } = localPlan(q, fields, previous)
    assert.deepEqual(next, {
      operation: 'groups',
      x: 'c3',
      y: 'c4',
      missing: 'common',
      unit: 'points',
      yUnit: '',
    })
    assert.equal(checkPlan(data, next), '')
    assert.equal(calculate(data, next).series.length, 2)
  }
  assert.equal(
    localPlan('Plot the same correlation with blanks only', fields, previous).plan.missing,
    'blank',
  )
})

test('numeric and categorical summaries use different calculations', () => {
  const summary = localPlan('Summarize survey score, NA is missing', fields).plan
  assert.equal(coverage(data, summary), '14 of 16 observed rows')
  assert.equal(calculate(data, summary).report.method, 'numeric')
  const counts = localPlan('Count categories in Group', fields).plan
  assert.equal(counts.x, 'c4')
  assert.deepEqual(
    calculate(data, counts).groups.map((g) => g.rows.length),
    [8, 8],
  )
})

test('unrecognized, unsupported or ambiguous questions require column review', () => {
  for (const q of [
    'Run regression on score',
    'Summarize follow-up where score > 60',
    'Summarize a new measurement',
    'Compare height by Group',
    'Scatter score vs follow-up by Group',
    'Tell me what to do',
    'Summarize score and visit',
  ]) {
    const draft = localPlan(q, fields, plan)
    assert.ok(draft.notice, q)
    assert.ok(checkPlan(data, draft.plan), q)
  }
})

test('local validation uses the actual data under the selected missing rule', () => {
  assert.match(checkPlan(data, { ...plan, missing: 'blank' }), /Survey score in data row 5/)
  assert.match(checkPlan(data, { ...plan, y: 'c2' }), /different/)
  assert.match(checkPlan(data, { ...plan, y: 'z2' }), /required columns/)
  assert.match(checkPlan(data, { ...plan, operation: 'groups', y: 'c1' }), /2 to 12/)
  assert.throws(() => calculate(data, { ...plan, operation: 'custom' }))
})

test('only approved fields and route information cross the model request boundary', () => {
  const model = { id: 'default', provider: 'ollama', model: 'ergo:cloud', extra: 'redact' }
  const chosen = [{ ...fields[1], label: 'Time', examples: ['secret'], ...data }]
  const question = 'Summarize time'
  assert.deepEqual(projection(question, chosen, model, 'off'), {
    question,
    columns: [{ id: 'c2', label: 'Time', kind: 'number' }],
    route: 'default',
    provider: 'ollama',
    model: 'ergo:cloud',
    reasoning: 'off',
  })
})

test('the browser independently rejects extra instructions, bad types and excluded columns', () => {
  assert.deepEqual(modelPlan(scatter, fields), plan)
  assert.throws(() => modelPlan(scatter, fields.slice(2)))
  for (const patch of [
    { x: 'c9' },
    { y: 'c2' },
    { x: 'c4' },
    { y: null },
    { operation: 'constructor' },
    { operation: ['scatter'] },
    { operation: 'summary' },
    { code: 'run me' },
    { missing: 'guess' },
  ]) {
    assert.throws(() => modelPlan({ ...scatter, ...patch }, fields))
  }
})
