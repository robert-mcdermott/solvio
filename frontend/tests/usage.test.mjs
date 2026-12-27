import { test } from 'node:test'
import assert from 'node:assert/strict'
import { callLabel, estimatedCost } from '../src/usage.ts'

test('missing rates and missing usage never look free', () => {
  assert.match(
    callLabel({ stage: 'screen2_7', input: 100, output: 12, usd: null }),
    /Search 2 · Recover missing assessments/,
  )
  assert.match(
    callLabel({ stage: 'code12', input: 100, output: 12, usd: null }),
    /^Writing and checking code · 100 input/,
  )
  assert.match(
    callLabel({ stage: 'codeCheck2', input: 100, output: 12, usd: null }),
    /^Writing a second program · 100 input/,
  )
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

test('Auto investigation preserves order, decision basis and stopping reason', async () => {
  const { investigationLog, investigationType } = await import('../src/api.ts')
  const plan = {
    orchestrated: true,
    multiStep: true,
    adaptive: true,
    searchOrder: [1, 3],
    decision: { action: 'search', option: 3, gap: 'follow_up', basisKey: 'PMID 63' },
    nextDecision: { action: 'finish' },
  }
  assert.equal(investigationType(plan), 'auto')
  assert.match(investigationLog(plan)[0], /option 3.*follow-up.*PMID 63/)
  assert.match(investigationLog(plan)[1], /saved records/)
  const empty = { ...plan, decision: { ...plan.decision, basisKey: null } }
  assert.match(investigationLog(empty)[0], /no usable records/)
})

test('Follow evidence shows the actual scope, term provenance and stopping condition', async () => {
  const { investigationLog, discoveryLabel } = await import('../src/api.ts')
  const discovery = { priority: 'conflicts', limit: 2, review: true }
  const log = investigationLog({
    orchestrated: true,
    discovery,
    multiStep: true,
    decision: {
      action: 'search', gap: 'conflicting', option: 2, concept: 'walking speed',
      basisKey: 'PMID 9', contrastKey: 'PMID 32',
    },
    stopReason: 'budget',
  })
  assert.match(log[0], /conflicting findings.*2 PubMed searches.*Approve each query/)
  assert.match(log[1], /walking speed.*PMID 9.*counterevidence.*PMID 32/)
  assert.match(log[2], /search limit/)
  assert.match(discoveryLabel({ priority: 'gaps', limit: 3, review: false }), /open questions.*Automatic follow-ups/)
  assert.match(investigationLog({ multiStep: true, stopReason: 'noLead' })[0], /No new eligible/)
})

test('continued investigations distinguish repeat records and follow-up destinations', async () => {
  globalThis.window = { location: { search: '' } }
  const { investigationLog } = await import('../src/api.ts')
  const entries = investigationLog({
    multiStep: true,
    continuation: { round: 2, searches: [{ kind: 'PubMed', terms: ['stroke', 'walking'] }] },
    repeated: [2],
    discovery: { limit: 2, priority: 'gaps', databases: ['ClinicalTrials.gov'] },
    decision: {
      action: 'search',
      option: 2,
      concept: 'walking speed',
      gap: 'outcomes',
      basisKey: 'PMID 123',
      destination: 'ClinicalTrials.gov',
    },
  }).join('\n')
  assert.match(entries, /Round 2/)
  assert.match(entries, /earlier rounds · \[2\]/)
  assert.match(entries, /Search ClinicalTrials.gov for “walking speed” from PMID 123/)
})
