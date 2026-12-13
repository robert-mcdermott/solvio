import test from 'node:test'
import assert from 'node:assert/strict'
import { checkSnapshot, matches } from '../src/publicTables.ts'
import { hash } from '../src/visits.ts'

const csv = 'width,height\n1,2\n3,4\n'
const sha256 = await hash(csv)
const source = {
  id: 'demo',
  version: 'v1',
  url: 'https://example.org/demo.csv',
  rows: 2,
  columns: 2,
  header: '',
  mode: 'review',
  sha256,
}
const result = { source, csv, sha256, retrieved: '2026-12-10T00:00:00Z' }
test('A verified snapshot opens the exact bytes used for replay', async () => {
  const file = await checkSnapshot(result, source)
  assert.equal(file.name, 'demo.csv')
  assert.equal(await file.text(), csv)
  const adjusted = { ...source, sha256: 'raw', header: 'width,height' }
  assert.equal(await (await checkSnapshot({ ...result, source: adjusted }, adjusted)).text(), csv)
})
test('Approvals and imports reject changes in destination, version, limits, schema or bytes', async () => {
  for (const patch of [
    { url: 'https://example.org/other' },
    { version: 'v2' },
    { mode: 'restricted' },
  ]) {
    assert.equal(matches({ ...source, ...patch }, source), false)
    await assert.rejects(checkSnapshot({ ...result, source: { ...source, ...patch } }, source))
  }
  for (const patch of [{ csv: csv.replace('1', '9') }, { sha256: 'bad' }, { retrieved: 'unknown' }])
    await assert.rejects(checkSnapshot({ ...result, ...patch }, source))
  for (const patch of [
    { rows: 1 },
    { columns: 3 },
    { header: 'bad,header' },
    { sha256: 'wrong' },
  ]) {
    const changed = { ...source, ...patch }
    await assert.rejects(checkSnapshot({ ...result, source: changed }, changed))
  }
})
