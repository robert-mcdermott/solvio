import assert from 'node:assert/strict'
import test from 'node:test'
import { plotFollowup, isScatterPrompt, normalize, camera, validRun } from '../src/xyz.ts'

test('Recognize no-file synthetic 3D prompts and preserve ordinary chat', () => {
  for (const prompt of [
    'I want you to generate 500 random x, y, z coordinated and plot them in a 3D scatter plot.',
    'Plot random XYZ points',
    'Simulate a three-dimensional scatterplot',
  ])
    assert.ok(isScatterPrompt(prompt))
  for (const prompt of [
    'Explain how to generate a random 3D plot',
    'plot a random 2D sample',
    '3D scatter plot of my dataset',
    'find papers on 3D random scatter plots',
  ])
    assert.ok(!isScatterPrompt(prompt))
})
test('Independent scaling handles constant axes, camera preserves depth and rotates', () => {
  const { positions } = normalize([
    [3, 1, 8],
    [3, 9, 2],
  ])
  assert.deepEqual(positions, [
    [0, -1, 1],
    [0, 1, -1],
  ])
  assert.equal(camera(0, 0)([0, 0, 0]).x, 300)
  assert.ok(camera(0, 0)([0, -1, 0]).depth > camera(0, 0)([0, 1, 0]).depth)
  assert.equal(camera(90, 0)([0, 1, 0]).x, 186)
  assert.equal(camera(0, 0)([0, 0, 1]).y, 103)
})
test('Only matching bounded finite XYZ results are displayed', () => {
  const run = {
    state: 'completed',
    selection: { seed: 42 },
    pairs: 2,
    profile: { mode: 'scatter' },
    sha256: 'abc',
    output: {
      seed: 42,
      sha256: 'abc',
      points: [
        [0, 1, 2],
        [1, 2, 3],
      ],
    },
  }
  assert.ok(validRun(run, 'abc'))
  assert.ok(!validRun(run, 'def'))
  assert.ok(!validRun({ ...run, pairs: 3 }, 'abc'))
  assert.ok(!validRun({ ...run, selection: { seed: 5 } }, 'abc'))
  for (const bad of [
    [0, 0, Infinity],
    [1, 0],
    ['3', 0, 0],
  ])
    assert.ok(!validRun({ ...run, output: { ...run.output, points: [bad, bad] } }, 'abc'))
})

const plot = {
  id: 'plot',
  route: 'default',
  status: 'complete',
  mode: 'chat',
  question: 'Plot 500 random XYZ points',
  plan: { scatter: true, scatterCode: 'initial draft' },
}
const request = 'make the data points Guassian distributed rather than purely random.'
const missed = {
  ...plot,
  id: 'change',
  question: request,
  plan: {},
  answer: 'untrusted prose and code',
}
const retry = { ...missed, id: 'retry', question: 'run the code so I can see the plot' }
const follow = (text, turns = [plot]) => plotFollowup(text, turns, 'default')

test('Follow-ups anchor edits and short reruns to the most recent plot in the same chat', () => {
  for (const text of [
    request,
    'Use Gaussian instead',
    'Use a normal distribution',
    'set the seed to 71',
    'Make it 2,000 points',
    'change only the x axis to uniform',
  ]) {
    assert.deepEqual(follow(text), { turn: plot.id, action: 'edit', change: undefined })
  }
  for (const text of [
    retry.question,
    'run it',
    'please render the new plot',
    'Can you execute the code?',
    'show me the plot again',
  ]) {
    assert.equal(follow(text).action, 'rerun')
  }
  assert.deepEqual(follow('run it', [plot, missed, retry]), {
    turn: plot.id,
    action: 'edit',
    change: missed,
  })
  const measured = { ...missed, plan: { window: { kept: 1 } } }
  assert.equal(follow('run it', [plot, measured]).change, measured)
  assert.equal(
    follow('run it', [plot, { ...measured, plan: { fresh: true, window: { kept: 0 } } }]),
    undefined,
  )
  const latest = { ...plot, id: 'latest' }
  assert.deepEqual(follow('run it', [plot, missed, retry, latest]), {
    turn: 'latest',
    action: 'rerun',
    change: undefined,
  })
})
test('Keep new plots and unrelated questions separate, without crossing context boundaries', () => {
  for (const text of [
    'Explain a Gaussian distribution',
    'Use normal saline',
    'How do I change the seed?',
    'Run the uploaded file',
    'generate a new 3D scatter plot with 200 points',
    plot.question,
    'run my analysis',
    'run the code in my file',
  ])
    assert.equal(follow(text), undefined)
  for (const patch of [
    { route: 'other' },
    { status: 'failed' },
    { mode: 'research' },
    { attachment: {} },
    { question: 'What is the time?' },
    { plan: { policy: 'x' } },
  ]) {
    assert.equal(follow('run it', [plot, { ...missed, ...patch }]), undefined)
  }
  assert.equal(follow('run it', []), undefined)
})
