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

test('adaptive decisions and the extra charge are distinguishable from search results', async () => {
  globalThis.window = { location: { search: '' } }
  const { decisionLabel, investigationType } = await import('../src/api.ts')
  delete globalThis.window
  assert.equal(investigationType({ adaptive: true }), 'adaptive')
  assert.equal(investigationType({ traceTrial: true }), 'trial')
  assert.equal(investigationType({}), 'compare')
  assert.equal(decisionLabel({ action: 'clarify', question: 'Which group?' }), 'Which group?')
  assert.match(decisionLabel({ action: 'search', basis: 2, gap: 'follow_up' }), /follow-up.*\[2\]/)
  assert.match(callLabel({ stage: 'followup', input: 120, output: 20, usd: null }), /^Follow-up planning/)
})

test('multi-step investigations preserve both decisions and distinguish ID lookup from study confirmation', async () => {
  globalThis.window = { location: { search: '' } }
  const { investigationLog, investigationType } = await import('../src/api.ts')
  delete globalThis.window
  const plan = {
    adaptive: true, multiStep: true,
    decision: { action: 'search', gap: 'outcomes', basis: 3 },
    nextDecision: { action: 'trace' },
  }
  assert.equal(investigationType(plan), 'multi')
  const log = investigationLog(plan)
  assert.equal(log.length, 2)
  assert.match(log[0], /After search 1.*outcomes.*\[3\]/)
  assert.match(log[1], /After search 2.*proposed.*exact trial ID/)
  assert.match(investigationLog({ ...plan, stopReason: 'matched' })[2], /Check whether the studies match/)
  assert.match(investigationLog({ ...plan, stopReason: 'unmatched' })[2], /No exact registry record/)
  assert.match(callLabel({stage:'followup2', input:20, output:25, usd:null}), /Evidence reassessment/)
})
