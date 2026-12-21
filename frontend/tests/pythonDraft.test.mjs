import {
  checkFigure,
  histogramPNG,
  describe as describeRun,
  verifyRun,
  checkSelection,
  selectedFigure,
} from '../src/bootstrap.ts'
import { readFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { schema } from '../src/dataPlans.ts'
import { readDataset } from '../src/dataset.ts'
import { draftInput, draftSource, pythonPlan, reviewRecord } from '../src/pythonDraft.ts'
import { hash } from '../src/visits.ts'

const template = readFileSync(
  new URL('../../deploy/analysis/bootstrap.py', import.meta.url),
  'utf8',
)
const table = await readDataset(
  new File(
    ['unshared,label);print(123),after,other\nA,2,6,401\nB,NA,7,402\nC,5,6,403\nD,1,,404\n'],
    'example.csv',
  ),
)
const fields = schema(table).slice(0, 3)
const pair = { operation: 'paired_change', x: 'c2', y: 'c3', missing: 'common' }
const single = { ...pair, operation: 'bootstrap_mean', y: null }
const source = draftSource(template, pair.operation)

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
    plan: { ...single, figure: 'histogram' },
    toolId: 'plan_python',
    toolVersion: 1,
    fields,
    provider: 'test',
    model: 'test',
    route: 'test',
    reasoning: 'off',
  }
  const record = JSON.parse(
    await reviewRecord(table, pair, 'points', source, data, template, 42, suggestion),
  )
  assert.equal(record.inputSha256, await hash(data))
  assert.equal(record.scriptSha256, await hash(source))
  assert.equal(record.sourceFileSha256, table.sha256)
  assert.equal(record.edited, false)
  assert.equal(record.executed, false)
  assert.deepEqual(record.originalProposal.plan, suggestion.plan)
  assert.ok(!('figure' in record.template))
  assert.equal(record.originalProposal.toolId, 'plan_python')
  assert.equal(record.originalProposal.toolVersion, 1)
  assert.doesNotMatch(JSON.stringify(record), /print\(123\)|example.csv|\[2,6\]/)
  const changed = JSON.parse(
    await reviewRecord(table, pair, 'points', source + '# edit', data, template, 42),
  )
  assert.notEqual(changed.scriptSha256, record.scriptSha256)
  assert.equal(changed.edited, true)
  await assert.rejects(
    reviewRecord({ ...table, sha256: null }, pair, 'points', source, data, template, 42),
  )
})

// Exercise only fixed templates on synthetic data. Never load a saved or submitted script.
test('Python templates reproduce estimates, intervals and exclusions on known fixtures', () => {
  function run(operation, rows) {
    const output = execFileSync(
      'uv',
      ['run', '--offline', '--no-project', 'python', '-I', '-c', draftSource(template, operation)],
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

test('Review has only hashes and settings, replay checks the exact projection and program', async () => {
  const spec = await describeRun(table, pair, 'points', 17, template)
  assert.doesNotMatch(JSON.stringify(spec), /example.csv|unshared|print|\[2,6\]/)
  assert.equal(spec.sha256, await hash('[[2,6],[null,null],[5,6],[null,null]]'))
  assert.equal(spec.selection.included, 2)
  assert.equal(spec.selection.excluded, 2)
  assert.equal(spec.selection.script, await hash(draftSource(template, 'paired_change', 17)))
  assert.throws(() => draftSource(template, 'paired_change', -1))
  assert.throws(() => draftSource(template, 'paired_change', 1.5))
  assert.throws(() => draftSource(template, 'print(1)', 17))
  const output = { included: 2, excluded: 2, estimate: 2.5, interval95: [1, 4] }
  const run = {
    ...spec,
    table: table.sha256,
    profile: { mode: 'bootstrap', bootstrap: await hash(template) },
    output,
    pairs: 2,
    state: 'completed',
  }
  const check = await verifyRun(table, run, template)
  assert.deepEqual(check.values, [
    { row: 1, value: 4 },
    { row: 3, value: 1 },
  ])
  assert.ok(check.source.includes('"paired_change", 17)'))
  for (const patch of [
    { table: 'wrong' },
    { sha256: 'wrong' },
    { selection: { ...spec.selection, seed: 18 } },
    { output: { ...output, estimate: 3 } },
    { output: { ...output, interval95: [4, 1] } },
    { output: { ...output, interval95: [1, NaN] } },
    { output: { ...output, excluded: 0 } },
  ]) {
    await assert.rejects(verifyRun(table, { ...run, ...patch }, template))
  }
  await assert.rejects(verifyRun(table, run, template + '# changed'))
})

test('Optional figures require the same plotting program and a bounded PNG', async () => {
  const source = 'verified histogram'
  const profile = {
    environment: {
      files: { 'histogram.py': await hash(source) },
      wheel: { name: 'seaborn' },
    },
  }
  await checkFigure(profile, source)
  await assert.rejects(checkFigure(profile, source + ' changed'))
  await assert.rejects(checkFigure(profile, ''))
  await assert.rejects(verifyRun(table, { profile, output: {} }, template, source), /histogram/)
  await assert.rejects(
    verifyRun(table, { profile: {}, output: { histogram: 'unexpected' } }, template),
    /histogram/,
  )
  for (const value of ['invalid', btoa('not an image'), 'x'.repeat(180001)]) {
    assert.throws(() => histogramPNG(value))
  }
})

test('The planner requests a capability, never a package source, environment or command', () => {
  const plan = { ...pair, figure: 'histogram' }
  assert.deepEqual(pythonPlan(plan, fields), plan)
  for (const patch of [
    { figure: 'seaborn' },
    { figure: null },
    { package: 'anything' },
    { command: 'install' },
    { image: 'other' },
    { url: 'example.org' },
  ])
    assert.throws(() => pythonPlan({ ...plan, ...patch }, fields))
})

test('Selection preserves missing requests, manual overrides and exact reviewed image IDs', () => {
  const base = { profile: 'base', image: 'base-id', figure: 'none' }
  const plot = { profile: 'fig', image: 'fig-id', figure: 'histogram' }
  const wheel = { name: 'seaborn', version: '1', sha256: 'hash' }
  const request = { package: 'seaborn', version: '1', sha256: 'hash' }
  const current = { ...plot, environment: { wheel } }
  assert.equal(selectedFigure([base, plot]), 'none')
  assert.equal(selectedFigure([base], 'histogram'), 'histogram')
  assert.equal(selectedFigure([base, plot], undefined, { profile: current }), 'histogram')
  assert.equal(selectedFigure([base, plot], 'none', { profile: current }), 'none')
  checkSelection(base, base, request)
  checkSelection(plot, current, request)
  for (const patch of [
    { engine: 'docker' },
    { image: 'other' },
    { profile: 'other' },
    { environment: undefined },
    { environment: { wheel: { ...wheel, sha256: 'wrong' } } },
  ])
    assert.throws(() => checkSelection(plot, { ...current, ...patch }, request))
})
