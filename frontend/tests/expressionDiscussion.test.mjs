import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  comparisonBrief,
  contextProblem,
  discussionTopics,
  cohortDraft,
} from '../src/expressionDiscussion.ts'

function pathway(name, q, matched = []) {
  return {
    name: 'R-HSA-1 · ' + name,
    covered: true,
    sharedHits: matched.length,
    passing: q.filter((p) => p <= 0.05).length,
    values: q.map((v) => ({ q: v, matched })),
  }
}
const data = {
  design: { synthetic: false },
  shared: [{ name: 'private-symbol', status: 'Mixed directions' }],
  consistent: 0,
  tested: 20,
  background: 12,
  cohorts: ['a', 'b'].map((turn) => ({ turn, output: 'sha', file: 'private-file' })),
  paths: [
    pathway('Concordant', [0.01, 0.05]),
    pathway('Another', [0.03, 0.04]),
    pathway('Threshold', [0.05, 0.45]),
    { ...pathway('Missing', [0.04, 1]), covered: false },
    pathway('Opposing', [0.6, 0.7], ['private-symbol']),
    pathway('https://example.org', [0.05, 0.01]),
  ],
}

test('compare shared hits independently of pathway significance, with only aggregate counts sent', () => {
  const topics = discussionTopics(data)
  assert.deepEqual(
    topics.map((t) => t.name),
    ['Opposing', 'Threshold', 'Concordant'],
  )
  const brief = comparisonBrief(data, topics)
  assert.deepEqual(
    brief.topics.map((t) => t.mixed),
    [1, 0, 0],
  )
  assert.deepEqual(brief.topics[1].passing, [true, false])
  assert.equal(brief.mixed, 1)
  assert.doesNotMatch(JSON.stringify(brief), /private/)
  assert.ok(contextProblem(topics, 'PMID 123456'))
  assert.ok(!contextProblem(topics, 'breast cancer'))
  assert.deepEqual(discussionTopics({ ...data, design: { synthetic: true } }), [])
  assert.deepEqual(
    discussionTopics({
      ...data,
      paths: data.paths.filter((p) => !p.covered || p.name.includes('https')),
    }),
    [],
  )
})

test('the displayed draft never falls back to unchecked answer text', () => {
  const brief = { results: 'results', topics: [], discussion: 'caveats' }
  const turn = {
    status: 'complete',
    plan: { findingRef: { cohortReport: brief } },
    answer: 'raw model response',
  }
  assert.deepEqual(cohortDraft(turn).findings, [])
  assert.match(cohortDraft(turn).limits, /unresolved/)
  const checked = { findings: [{ claim: 'checked', refs: [2] }], limits: 'limitations' }
  assert.deepEqual(cohortDraft({ ...turn, cohortDiscussion: checked }).findings, checked.findings)
  assert.equal(cohortDraft({ ...turn, status: 'running' }), undefined)
  assert.equal(cohortDraft({ ...turn, plan: { ...turn.plan, reviewOf: 'turn' } }), undefined)
})

test('copied text preserves cited comparison context and the follow-up decision', async () => {
  globalThis.window = { location: { search: '' } }
  const { checkedAnswer, discoveryLabel, nextRoundLimits } = await import('../src/api.ts')
  delete globalThis.window
  const limits = {limit: 3, priority: 'conflicts', pathwayFollowup: true, review: false}
  assert.match(discoveryLabel(limits), /Up to 4 PubMed searches/)
  assert.match(discoveryLabel({...limits, review: true}), /Up to 3 PubMed searches/)
  assert.deepEqual(nextRoundLimits(limits), {limit: 3, priority: 'conflicts', review: false})
  const text = checkedAnswer({
    status: 'complete',
    plan: {findingRef: {cohortReport: {results: 'Results', topics: [], discussion: 'Discussion'}}},
    answer: 'unsupported sentence',
    cohortDiscussion: {
      pathways: [{
        name: 'Example', text: 'Signals differ.', refs: [4], revision: 'More context.',
        comparison: 'Check study design.',
        methods: [{ref: 4, population: [], design: ['prospective'], quotes: ['We ran a prospective study.']}],
      }],
      limits: 'Limited coverage.', findings: [],
    },
  })
  assert.match(text, /Targeted follow-up · More context/)
  assert.match(text, /\[4\] Population and design wording · Population unclear · prospective/)
  assert.match(text, /We ran a prospective study/)
  assert.doesNotMatch(text, /unsupported/)
})
