import assert from 'node:assert/strict'
import { test } from 'node:test'
import { assessmentLines, reviewPairs } from '../src/cohortReviews.ts'

test('overlap assessments follow individual pairs, including repeated signals in reverse order', () => {
  const saved = {
    passages: { 2: 1, 3: 2 },
    decision: 'shared',
    created: 'date',
    revision: 2,
    reviewer: 'Alex',
    rationale: 'private notes',
  }
  const pairs = reviewPairs({
    overlaps: [
      { pmids: ['1', '2', '3'], signal: 'Trial A' },
      { pmids: ['3', '2'], signal: 'Matching text' },
      { pmids: ['3', '4'], signal: 'Trial B' },
    ],
    cohortReviews: [saved, { ...saved, revision: 1, decision: 'uncertain' }],
  })
  assert.deepEqual(
    pairs.map((p) => p.key),
    ['1-2', '1-3', '2-3', '3-4'],
  )
  assert.deepEqual(pairs[2].signals, ['Trial A', 'Matching text'])
  assert.deepEqual(
    pairs[2].history.map((row) => row.decision),
    ['shared', 'uncertain'],
  )
  assert.equal(pairs.filter((p) => p.history.length > 0).length, 1)
  assert.deepEqual(assessmentLines([saved]), [
    'Shared participants · PMID 2 §1 and PMID 3 §2 · Revision 2 · date',
  ])
  assert.deepEqual(assessmentLines(), [])
})
