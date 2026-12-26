import assert from 'node:assert/strict'
import test from 'node:test'
import { libraryIntent } from '../src/libraryDiscovery.ts'
import { editModel } from '../src/storedRevision.ts'
import { availableRules, preparationInputs, comparePreparation } from '../src/dataPreparation.ts'

const plan = { method: 'investigation', family: 'logistic' }
const pin = { name: 'x.csv', id: 'first', number: 1, sha256: 'a'.repeat(64) }
const source = { inspection: pin, storedPlan: plan, storedFit: { investigation: {} } }

test('a named source is distinct from a follow-up comparison or a request to discard records', () => {
  assert.deepEqual(libraryIntent('Can you clean @me/x.csv#v1?'), {
    kind: 'prepare',
    target: '@me/x.csv#v1',
  })
  for (const q of [
    'Clean the data and compare results',
    'Prepare a cleaned copy and compare the results',
    'Propose corrections',
    'Clean up these files',
  ])
    assert.equal(editModel(source, q).kind, 'prepare')
  for (const q of [
    'Do not clean the data',
    'Clean the data by removing all extreme values',
    'Delete the data',
  ])
    assert.notEqual(editModel(source, q)?.kind, 'prepare')
  assert.equal(
    editModel({ ...source, storedPlan: { ...plan, unit: 'updated' } }, 'Clean the data').kind,
    'error',
  )
})

test('uses the exact pinned version even after an update and rejects changes in scope', () => {
  const data = {
    write: true,
    files: [{ name: pin.name, project: null, versions: [{ ...pin, id: 'new', number: 2 }, pin] }],
  }
  assert.equal(preparationInputs(data, source)[0].versions[0].id, 'first')
  assert.throws(() => preparationInputs(data, source, 'other-project'))
  assert.throws(() => preparationInputs({ ...data, write: false }, source))
  assert.throws(() =>
    preparationInputs(data, { ...source, inspection: { ...pin, sha256: 'b'.repeat(64) } }),
  )
})

test('protects mapped study keys, visit clocks and unit fields without shifting review indices', () => {
  const review = {
    columns: ['subject', 'codebook', 'assay', 't0'],
    rules: [0, 1, 2, 3].map((column) => ({ column, kind: 'missing', count: 1 })),
  }
  const mapped = {
    key: 'patient_id',
    visit: 't0',
    bindings: [
      { source: 0, column: 'subject', field: 'patient_id' },
      { source: 0, column: 'assay', field: 'exposure', unitColumn: 'codebook' },
    ],
  }
  assert.deepEqual(
    availableRules(review, 0, mapped).map((x) => x.i),
    [2],
  )
  assert.deepEqual(
    availableRules(review, 1, mapped).map((x) => x.i),
    [0, 1, 2],
  )
})

test('distinguishes direction and uncertainty on additive and ratio scales', () => {
  const fit = (value, low, high, coding = []) => ({
    used: 40,
    terms: [{ label: 'dose', value, low, high }],
    investigation: { coding },
  })
  const before = fit(0.95, 0.81, 1.1),
    after = fit(1.5, 1.2, 2)
  assert.match(
    comparePreparation(before, after, plan),
    /reverses direction. Only the original interval includes 1/,
  )
  assert.match(comparePreparation(before, after, { family: 'cox' }), /hazard ratio/)
  assert.match(comparePreparation(before, after, {}), /same direction. Both intervals exclude 0/)
  assert.match(comparePreparation(before, before, plan), /unchanged/)
  assert.throws(
    () => comparePreparation(before, fit(1.5, 1.2, 2, [{ reference: 'different' }]), plan),
    /coding changed/,
  )
})

test('routes dictionary, validation, audit and pinned recipe requests in chat', () => {
  for (const q of [
    'Clean @me/wave.csv using @me/guide.csv#v2',
    'Check @me/wave.csv against the dictionary @me/guide.csv#v2',
  ])
    assert.deepEqual(libraryIntent(q), {
      kind: 'prepare',
      target: '@me/wave.csv',
      dictionary: '@me/guide.csv#v2',
    })
  assert.deepEqual(libraryIntent('Apply recipe from @me/prior.csv#v1 to @me/new.tsv'), {
    kind: 'prepare',
    target: '@me/new.tsv',
    recipe: '@me/prior.csv#v1',
  })
  assert.deepEqual(libraryIntent('Reuse that recipe on @me/new.tsv'), {
    kind: 'prepare',
    target: '@me/new.tsv',
    reuse: true,
  })
  assert.deepEqual(libraryIntent('Show the audit trail for @me/prior.csv#v1'), {
    kind: 'audit',
    target: '@me/prior.csv#v1',
  })
  assert.notEqual(libraryIntent('Do not clean @me/wave.csv using @me/guide.csv')?.kind, 'prepare')
})
