import test from 'node:test'
import assert from 'node:assert/strict'
import {
  releaseHistory,
  historyRequest,
  describeHistory,
  gapSummary,
  scaleSummary,
  visitSummary,
} from '../src/releaseHistory.ts'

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
    'What triggered the release alert?',
    'Why did I get this alert?',
    'Explain our study release alerts.',
    'Would the alert still trigger at scheduled visit times?',
    'Show me our study release history',
    'Plot release estimates',
    'Compare study releases',
    'What changed between releases?',
    'How did our estimates change across study releases?',
    'Have our findings held up across releases?',
  ])
    assert.ok(historyRequest(q), q)
  for (const q of [
    'What triggered the safety alert?',
    'Explain our trial alert settings',
    'Stop background monitoring',
    'How did the results change across sites?',
    'Summarise the latest software release',
    'Compare releases of a pipeline',
    'Compare study releases with @me/results.csv',
  ])
    assert.equal(historyRequest(q), false, q)
})
test('preserves scheduled visit denominators for failed release checks without exporting roster positions', () => {
  assert.ok(historyRequest('Which scheduled visits were missed across study releases?'))
  assert.ok(historyRequest('Compare visit coverage between releases'))
  assert.ok(!historyRequest('Compare visit coverage between clinics'))
  const failed = run('missing', term(0.6, 0.2, 1))
  failed.status = 'failed'
  failed.plan.studyRelease.validation = {
    passed: false,
    digest: 'abc',
    tables: [
      {
        name: 'a.csv',
        visit: 'day',
        coverage: { unknown: 2 },
        schedule: [
          {
            time: '14',
            expected: 20,
            missing: 3,
            shifted: 6,
            ambiguous: 1,
            outside: 4,
            records: [4, 6, 8],
          },
        ],
      },
    ],
  }
  const { attempts } = releaseHistory([failed])
  const text = visitSummary(attempts[0])
  assert.match(text, /3 missing of 20 visits due/)
  assert.match(text, /Eligibility unresolved for 2 participants/)
  assert.match(
    text,
    /4 outside follow-up, 6 off target within window, 1 with multiple observations/,
  )
  assert.ok(!JSON.stringify(attempts).includes('records'))
  assert.match(visitSummary({ validation: 'a' }), /No scheduled visits declared/)
  assert.match(visitSummary({}), /No validation report/)
})

test('keeps the declared schedule when a schema change prevented a coverage check', () => {
  const failed = run('other-columns', term(0.5, 0.2, 1))
  failed.status = 'failed'
  const release = failed.plan.studyRelease
  release.validation = null
  release.lockedSchedule = {
    rule: { unit: 'day', times: ['0', '7'], window: '0' },
    binding: { clock: 'day' },
  }
  const { attempts } = releaseHistory([failed])
  assert.equal(attempts[0].binding.clock, 'day')
  assert.deepEqual(attempts[0].schedule.times, ['0', '7'])
  assert.match(visitSummary(attempts[0]), /No validation report/)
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
test('reports overlapping incomplete fields separately from changes in roster', () => {
  const q = 'How did missing measurements affect the estimates across study releases?'
  assert.equal(historyRequest(q), true)
  assert.equal(
    historyRequest('How did missing measurements affect the estimates across sites?'),
    false,
  )
  assert.equal(gapSummary({}), '')
  const row = run('follow-up', term(0.9, 0.7, 1.2))
  row.plan.studyRelease.sensitivity = {
    rows: [],
    rosterSize: 80,
    gaps: [
      { field: 'age', recovered: 2, lost: 4 },
      { field: 'dose', recovered: 2, lost: 0 },
    ],
    availability: { note: 'Fit unavailable' },
  }
  const e = releaseHistory([row]).groups[0].entries[0]
  assert.match(gapSummary(e), /80 people/)
  assert.match(gapSummary(e), /age \(2 restored, 4 newly missing\)/)
  assert.match(gapSummary(e), /One person can contribute to several fields/)
  assert.equal(e.availability.note, 'Fit unavailable')
})

test('scale review precedes ranking raw changes and distinguishes unavailable checks', () => {
  for (const q of [
    'Did the measurement units change across study releases?',
    'Could a change in units explain the shift?',
    'Compare the scales between releases',
  ])
    assert.equal(historyRequest(q), true, q)
  assert.equal(historyRequest('Check the units of the dose column'), false)
  const row = run('new', term(0.82, 0.7, 0.9))
  const audit = {
    n: 72,
    patterns: [{ field: 'group', multiplier: -1, offset: 100 }],
    note: 'Check the direction of the scale.',
  }
  row.plan.studyRelease.sensitivity = { rows: [], scaleCheck: audit }
  const group = releaseHistory([row]).groups[0]
  assert.equal(scaleSummary(group.entries[0]), audit.note)
  assert.match(describeHistory(group), /Check measurement scales for new/)
  assert.doesNotMatch(describeHistory(group), /reversed|largest shift/)
  assert.match(scaleSummary({}), /No measurement scale check/)
  assert.match(scaleSummary({ scaleCheck: { n: 64, patterns: [] } }), /64 shared complete/)
})
