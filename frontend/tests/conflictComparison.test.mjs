import test from 'node:test'
import assert from 'node:assert/strict'
import { differences, initialPair, changePair } from '../src/conflictComparison.ts'

test('comparison opens distinct copies and a swap never duplicates a column', () => {
  const paper = { choice: 'Include', title: 'Fatigue', excerpt: 'Week eight.' }
  assert.deepEqual(initialPair([paper, paper, { ...paper, choice: 'Outcome' }]), [0, 2])
  assert.deepEqual(initialPair([paper, { ...paper, excerpt: 'Week twelve.' }, paper]), [0, 1])
  assert.deepEqual(changePair([0, 2], 0, 2), [2, 0])
  assert.deepEqual(changePair([0, 2], 1, 1), [0, 1])
})
test('word alignment preserves measurements, punctuation and whitespace exactly', () => {
  for (const [left, right] of [
    ['Week 8: Δ −2.5 (95% CI).', 'Week 12: Δ −2.6 (90% CI).'],
    ['', 'Adults only'],
    ['AB', ''],
    ['same', 'same'],
    ['Group A\nGroup B', 'Group B\nGroup A'],
    ['A wet  day.', 'A wet day.'],
    ['<i>outside</i>', 'outside'],
    ['β 4 β 6', 'β 6'],
    ['1 '.repeat(2000), '2 '.repeat(2000)],
  ]) {
    const pair = differences(left, right)
    assert.deepEqual(
      pair.map((parts) => parts.map((p) => p.text).join('')),
      [left, right],
    )
    assert.equal(
      pair.flat().some((p) => p.changed),
      left !== right,
    )
  }
})
test('highlights both independent changes in follow-up and denominator', () => {
  const sides = differences('Week 8 included 60 adults.', 'Week 12 included 55 adults.')
  assert.deepEqual(
    sides.map((parts) => parts.filter((p) => p.changed).map((p) => p.text)),
    [
      ['8', '60'],
      ['12', '55'],
    ],
  )
})
