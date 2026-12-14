import test from 'node:test'
import assert from 'node:assert/strict'
import {
  coverageIssue,
  verifyCoverage,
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

test('coverage needs a reviewed donor and a bounded dimension', () => {
  const selected = { donor: 'donor_id', condition: '', sample: 'sample_id', visit: '' }
  assert.ok(coverageIssue(report, selected))
  assert.ok(coverageIssue(report, { ...selected, donor: '', visit: 'subject' }))
  assert.equal(coverageIssue(report, { ...selected, visit: 'subject' }), undefined)
  const large = { inventory: { fields: { ...fields, time: { distinct: 9 } } } }
  assert.ok(coverageIssue(large, { ...selected, visit: 'time' }))
})

test('match coverage to image, input, mapping, counts and missing annotations', () => {
  const mapping = { donor: 'id', condition: '', sample: '', visit: 'week' }
  const donor = { distinct: 3, missing: 2 }
  const inventory = {
    sha256: 'checked',
    observations: 5,
    fields: { id: donor, week: { distinct: 1, missing: 1 } },
  }
  const plan = { operation: 'anndata.coverage.v1', sha256: 'checked', image: 'abc', mapping }
  const coverage = {
    plan,
    counts: { donor, sample: null, observations: 5 },
    groups: [
      {
        condition: null,
        counts: { observations: 5 },
        visits: [
          { visit: '1', counts: { observations: 4 } },
          { visit: null, counts: { observations: 1 } },
        ],
      },
    ],
  }
  const review = { inventory, image: 'abc' }
  assert.equal(verifyCoverage(coverage, review, mapping), coverage)
  assert.throws(() => verifyCoverage(coverage, { ...review, image: 'changed' }, mapping))
  assert.throws(() => verifyCoverage(coverage, review, { ...mapping, visit: '' }))
  inventory.fields.week.missing = 0
  assert.throws(() => verifyCoverage(coverage, review, mapping))
})
