import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { runWorkflow, startWorkflow } from '../src/tableWorkflow.ts'
import { matchHeaders, remapWorkflow } from '../src/workflowHistory.ts'
import { jsonFingerprint } from '../src/chatReplay.ts'
import { tableManifest, readManifest, checkManifest } from '../src/tableManifest.ts'

const engine = 'a'.repeat(64)
const file = (data) => new File([JSON.stringify(data)], 'manifest.json')
const read = (text) => readDataset(new File([text], 'site-private.csv'))
const sample = await read(sampleTable)
const plan = startWorkflow(true).plan
const build = (table, settings, parent) =>
  tableManifest(table, settings, runWorkflow(table, settings), engine, parent)
const source = await build(sample, plan)

test('a manifest records only selected columns, plans, counts and fingerprints', async () => {
  const parsed = await readManifest(file(source), engine)
  assert.deepEqual(parsed, source)
  assert.deepEqual(
    parsed.reports.map((r) => [r.observed, r.missing]),
    [
      [14, 2],
      [14, 2],
      [13, 3],
    ],
  )
  assert.equal(new Set(parsed.reports.map((r) => r.output)).size, 3)
  assert.deepEqual(parsed.labels, { c2: 'Baseline fatigue', c3: 'Week 8 fatigue', c4: 'Site' })
  assert.doesNotMatch(
    JSON.stringify(source),
    /site-private|North|South|question|points|distribution|"ID"|"c1"|mean|median/,
  )
  assert.equal(parsed.parent, null)
  await assert.rejects(build({ ...sample, sha256: null }, plan), /HTTPS/)
})

test('exact replay checks every step independently of the selected chart and JSON key order', async () => {
  const parsed = await readManifest(
    file(Object.fromEntries(Object.entries(source).reverse())),
    engine,
  )
  const mapped = remapWorkflow(parsed, sample, matchHeaders(parsed, sample))
  const current = await build(sample, { ...mapped, focus: 0 }, parsed.checksum)
  assert.doesNotThrow(() => checkManifest(parsed, current))
  assert.equal(current.parent, parsed.checksum)
  assert.notEqual(current.checksum, parsed.checksum)
  assert.throws(
    () => remapWorkflow(source, sample, { ...matchHeaders(parsed, sample), c2: 'c3', c3: 'c2' }),
    /original column/,
  )
  for (const patch of [
    { output: '0'.repeat(64) },
    { observed: 13, missing: 3 },
    { method: 'solvio-grouped-2' },
  ]) {
    const other = structuredClone(source)
    Object.assign(other.reports[1], patch)
    const { checksum, ...body } = other
    other.checksum = await jsonFingerprint(body)
    const imported = await readManifest(file(other), engine)
    assert.throws(() => checkManifest(imported, current), /Step 2/)
  }
})

test('new datasets require compatible columns and keep the original calculation versions', async () => {
  const table = await read('Score,Site,Baseline fatigue\nNA,A,5\n3,A,5\n1,B,6\n')
  const mapping = matchHeaders(source, table)
  assert.equal(mapping.c3, '')
  assert.throws(() => remapWorkflow(source, table, mapping), /every saved field/)
  assert.throws(() => remapWorkflow(source, table, { ...mapping, c3: 'c2' }), /distinct/)
  const next = remapWorkflow(source, table, { ...mapping, c3: 'c1' })
  const rerun = await build(table, next, source.checksum)
  assert.doesNotThrow(() => checkManifest(source, rerun))
  assert.equal(rerun.reports[2].observed, 2)
  assert.equal(rerun.labels.c1, 'Score')
  assert.deepEqual(await readManifest(file(rerun), engine), rerun)
  rerun.reports[2].method = 'solvio-correlation-2'
  assert.throws(() => checkManifest(source, rerun), /Step 3/)
})

test('category and follow-up steps preserve units and baseline coverage', async () => {
  const base = plan.steps[0]
  const custom = {
    focus: 1,
    steps: [
      { ...base, operation: 'counts', x: 'c4' },
      { ...base, operation: 'followup', x: 'c2', y: 'c3', unit: 'points' },
    ],
  }
  const saved = await build(sample, custom)
  assert.equal(saved.reports[1].observed, 15)
  const parsed = await readManifest(file(saved), engine)
  assert.deepEqual(parsed.plan, custom)
  checkManifest(parsed, await build(sample, custom))
  const changed = structuredClone(custom)
  changed.steps[1].unit = 'mg'
  const other = await build(sample, changed)
  assert.throws(() => checkManifest(saved, other), /Step 2/)
})

test('reject changed settings, source versions, missing fingerprints and malformed files', async () => {
  await assert.rejects(readManifest(file(source), 'b'.repeat(64)), /software has changed/)
  await assert.rejects(readManifest(file({ ...source, rows: 17 }), engine), /Invalid/)
  const edit = structuredClone(source)
  edit.plan.steps[0].unit = 'mg'
  await assert.rejects(readManifest(file(edit), engine), /checksum differs/)
  await assert.rejects(readManifest(new File([' '.repeat(32769)], 'a'), engine), /32 KiB/)
  await assert.rejects(readManifest(new File([new Uint8Array([255])], 'a'), engine), /UTF-8/)
  for (const bad of [
    null,
    [],
    { ...source, input: null },
    { ...source, parent: 'oops' },
    { ...source, plan: null },
    { ...source, engine: 'foo' },
    { ...source, reports: [null, null, null] },
    { ...source, labels: { ...source.labels, c1: 'unused' } },
    { ...source, extra: 'unexpected' },
    { ...source, plan: { ...plan, focus: -1 } },
  ]) {
    await assert.rejects(readManifest(file(bad), engine), /Invalid/)
  }
})

test('a fresh checksum cannot authorize unknown fields, methods or inconsistent steps', async () => {
  for (const patch of [
    { code: 'print(1)' },
    { operation: 'custom' },
    { operation: 'constructor' },
    { x: 'c101' },
    { missing: 'blank' },
    { unit: 'x'.repeat(41) },
    { y: 'c4' },
    { yUnit: 'kg' },
  ]) {
    const { checksum, ...body } = structuredClone(source)
    Object.assign(body.plan.steps[0], patch)
    await assert.rejects(
      readManifest(file({ ...body, checksum: await jsonFingerprint(body) }), engine),
      /Invalid/,
    )
  }
})
