import { execFileSync } from 'node:child_process'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { schema } from '../src/dataPlans.ts'
import { readDataset } from '../src/dataset.ts'
import { draftInput, draftSource, pythonPlan, reviewRecord } from '../src/pythonDraft.ts'
import { hash } from '../src/visits.ts'

const table = await readDataset(
  new File(
    ['unshared,label);print(123),after,other\nA,2,6,401\nB,NA,7,402\nC,5,6,403\nD,1,,404\n'],
    'example.csv',
  ),
)
const fields = schema(table).slice(0, 3)
const pair = { operation: 'paired_change', x: 'c2', y: 'c3', missing: 'common' }
const single = { ...pair, operation: 'bootstrap_mean', y: null }
const source = draftSource(pair.operation)

test('draft planner rejects unselected fields, labels, code and incompatible methods', () => {
  assert.deepEqual(pythonPlan(pair, fields), pair)
  assert.deepEqual(pythonPlan(single, fields), single)
  for (const patch of [
    { x: 'c4' },
    { x: 'c1' },
    { y: 'c2' },
    { y: null },
    { missing: 'guess' },
    { code: 'print(1)' },
    { operation: 'toString' },
    { operation: 'scatter' },
    { operation: 'bootstrap_mean' },
  ])
    assert.throws(() => pythonPlan({ ...pair, ...patch }, fields))
  assert.throws(() => pythonPlan({ ...single, y: undefined }, fields))
})

test('review preserves ordering and missing pairs without leaking other fields or injecting labels', () => {
  const input = draftInput(table, fields, pair)
  assert.equal(input.included, 2)
  assert.equal(input.excluded, 2)
  assert.equal(input.data, '[[2,6],[null,7],[5,6],[1,null]]')
  assert.equal(draftInput(table, fields, single).data, '[[2],[null],[5],[1]]')
  assert.throws(() => draftInput(table, fields, { ...pair, missing: 'blank' }), /row 2/)
  assert.throws(
    () => draftInput({ ...table, rows: table.rows.slice(0, 2) }, fields, pair),
    /complete/,
  )
  assert.throws(
    () => draftInput({ ...table, rows: Array(2001).fill(table.rows[0]) }, fields, pair),
    /complete/,
  )
  assert.ok(!source.includes('print(123)'))
})

test('review record fingerprints the exact bytes and separates edited code from the template', async () => {
  const { data } = draftInput(table, fields, pair)
  const suggestion = {
    plan: single,
    toolId: 'plan_python',
    toolVersion: 1,
    fields,
    provider: 'test',
    model: 'test',
    route: 'test',
    reasoning: 'off',
  }
  const record = JSON.parse(await reviewRecord(table, pair, 'points', source, data, suggestion))
  assert.equal(record.inputSha256, await hash(data))
  assert.equal(record.scriptSha256, await hash(source))
  assert.equal(record.sourceFileSha256, table.sha256)
  assert.equal(record.edited, false)
  assert.equal(record.executed, false)
  assert.deepEqual(record.originalProposal.plan, single)
  assert.equal(record.originalProposal.toolId, 'plan_python')
  assert.equal(record.originalProposal.toolVersion, 1)
  assert.doesNotMatch(JSON.stringify(record), /print\(123\)|example.csv|\[2,6\]/)
  const changed = JSON.parse(await reviewRecord(table, pair, 'points', source + '# edit', data))
  assert.notEqual(changed.scriptSha256, record.scriptSha256)
  assert.equal(changed.edited, true)
  await assert.rejects(reviewRecord({ ...table, sha256: null }, pair, 'points', source, data))
})

// Exercise only fixed templates on synthetic data. Never load a saved or submitted script.
test('Python templates reproduce estimates, intervals and exclusions on known fixtures', () => {
  function run(operation, rows) {
    const output = execFileSync(
      'uv',
      ['run', '--offline', '--no-project', 'python', '-I', '-c', draftSource(operation)],
      { input: JSON.stringify(rows), timeout: 10000 },
    )
    return JSON.parse(output)
  }
  const rows = [[1], [1], [4], [null]]
  assert.deepEqual(run('bootstrap_mean', rows), {
    included: 3,
    excluded: 1,
    estimate: 2,
    interval95: [1, 4],
  })
  assert.deepEqual(run('bootstrap_median', rows), {
    included: 3,
    excluded: 1,
    estimate: 1,
    interval95: [1, 4],
  })
  const pairs = [
    [2, 6],
    [null, 7],
    [5, 6],
    [1, null],
  ]
  const expected = { included: 2, excluded: 2, estimate: 2.5, interval95: [1, 4] }
  assert.deepEqual(run('paired_change', pairs), expected)
  assert.deepEqual(run('paired_change', pairs), expected)
  assert.equal(run('bootstrap_mean', [[4], [4]]).interval95, null)
})
