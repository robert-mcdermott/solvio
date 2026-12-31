import assert from 'node:assert/strict'
import test from 'node:test'
import { asksFor, asksForSteps, kindOf, latestTask, numbered, partOf, planOf, progressOf, refreshed, shares, stagesOf, taskSearches, underWay } from '../src/taskSteps.ts'

const step = (id, state, extra = {}) => ({
  id, title: 'Title ' + id, kind: 'analysis', question: 'q', why: '', state, ...extra,
})
const chat = (state = 'running') => [
  { id: 'old', plan: {} },
  {
    id: 'root',
    plan: {
      generated: { kind: 'task' },
      task: {
        state,
        steps: [
          step('s1', 'done', { turn: 'a', past: ['stopped'] }),
          step('s4', 'skipped'),
          step('s2', 'running', { turn: 'b' }),
          step('s3', 'pending'),
        ],
        notes: [],
      },
    },
  },
  { id: 'stopped', plan: { task: { root: 'root', step: 's1' }, generated: {} } },
  { id: 'a', plan: {} },
  { id: 'b', plan: { task: { root: 'root', step: 's2' }, generated: {} } },
  { id: 'n', plan: { task: { root: 'root' }, generated: { kind: 'next' } } },
  { id: 'r', plan: { task: { root: 'root', step: 'report' }, generated: { kind: 'report' } } },
]

test('places each question of a task', () => {
  const turns = chat()
  const part = (id) => partOf(turns.find((t) => t.id === id), turns)
  assert.equal(part('old'), undefined)
  assert.equal(part('root'), undefined)
  // A search loses its own link, so the plan decides.
  assert.deepEqual([part('a').n, part('a').title], [1, 'Title s1'])
  assert.deepEqual([part('stopped').n, part('stopped').root], [1, 'root'])
  // Skipped steps have no number.
  assert.equal(part('b').n, 2)
  assert.equal(part('n').kind, 'next')
  assert.equal(part('r').kind, 'report')
})

test('knows whether a task still runs', () => {
  assert.equal(underWay(chat())?.id, 'root')
  assert.equal(underWay(chat('paused')), undefined)
  assert.equal(underWay([{ id: 'x', plan: {} }]), undefined)
  assert.equal(latestTask(chat('done')).id, 'root')
  const task = planOf(chat()[1])
  assert.equal(planOf(chat()[4]), undefined)
  assert.equal(progressOf(task), '1 of 3 steps finished')
  assert.deepEqual(numbered(task).map((s) => s.n), [1, undefined, 2, 3])
})

test('an open question asks for several steps and a specific one does not', () => {
  for (const text of [
    'Explore this pain dataset and tell me what matters',
    'What drives fatigue in these patients?',
    'What does this dataset say about survival in arm B?',
    'Which cytokines differ between groups, and what do published studies say about them?',
    'Did the score change? Does it depend on age?',
    'Give me a full analysis of this trial',
    'Investigate whether batch explains the difference',
    'Which conditions differ, and is it the sequencing run? Work in steps.',
    'Work out in steps which genes respond to interferon',
    'Do this in four steps and explain each one',
    'Which genes respond? Compare them with published work.',
    'Which proteins differ between psoriasis and healthy skin, and what do the clearest ones normally do?',
    'Which markers respond, how strongly, and what are they known to do?',
    'Does metformin lower CRP in these patients, and which registered trials have tested it for inflammation?',
    'Which genes change here, and is there a public dataset where I could check this again?',
  ])
    assert.ok(asksForSteps(text), text)
  for (const text of [
    'Does change differ by arm? Use a Welch t-test',
    'Fit a four-parameter logistic curve and report the EC50',
    'Compare IL-6 between arms with a Mann-Whitney test and then plot it',
    'Plot survival by arm with a log-rank test',
    'How many patients are in each group?',
    'Plot viability for a dose that was raised in steps of 5 mg',
    'Compare the published dose with the measured dose',
    'Compare the arms and say what the drug does to blood pressure',
    'Compare the arms and show what you do with missing values',
  ])
    assert.ok(!asksForSteps(text), text)
})

