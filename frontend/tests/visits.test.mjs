import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import { correlate } from '../src/correlation.ts'
import { scatterPlot } from '../src/scatter.ts'
import {
  hash,
  restoreVisit,
  visitSelection,
  projectVisits,
  participantPlot,
  repeatSample,
} from '../src/visits.ts'

const input = await readDataset(new File([repeatSample], 'private-name.csv'))
const data = correlate(input, 1, 2, 'common', '', '')
const projection = projectVisits(input, data, 0)
const result = {
  means: [
    [1, 3, 70 / 3, 217 / 3],
    [2, 2, 40, 71],
    [3, 3, 137 / 3, 60],
    [4, 3, 140 / 3, 56],
    [5, 2, 58, 55],
    [6, 2, 64, 47.5],
  ],
  pooled: [0.5729098638494088, 0.5785714285714285],
  participants: [-0.9164359373824336, -1],
}

test('only numbered complete measurements enter the approved projection', async () => {
  assert.deepEqual(projection.visits, [
    [1, 7, 13],
    [2, 8],
    [3, 9, 14],
    [4, 10, 15],
    [5, 11],
    [6, 12],
  ])
  assert.doesNotMatch(projection.data, /P0|private|participant|survey|NA/i)
  assert.equal(
    await hash(projection.data),
    '4f7ef8052968e720594ff960ce4eeda431301fbbb3733ddf4d2ff765a3dba74d',
  )
})

test('pilot independently agrees with the SciPy reference and preserves shared axes', () => {
  const plot = participantPlot(data, result, projection.visits)
  assert.ok(data.report.pearson > 0 && plot.report.pearson < 0)
  assert.equal(plot.report.observed, 6)
  const a = scatterPlot(data, 85),
    b = scatterPlot(plot, 85, data.points)
  assert.deepEqual(a.xTicks, b.xTicks)
  assert.deepEqual(a.yTicks, b.yTicks)
})

test('reject changed denominators, nonfinite values and coefficient disagreements', () => {
  for (const patch of [
    { means: result.means.slice(1) },
    { means: [[1, 4, 1, 1], ...result.means.slice(1)] },
    { means: [[1, 3, NaN, 1], ...result.means.slice(1)] },
    { pooled: [0, 0] },
    { participants: [null, null] },
  ])
    assert.throws(() => participantPlot(data, { ...result, ...patch }, projection.visits))
})

test('participant IDs are required for every paired visit and cannot be either axis', () => {
  const copy = structuredClone(input)
  copy.rows[0][0] = 'NA'
  assert.throws(() => projectVisits(copy, data, 0), /row 1/)
  assert.throws(() => projectVisits(input, data, 2), /separate/)
  copy.rows.forEach((r, i) => (r[0] = String(i)))
  assert.throws(() => projectVisits(copy, data, 0), /repeated/)
})

test('recover only a completed job with matching file, input, program and results', async () => {
  const run = {
    key: 'd'.repeat(32),
    state: 'completed',
    finished: 123,
    table: input.sha256,
    pairs: data.points.length,
    selection: visitSelection(input, data, 0),
    output: result,
    profile: { script: await hash('test'), code: 'test' },
    sha256: await hash(projection.data),
  }
  const restored = await restoreVisit(input, run)
  assert.deepEqual(restored.data, data)
  assert.equal(restored.artifact.job, run.key)
  for (const mismatch of [
    { table: 'new' },
    { sha256: 'different' },
    { profile: { ...run.profile, code: 'modified' } },
    { state: 'running' },
    { pairs: 14 },
    { output: { ...result, participants: [0, 0] } },
  ]) {
    await assert.rejects(restoreVisit(input, { ...run, ...mismatch }))
  }
  const changed = await readDataset(
    new File([repeatSample.replace('P01', 'P07')], 'private-name.csv'),
  )
  await assert.rejects(restoreVisit(changed, run))
})
