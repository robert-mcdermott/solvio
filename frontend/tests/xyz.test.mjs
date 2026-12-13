import assert from 'node:assert/strict'
import test from 'node:test'
import { isScatterPrompt, normalize, camera, validRun } from '../src/xyz.ts'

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