test('says which tables a step reads and saves', () => {
  assert.equal(shares(step('s1', 'pending')), '')
  assert.equal(shares(step('s1', 'pending', { saves: 'people.csv' })), 'Saves people.csv for later steps')
  assert.equal(shares(step('s1', 'done', { saves: 'people.csv' })), 'Saved people.csv for later steps')
  assert.equal(shares(step('s1', 'done', { saves: 'people.csv', saved: false })), 'Could not save people.csv for later steps')
  assert.equal(shares(step('s1', 'failed', { saves: 'people.csv' })), '')
  const from = [{ name: 'people.csv', step: 1 }, { name: 'visits.csv', step: 2 }]
  assert.equal(shares(step('s3', 'done', { from })), 'Reads people.csv from step 1 and visits.csv from step 2')
})

test('a lookup names its database and what it sends there', () => {
  const lookup = { kind: 'lookup', database: 'UniProt', names: ['IL6', 'CXCL8'] }
  assert.equal(kindOf(lookup), 'UniProt lookup')
  assert.equal(kindOf({ kind: 'literature' }), 'PubMed search')
  assert.equal(asksFor(lookup), 'Looks up IL6, CXCL8')
  assert.equal(asksFor({ ...lookup, names: [] }), 'Chooses the names from earlier results')
  assert.equal(asksFor({ ...lookup, names: [], state: 'skipped' }), '')
  assert.equal(asksFor({ kind: 'analysis' }), '')
  // An analysis says which values it waits for, until it has them.
  const analysis = { kind: 'analysis', needs: ['smallest useful gain', 'usual dose'] }
  assert.equal(asksFor(analysis), 'Takes from the papers: smallest useful gain; usual dose')
  assert.equal(asksFor({ ...analysis, values: [{ what: 'usual dose', value: '5 mg' }] }), '')
  assert.equal(asksFor({ ...analysis, state: 'skipped' }), '')
})

test('the approval lists only databases that a task can read', () => {
  const tools = ['Web search', 'UniProt', 'PubMed', 'NIH RePORTER', 'GEO'].map((name) => ({ name }))
  assert.deepEqual(taskSearches(tools), ['PubMed', 'GEO', 'UniProt'])
  assert.deepEqual(taskSearches([{ name: 'Web search' }]), [])
})

test('follows several steps at once', () => {
  const turns = chat()
  const task = planOf(turns[1])
  task.steps[3].state = 'running'
  assert.equal(progressOf(task), '1 of 3 steps finished · 2 running')
  turns[1].status = 'complete'
  turns[4] = { ...turns[4], status: 'running', stage: 'Writing the program' }
  turns.push({ id: 'c', status: 'running', plan: {}, stage: 'Checking the result' }, { id: 'd', status: 'running', plan: {} })
  assert.deepEqual(stagesOf(turns, 'b', 'Reading the files'), {
    b: 'Reading the files', c: 'Checking the result', d: 'Waiting to start',
  })
  // Without news from the followed run, the last known stage is shown.
  assert.equal(stagesOf(turns, 'b', '').b, 'Writing the program')
  assert.deepEqual(stagesOf(chat(), undefined, 'x'), {})
})

test('a refresh keeps the text that arrives live', () => {
  const old = [{ id: 'a', status: 'running', answer: 'Long text', plan: {} }, { id: 'b', status: 'running', answer: '', plan: {} }]
  const found = [
    { id: 'a', status: 'running', answer: 'Long', plan: { task: { root: 'r' } } },
    { id: 'b', status: 'complete', answer: 'Done', plan: {} },
    { id: 'c', status: 'running', answer: '', plan: {} },
  ]
  const next = refreshed(old, found, 'a')
  assert.equal(next[0].answer, 'Long text')
  assert.deepEqual(next[0].plan, { task: { root: 'r' } })
  assert.deepEqual([next[1].answer, next[2].id], ['Done', 'c'])
  // A run that has ended on the server is replaced as a whole.
  assert.equal(refreshed(old, [{ ...found[0], status: 'complete' }], 'a')[0].answer, 'Long')
  assert.equal(refreshed(old, found, undefined)[0].answer, 'Long')
})
