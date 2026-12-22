import assert from 'node:assert/strict'
import test from 'node:test'
import { suggestions, verifyMatch } from '../src/storedDiscovery.ts'
import { modelPlan } from '../src/storedQuestions.ts'

const col = (name, kind) => ({ name, kind, missing: 0 })
const key = col('subject_id', 'identifier')
const left = { source: 0, sheet: 'Outcomes', rows: 16, columns: [key, col('CRP', 'numeric')] }
const right = {
  source: 1,
  sheet: 'Baseline',
  rows: 16,
  columns: [key, col('arm', 'binary'), col('Age', 'numeric'), col('Body_mass', 'numeric')],
}
const tables = [left, right]
const links = [{ left: 0, right: 1, key: 'subject_id', matched: 16 }]
const plan = (q) => modelPlan(['a.xlsx', 'b.xlsx'], q)
const ask = (q) => suggestions({ tables, links }, plan(q))
const question = 'Is CRP associated with arm across this table and this table? Include a report.'

test('automatic worksheet selection preserves file order and checks row accounting', () => {
  const result = ask(question)
  assert.deepEqual(result.automatic.plan, {
    field: 'CRP',
    method: 'groups',
    predictors: ['arm'],
    sheet: 'Outcomes',
    otherSheet: 'Baseline',
    format: 'xlsx',
    key: 'subject_id',
  })
  const fit = { used: 15, missing: 1, left_only: 0, right_only: 0 }
  verifyMatch(result.automatic, fit)
  assert.throws(() => verifyMatch(result.automatic, { ...fit, used: 14 }))
  assert.throws(() => verifyMatch(result.automatic, { ...fit, left_only: 1 }))
})

test('a named relationship uses types and preserves adjustment requests', () => {
  assert.equal(
    ask('Is arm related to crp in this table and this table?').automatic.plan.field,
    'CRP',
  )
  assert.equal(
    ask('Is age associated with CRP in this table and this table?').automatic.plan.method,
    'correlation',
  )
  const p = ask('Is CRP associated with age adjusting for body mass in this table and this table?')
    .automatic.plan
  assert.equal(p.method, 'regression')
  assert.deepEqual(p.predictors, ['Age', 'Body_mass'])
  assert.equal(ask('Correlate CRP with arm in this table and this table').options.length, 0)
})

test('discovery suggests questions without fitting every combination', () => {
  const result = ask('Analyze this table and this table and prepare a report')
  assert.equal(result.automatic, undefined)
  assert.equal(result.options.length, 3)
  assert.ok(
    result.options.every(
      (o) => o.plan.field === 'CRP' && !o.plan.predictors.includes('subject_id'),
    ),
  )
})

test('partial coverage, competing sheets, unmatched keys and non-unique columns require clarification', () => {
  const request = plan(question)
  const select = (tables, links) => suggestions({ tables, links }, request)
  const partial = select(tables, [{ ...links[0], matched: 12 }])
  assert.equal(partial.automatic, undefined)
  assert.deepEqual(partial.options[0].unmatched, [4, 4])
  const conflict = select(
    [...tables, { ...right, sheet: 'Follow up' }],
    [...links, { ...links[0], right: 2 }],
  )
  assert.equal(conflict.options.length, 2)
  assert.equal(conflict.automatic, undefined)
  assert.equal(select(tables, []).options.length, 0)
  assert.equal(
    select([left, { ...right, columns: [...right.columns, col('crp', 'numeric')] }], links).options
      .length,
    0,
  )
  assert.equal(
    ask('Compare CRP by arm in this table and this table on another_id').options.length,
    0,
  )
})

test('numeric group codes are valid as requested regression predictors but never automatic outcomes', () => {
  const data = {
    tables: [
      left,
      { ...right, columns: [key, col('arm', 'binary_numeric'), col('Age', 'numeric')] },
    ],
    links,
  }
  const result = suggestions(
    data,
    plan('Is CRP associated with arm adjusting for age in this table and this table?'),
  )
  assert.equal(result.automatic.plan.method, 'regression')
  assert.deepEqual(result.automatic.plan.predictors, ['arm', 'Age'])
  assert.equal(suggestions(data, plan(question)).automatic.plan.method, 'groups')
  assert.equal(
    suggestions(data, plan('Regress arm on CRP in this table and this table')).options.length,
    0,
  )
})
