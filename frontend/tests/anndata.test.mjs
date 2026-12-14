import test from 'node:test'
import assert from 'node:assert/strict'
import {
  fileIssue,
  isAnnData,
  suggestions,
  mappingIssue,
  verifyInspection,
} from '../src/anndata.ts'
import { hash } from '../src/visits.ts'

const fields = {
  donor_id: { distinct: 3 },
  subject: { distinct: 2 },
  sample_id: { distinct: 5 },
  visit: { distinct: 0 },
}
const report = {
  schema: 'solvio.anndata.inventory.v1',
  inventory: { sha256: 'abc', fields },
  candidates: {
    donor: ['donor_id', 'subject'],
    sample: ['sample_id'],
    condition: [],
    visit: ['visit'],
  },
}

test('AnnData requires a local pilot and a nonempty bounded file', () => {
  const file = { name: 'sample.H5AD', size: 32 * 1024 ** 2 }
  assert.equal(isAnnData(file), true)
  assert.equal(isAnnData({ name: 'sample.h5ad.csv' }), false)
  assert.ok(fileIssue(file, false))
  assert.equal(fileIssue(file, true), undefined)
  assert.ok(fileIssue({ ...file, size: file.size + 1 }, true))
  assert.ok(fileIssue({ ...file, size: 0 }, true))
})

test('ambiguous, absent and all-missing roles stay unmapped', () => {
  const selected = suggestions(report)
  assert.deepEqual(selected, { donor: '', sample: 'sample_id', condition: '', visit: '' })
  assert.equal(mappingIssue(report, selected), undefined)
  for (const donor of ['sample_id', 'visit', '__proto__', 'unknown'])
    assert.ok(mappingIssue(report, { ...selected, donor }))
  assert.ok(mappingIssue(report, { ...selected, sample: '' }))
})

test('bind results to original file bytes and inventory version', async () => {
  assert.equal(await hash(new TextEncoder().encode('abc').buffer), await hash('abc'))
  assert.equal(verifyInspection(report, 'abc'), report)
  assert.throws(() => verifyInspection(report, 'def'))
  assert.throws(() => verifyInspection({ ...report, schema: 'other' }, 'abc'))
})
