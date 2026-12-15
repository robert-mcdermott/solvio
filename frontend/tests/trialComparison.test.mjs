import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  singleVisit,
  timingPrompt,
  trialMarkdown,
  forPair,
  addReview,
} from '../src/trialComparison.ts'

const sentence = 'The primary outcome was change from baseline in fatigue at week 8.'
const data = {
  registry: 2,
  papers: [
    {
      number: 1,
      passages: [sentence, 'Follow-up was 6 months.'],
      primary: 1,
      window: 2,
    },
  ],
  reviews: [],
}
const sources = [
  { key: 'PMID 43' },
  {
    key: 'NCT12345678',
    primaryOutcomes: [{ measure: 'Fatigue', timeFrame: 'Week 12' }],
    primaryOutcomeCount: 6,
  },
]
const review = {
  paper: 1,
  endpoint: 1,
  study: 'same',
  measure: 'consistent',
  timing: 'different',
  primary: 1,
  window: 1,
  created: '2026-12-14',
  rationale: 'Private note',
  revision: 1,
}

test('only single explicit visit labels trigger the timing difference prompt', () => {
  assert.equal(singleVisit(sentence)?.label, 'week 8')
  assert.equal(singleVisit('At week 8 and week 12'), null)
  assert.equal(singleVisit('Median follow-up at week 8'), null)
  assert.match(timingPrompt(sentence, 'Week 12'), /Visit labels differ/)
  assert.match(timingPrompt('Median follow-up was 3.26 years.', '6 years'), /same interval/)
  for (const text of [
    'The primary outcome at weeks 8 and 10.',
    'Primary assessment at week 8.5.',
    'Primary visit from week 8 to week 12.',
    'The secondary measure at week 8.',
    'Primary visit at week 8–12.',
    '',
  ]) {
    assert.equal(timingPrompt(text, 'Week 12'), '')
  }
  for (const other of ['Week 8', 'Month 12', 'Up to week 12', 'Week 12 and 14', ''])
    assert.equal(timingPrompt(sentence, other), '')
})

test('review revisions stay separate by publication and outcome', () => {
  let current = addReview(data, { ...review, endpoint: 2 })
  current = addReview(current, { ...review, paper: 3 })
  for (let revision = 1; revision <= 7; revision++)
    current = addReview(current, { ...review, revision })
  assert.deepEqual(
    forPair(current, 1, 1).map((r) => r.revision),
    [7, 6, 5, 4, 3],
  )
  assert.equal(forPair(current, 1, 2).length, 1)
  assert.equal(forPair(current, 3, 1).length, 1)
})

test('export preserves evidence and selected judgments but never private notes or prior verdicts', () => {
  assert.equal(trialMarkdown({ sources }), '')
  assert.match(trialMarkdown({ sources, trialComparison: data }), /Study match unreviewed/)
  const current = addReview(addReview(data, review), {
    ...review,
    revision: 2,
    timing: 'unclear',
    window: null,
  })
  const md = trialMarkdown({ sources, trialComparison: current })
  assert.match(md, /Selected outcome \[1\]/)
  assert.match(md, /Registered time frame \[2\]/)
  assert.match(md, /Revision 2/)
  assert.match(md, /Timing · Unclear/)
  assert.match(md, /first four/)
  assert.ok(md.includes(sentence))
  assert.doesNotMatch(md, /Revision 1|Private note|Timing · Different|6 months/)
  const legacy = trialMarkdown({
    sources: [sources[0], { key: 'NCT12345678', excerpt: 'Registry text.' }],
    trialComparison: data,
  })
  assert.match(legacy, /Registry text/)
  assert.doesNotMatch(legacy, /Week 12/)
})

test('the frozen trial examples distinguish conflicting visit labels from missing evidence', () => {
  const fixture = new URL('../../benchmarks/trial_investigations.json', import.meta.url)
  const cases = JSON.parse(readFileSync(fixture, 'utf8'))
  const flagged = []
  for (const { id, expected, records } of cases) {
    if (expected.stop !== 'matched') continue
    const registry = records.find((r) => r.key === expected.id)
    for (const endpoint of registry.primaryOutcomes) {
      const hint = timingPrompt(expected.window ?? '', endpoint.timeFrame)
      if (hint) flagged.push([id, hint])
    }
  }
  assert.equal(flagged.length, 1)
  assert.equal(flagged[0][0], 'two-studies')
  assert.match(flagged[0][1], /Visit labels differ/)
})
