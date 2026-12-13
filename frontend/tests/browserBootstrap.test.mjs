import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { checkedPayload } from '../browser-python/contract.mjs'
import { runBrowser, reviewBrowser } from '../src/browserBootstrap.ts'
import { pairedRows } from '../src/bootstrap.ts'
import { sampleTable, readDataset } from '../src/dataset.ts'

const table = await readDataset(
  new File(['label,before,after\nprivate,1,3\nmissing,927,NA\nother,2,6\n'], 'private.csv'),
)
const template = readFileSync(
  new URL('../../deploy/analysis/bootstrap.py', import.meta.url),
  'utf8',
)
const plan = { operation: 'paired_change', missing: 'common', x: 'c2', y: 'c3' }
const runtime = { digest: 'a'.repeat(64), version: '314.0.8', python: '3.14.2', bytes: 123 }
const args = {
  table,
  plan,
  unit: 'points',
  seed: 42,
  template,
  runtime,
  progress: () => {},
  signal: new AbortController().signal,
}
const review = await reviewBrowser(table, plan, args.unit, args.seed, template, runtime)
const request = { ...args, review }
const ready = { version: runtime.version, python: '3.14.2', bootstrap: review.bootstrap }
const output = { included: 2, excluded: 1, estimate: 3, interval95: [2, 4] }
const payload = { data: '[[1,3],[null,null],[2,6]]', operation: 'paired_change', seed: 42 }

function fake(message = ready, response = output) {
  const sent = []
  const worker = {
    terminated: false,
    sent,
    terminate() {
      this.terminated = true
    },
    postMessage(data) {
      sent.push(data)
      queueMicrotask(() => this.onmessage({ data: { output: JSON.stringify(response) } }))
    },
    create(url) {
      assert.equal(url, '/assets/python-' + runtime.digest + '/worker.mjs')
      queueMicrotask(() => worker.onmessage({ data: message }))
      return worker
    },
  }
  return worker
}

test('Browser run discloses only complete numeric pairs, method and seed to a fresh worker', async () => {
  const worker = fake()
  const result = await runBrowser(request, worker.create)
  assert.deepEqual(worker.sent, [payload])
  assert.equal(worker.terminated, true)
  assert.deepEqual(result.run.output, output)
  assert.equal(result.run.profile.engine, 'pyodide')
  assert.equal(result.run.profile.profile, runtime.digest)
  assert.equal(result.run.expires, null)
  assert.equal(result.data, payload.data)
  assert.ok(!JSON.stringify(result.run).includes('private'))
})

test('Any changed analysis must be reviewed again before loading Python', async () => {
  for (const changes of [
    { unit: 'other' },
    { seed: 22 },
    { template: template + '\n' },
    { plan: { ...plan, x: 'c3', y: 'c2' } },
    { table: { ...table, rows: [['private', '99', '3'], ...table.rows.slice(1)] } },
    { runtime: { ...runtime, digest: 'b'.repeat(64) } },
    { runtime: { ...runtime, version: 'other' } },
  ])
    await assert.rejects(
      runBrowser({ ...request, ...changes }, () => assert.fail('worker started')),
      /changed/,
    )
})

test('A stale interpreter or script receives no measurements', async () => {
  for (const changes of [
    { version: 'old' },
    { bootstrap: 'changed' },
    { python: null },
    { python: '3.13.0' },
  ]) {
    const worker = fake({ ...ready, ...changes })
    await assert.rejects(runBrowser(request, worker.create), /could not start/)
    assert.equal(worker.terminated, true)
    assert.deepEqual(worker.sent, [])
  }
})

test('Malformed or inconsistent results are discarded', async () => {
  for (const changes of [
    { estimate: 15 },
    { included: 55 },
    { extra: 'field' },
    { interval95: [4, 2] },
  ]) {
    const worker = fake(ready, { ...output, ...changes })
    await assert.rejects(runBrowser(request, worker.create))
    assert.equal(worker.terminated, true)
  }
})

test('Canceling while loading stops the worker before sending any values', async () => {
  const controller = new AbortController()
  const worker = fake()
  const result = runBrowser({ ...request, signal: controller.signal }, (url) => {
    queueMicrotask(() => controller.abort())
    return worker.create(url)
  })
  await assert.rejects(result, { name: 'AbortError' })
  assert.equal(worker.terminated, true)
  assert.deepEqual(worker.sent, [])
})

test('Worker refuses free-form code, incomplete pairs, excessive inputs and invalid methods', () => {
  assert.deepEqual(JSON.parse(checkedPayload(payload)), [
    JSON.parse(payload.data),
    payload.operation,
    42,
  ])
  for (const changes of [
    { source: 'print(1)' },
    { seed: -1 },
    { operation: 'other' },
    { data: '[[1,null],[2,3],[1,2]]' },
    { data: '[[1,2]]' },
    { data: '[[1,true],[1,2]]' },
    { data: '[[1,2],[1,1e101]]' },
    { data: JSON.stringify(Array(2001).fill([1, 2])) },
    { data: JSON.stringify(Array(10001).fill([null, null])) },
    { data: ' '.repeat(240001) },
  ])
    assert.throws(() => checkedPayload({ ...payload, ...changes }))
})

test('Deadline terminates a stalled worker and cannot invoke a server fallback', async (t) => {
  const worker = fake()
  t.mock.method(globalThis, 'setTimeout', (expire, ms) => {
    assert.equal(ms, 30000)
    queueMicrotask(expire)
    return 1
  })
  t.mock.method(globalThis, 'clearTimeout', () => {})
  await assert.rejects(
    runBrowser(request, () => worker),
    /30 seconds/,
  )
  assert.equal(worker.terminated, true)
  assert.deepEqual(worker.sent, [])
})

test('oncology example links complete observations to the correct paired changes in file order', async () => {
  const data = await readDataset(new File([sampleTable], 'synthetic.csv'))
  const rows = data.rows.map(([, a, b]) =>
    a && b && b !== 'NA' ? [Number(a), Number(b)] : [null, null],
  )
  const values = rows.flatMap(([a, b], index) =>
    a === null ? [] : [{ row: index + 1, value: b - a }],
  )
  const input = { data: JSON.stringify(rows), values }
  const pairs = pairedRows(input)
  assert.deepEqual(
    pairs.map((p) => p.row),
    [1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16],
  )
  assert.deepEqual(pairs[0], { row: 1, before: 62, after: 46, change: -16 })
  assert.equal(pairs.filter((p) => p.change < 0).length, 9)
  assert.equal(pairs.filter((p) => p.change > 0).length, 3)
  assert.equal(
    pairs.reduce((total, p) => total + p.change, 0),
    -103,
  )
  assert.throws(() => pairedRows({ ...input, values: [{ row: 5, value: 0 }] }))
  assert.throws(() => pairedRows({ ...input, values: [{ row: 1, value: 16 }] }))
})
