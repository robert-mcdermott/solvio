import test from 'node:test'
import assert from 'node:assert/strict'
import { releaseHistory, historyRequest, describeHistory } from '../src/releaseHistory.ts'

const term = (value, low, high) => ({ label: 'group', value, low, high })
function run(label, estimate, family = 'logistic') {
  return {
    id: label,
    status: 'complete',
    plan: {
      studyRelease: {
        watch: 'one',
        baseline: 'original',
        label,
        alert: true,
        validation: { passed: true, digest: 'digest' },
        reference: { term: term(1.4, 1.1, 1.8), used: 80, image: 'A' },
      },
    },
    attachment: {
      storedPlan: { field: 'outcome', family },
      storedFit: { terms: [estimate], used: 100, investigation: { coding: [] } },
    },
  }
}
test('release history reads natural follow-ups without claiming other tasks', () => {
  for (const q of [
    'Show me our study release history',
    'Plot release estimates',
    'Compare study releases',
    'What changed between releases?',
    'How did our estimates change across study releases?',
    'Have our findings held up across releases?',
  ])
    assert.ok(historyRequest(q), q)
  for (const q of [
    'Stop background monitoring',
    'How did the results change across sites?',
    'Summarise the latest software release',
    'Compare releases of a pipeline',
    'Compare study releases with @me/results.csv',
  ])
    assert.equal(historyRequest(q), false, q)
})
test('uses the paired control and the odds ratio null across verified estimates', () => {
  const changed = run('December', term(0.75, 0.5, 1))
  const same = run('November', term(1.6, 1.1, 1.9))
  same.plan.studyRelease.alert = false
  const { groups, attempts } = releaseHistory([same, changed])
  assert.equal(attempts.length, 2)
  assert.equal(groups.length, 1)
  const result = describeHistory(groups[0])
  assert.match(result, /2 verified releases · 1 change alert/)
  assert.match(result, /reversed relative to the original in December/)
  assert.match(result, /included 1 changed in December/)
  assert.match(result, /largest shift was -0.65 for December/)
  assert.equal(groups[0].entries[1].delta, 0.75 - 1.4)
})
test('separates sessions, endpoints, measurements and environments, retaining blocked and older attempts', () => {
  const rows = Array.from({ length: 9 }, (_, i) => run('release-' + i, term(1.4, 1.1, 1.8)))
  rows[1].plan.studyRelease.watch = 'two'
  rows[2].plan.studyRelease.reference.image = 'B'
  rows[3].attachment.storedPlan.field = 'other'
  rows[4].plan.studyRelease.reference.term = term(1.5, 1.1, 1.8)
  rows[5].status = 'failed'
  rows[5].notice = 'Unavailable'
  rows[6].plan.studyRelease.validation.passed = false
  delete rows[7].plan.studyRelease.reference
  rows[8].attachment.storedFit.terms[0].label = 'unrelated'
  const { groups, attempts } = releaseHistory([{ plan: {} }, ...rows])
  assert.equal(attempts.length, 9)
  assert.equal(attempts[5].detail, 'Unavailable')
  assert.equal(groups.length, 5)
  assert.ok(groups.every((g) => g.entries.length === 1))
  assert.match(describeHistory(groups[0]), /unchanged/)
})
test('does not infer reversal when an estimate is exactly at the linear null', () => {
  const row = run('end', term(0, -1, 1), undefined)
  delete row.attachment.storedPlan.family
  const text = describeHistory(releaseHistory([row]).groups[0])
  assert.match(text, /equaled the null of 0/)
  assert.doesNotMatch(text, /reversed/)
})
