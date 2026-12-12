import { test } from 'node:test'
import assert from 'node:assert/strict'
import { callLabel, estimatedCost } from '../src/usage.ts'

test('missing rates and missing usage never look free', () => {
  assert.equal(estimatedCost('0'), 'Est. $0.00')
  assert.equal(estimatedCost('0.000000002'), 'Est. < $0.000001')
  assert.equal(estimatedCost(null), 'Cost unavailable')
  assert.equal(
    callLabel({ stage: 'answer', input: null, output: null, usd: null }),
    'Answer · Tokens unavailable · Cost unavailable',
  )
  assert.equal(
    callLabel({ stage: 'review', input: 101, output: 42, usd: '0.001200' }),
    'Citation review · 101 input · 42 output tokens · Est. $0.0012',
  )
  assert.match(
    callLabel({ stage: 'terms', input: 0, output: null, usd: null }),
    /0 input · — output/,
  )
})
