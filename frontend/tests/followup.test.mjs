import { test } from 'node:test'
import assert from 'node:assert/strict'
import { conceptError, gapDraft, revisionLabel } from '../src/followup.ts'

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

test('follow up only an unresolved request from a completed approved investigation', () => {
  const plan = {
    discovery: { limit: 3 },
    orchestrated: true,
    checkpoint: 'approved',
    finished: [1],
    steps: [{ terms: current }, { terms: ['other'] }],
    conclusionAudit: {
      status: 'checked',
      claims: [{ statement: 'unverified model claim' }],
      requests: [
        { status: 'partial', text: 'What about follow-up?' },
        { status: 'answered', text: 'How many?' },
        { status: 'open', text: 'How long?' },
      ],
    },
  }
  assert.equal(gapDraft(plan, 0), 'Find additional evidence on response rate and survey to address this question — What about follow-up?')
  assert.match(gapDraft(plan, 2), /How long\?$/)
  for (const i of [1, 3]) assert.equal(gapDraft(plan, i), undefined)
  for (const invalid of [
    { finished: [] }, { checkpoint: 'pending' }, { steps: [] }, { discovery: undefined },
    { steps: [{ terms: ['x'.repeat(6000)] }] }, { reviewOf: 'abc' }, { findingRef: {} },
  ]) assert.equal(gapDraft({ ...plan, ...invalid }, 0), undefined)
})
