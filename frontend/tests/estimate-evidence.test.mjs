import test from 'node:test'
import assert from 'node:assert/strict'
import { estimateRequest } from '../src/estimateEvidence.ts'

const source = {
  id: 'abc',
  plan: { savedAnalysis: true },
  status: 'complete',
  attachment: {
    chart: { synthetic: false },
    figure: { kind: 'regression', exposure: 'smoking (yes vs no)', outcome: 'birth_weight' },
  },
}
const question = 'Does this estimate agree with the published literature?'
const ask = (q, data = {}) =>
  estimateRequest({ ...source, attachment: { ...source.attachment, ...data } }, undefined, q)

test('propose local concepts for review or use explicit public search words', () => {
  assert.deepEqual(
    ask('Refit my regression to reconcile the disagreement with published studies.').terms,
    ['smoking', 'birth weight'],
  )
  const answer = ask(question)
  assert.deepEqual(answer.terms, ['smoking', 'birth weight'])
  assert.equal(answer.error, '')
  assert.deepEqual(
    ask(
      'Compare this with published studies on air pollution and asthma. Investigate conflicting evidence.',
    ).terms,
    ['air pollution', 'asthma'],
  )
  assert.ok(
    ask(question, { figure: { ...source.attachment.figure, exposure: 'patient 1234567' } }).error,
  )
  assert.equal(ask('Compare with published studies without external search.'), undefined)
  assert.equal(ask('Do not compare my results with papers.'), undefined)
  assert.equal(ask('Compare published studies on smoking and birth weight.'), undefined)
  assert.equal(ask(question, { chart: { synthetic: true } }), undefined)
  assert.equal(estimateRequest(source, 'other', question), undefined)
})
test('select only supported estimates and preserve other investigations', () => {
  const chart = { synthetic: false, rows: [{ label: 'Pearson r' }, { label: 'Spearman ρ' }] }
  const scatter = { chart, figure: { kind: 'scatter', x: 'ozone', y: 'temperature' } }
  assert.equal(ask(question, scatter).index, 0)
  assert.equal(ask('Compare my Spearman correlation with published studies', scatter).index, 1)
  const mixed = { kind: 'mixed', time: 'Visit (years)', outcome: 'distance', arms: [{}] }
  assert.deepEqual(ask(question, { figure: mixed }).terms, ['year', 'distance'])
  assert.equal(ask(question, { figure: { ...mixed, arms: [{}, {}] } }), undefined)
  const survival = {
    kind: 'survival',
    endpoint: 'death',
    hazards: [{ model: 'cox', terms: [{ name: 'age' }] }],
  }
  assert.deepEqual(ask(question, { figure: survival }).terms, ['age', 'death'])
  assert.equal(ask(question, { figure: { ...survival, competing: true } }), undefined)
  const grouped = { kind: 'grouped', groupBy: 'arm', measure: 'score' }
  assert.equal(ask(question, { figure: grouped }), undefined)
  assert.deepEqual(ask(question, { figure: { ...grouped, welch: {} } }).terms, ['arm', 'score'])
  const stored = {
    storedPlan: { method: 'investigation', predictors: ['age'], event: 'relapse', field: 'time' },
    storedFit: { investigation: {} },
  }
  assert.equal(ask(question, stored), undefined)
  assert.deepEqual(
    ask(
      'Which studies support our model? Compare with published studies on glucose and score? We measured glucose in mg/dL.',
      stored,
    ).terms,
    ['glucose', 'score'],
  )
  for (const q of [
    'How comparable are these studies to our model?',
    'Which studies support or challenge our findings?',
  ]) {
    assert.deepEqual(ask(q, stored).terms, ['age', 'relapse'])
  }
  assert.deepEqual(
    ask(
      'How comparable are our findings to published studies on age and relapse? Our cohort included adults. We measured age in years.',
      stored,
    ).terms,
    ['age', 'relapse'],
  )
  assert.deepEqual(ask('Investigate conflicting evidence for my results.', stored).terms, [
    'age',
    'relapse',
  ])
})

test('held-out comparisons require public terms from the question', () => {
  const data = { run: { settings: { kind: 'adjustedCohorts' } } }
  const match = ask('Compare cohort C with published studies on exercise and blood pressure.', data)
  assert.equal(match.index, 2)
  assert.deepEqual(match.terms, ['exercise', 'blood pressure'])
  assert.equal(match.error, '')
  assert.ok(ask('Compare cohort C with published studies.', data).error)
  assert.equal(
    ask('Do not compare cohort C with published studies on exercise and blood pressure.', data),
    undefined,
  )
})
