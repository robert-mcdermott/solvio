import { test } from 'node:test'
import assert from 'node:assert/strict'
import { conceptError, revisionLabel } from '../src/followup.ts'

const current = ['response rate', 'survey']
test('follow-up terms must be two different public concepts', () => {
  for (const terms of [
    [],
    ['first'],
    ['survey', '   '],
    ['a', 'a', 'a'],
    ['test', 'TEST'],
    ['Survey', 'response   rate'],
    ['age', 'and baseline'],
    ['x'.repeat(56), 'baseline'],
    ['age', 'https://example.org'],
    ['-', 'term'],
    ['abc', '"title"'],
  ])
    assert.ok(conceptError(terms, current))
  assert.equal(conceptError(['6-month', 'adult survey'], current), '')
  assert.equal(conceptError(['β', 'survey'], current), '')
})

test('revision text distinguishes edits from restoration and ordinary decisions', () => {
  const plan = { decision: { action: 'search', terms: current } }
  assert.equal(revisionLabel(plan), '')
  assert.match(revisionLabel({ ...plan, modelTerms: current }), /Original terms restored/)
  const revised = revisionLabel({ ...plan, modelTerms: ['enrollment', 'survey'] })
  assert.match(revised, /Model proposal · enrollment \+ survey/)
  assert.match(revised, /Researcher revision · response rate \+ survey/)
})
