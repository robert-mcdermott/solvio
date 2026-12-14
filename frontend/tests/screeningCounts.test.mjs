import test from 'node:test'
import assert from 'node:assert/strict'
import { screeningFlow, flowLines, flowCsv } from '../src/screeningCounts.ts'

const combined = {
  rounds: [{ question: 'Private question' }, { question: 'Second question' }],
  records: 16,
  total: 10,
  excluded: 4,
  conflicts: 2,
  included: 4,
  resolved: 3,
  flow: {
    exclusions: {
      'Different reasons across screenings': 1,
      Outcome: 1,
      Population: 1,
      'Study design': 1,
    },
    holds: { decision: 1, text: 1 },
    resolutions: { deferred: 1, inclusion: 1, reason: 1 },
  },
  cohortEvidence: { 'PMID 123': 'Private passage' },
}

test('screening entries reconcile to unique papers and selected passages without subtracting resolutions', () => {
  const result = screeningFlow(combined, 3, {
    rows: [{ quotes: { 1: 'Synthetic' } }, { quotes: {} }, { quotes: { 2: 'Synthetic' } }],
  })
  assert.deepEqual(
    result.stages.map((s) => s.main.count),
    [16, 10, 4, 3, 2],
  )
  for (const [i, stage] of result.stages.slice(0, -1).entries()) {
    assert.equal(
      stage.main.count - stage.branches.reduce((n, b) => n + b.count, 0),
      result.stages[i + 1].main.count,
    )
  }
  const csv = flowCsv(result)
  assert.match(csv, /"Screened entries","Repeated entries","","entries","6"/)
  assert.match(csv, /"Distinct PMIDs","Excluded","Different reasons across screenings","PMIDs","1"/)
  assert.match(csv, /"Distinct PMIDs","Held out","Different decisions","PMIDs","1"/)
  assert.match(csv, /"Screened entries","Screened entries","Inclusion disagreement","entries","1"/)
  assert.match(csv, /"No passage selected","","PMIDs","1"/)
  assert.doesNotMatch(csv + flowLines(result).join(' '), /Private|question|Synthetic|PMID 123/)
})

test('selection changes preserve eligibility and missing extraction does not imply zero coverage', () => {
  const lines = flowLines(screeningFlow(combined, 0))
  assert.ok(lines.includes('Eligible, unselected · 4'))
  assert.ok(lines.includes('Selected for synthesis · 0'))
  assert.doesNotMatch(lines.join(' '), /passage/)
  assert.ok(flowLines(screeningFlow(combined, 4)).includes('Eligible, unselected · 0'))
  const none = screeningFlow({ total: 3, included: 0, resolved: 1 }, 0)
  assert.equal(none.stages[1].branches[0].count, 3)
})

test('older saved syntheses keep totals without invented reason counts', () => {
  const result = screeningFlow({ ...combined, flow: undefined }, 3)
  assert.deepEqual(
    result.stages[1].branches.map((s) => s.details),
    [[], []],
  )
  assert.match(flowLines(result).join(' '), /Held out · 2/)
  const single = screeningFlow({ total: 4, included: 3, resolved: 1 }, 2)
  assert.equal(single.screenings, 1)
  assert.equal(single.stages[1].branches[0].count, 1)
})

test('inconsistent selection and branch totals never render', () => {
  for (const invalid of [
    { records: 9 },
    { excluded: 3 },
    { resolved: 17 },
    { total: 10.5 },
    { conflicts: -1 },
  ])
    assert.equal(screeningFlow({ ...combined, ...invalid }, 1), null)
  assert.equal(screeningFlow(combined, 5), null)
  assert.equal(screeningFlow(combined, -1), null)
})
