import assert from 'node:assert/strict'
import test from 'node:test'
import { checkChanges } from '../src/xyz.ts'
import { matchesReview } from '../src/bootstrap.ts'

test('Every replacement must be displayed exactly once against the current draft', () => {
  const original = 'a\nb\nc'
  const change = { line: 2, before: 'b', after: 'X' }
  const repair = { code: 'a\nX\nc', changes: [change] }
  assert.ok(checkChanges(original, repair))
  assert.ok(!checkChanges('a\nother\nc', repair))
  assert.ok(!checkChanges(original, { ...repair, code: 'a\nX\nY' }))
  assert.ok(!checkChanges(original, { ...repair, changes: [change, change] }))
  assert.ok(
    !checkChanges(original, {
      ...repair,
      code: 'a\nX\nY\nc',
      changes: [{ ...change, after: 'X\nY' }],
    }),
  )
})

test('A bootstrap retry matches the projected data and every selection field', () => {
  const selection = {
    table: 'abc',
    script: 'xyz',
    seed: 5,
    unit: 'kg',
    x: 1,
    y: null,
    operation: 'bootstrap_mean',
    missing: 'blank',
    included: 5,
    excluded: 1,
  }
  const spec = { sha256: 'def', selection }
  assert.ok(matchesReview(spec, { ...spec, profile: { image: 'old' } }))
  assert.ok(!matchesReview(spec, { ...spec, sha256: 'abc' }))
  for (const k of Object.keys(selection))
    assert.ok(!matchesReview(spec, { ...spec, selection: { ...selection, [k]: undefined } }))
})
