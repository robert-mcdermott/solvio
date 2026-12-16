import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  contrast,
  exampleSchedule,
  visitGrid,
  parseDays,
  studyExample,
  longitudinalRequest,
} from '../src/longitudinal.ts'
import { incompatible } from '../src/measurementComparison.ts'
import { parseTable } from '../src/dataset.ts'
import { measurementRequest, pairCounts } from '../src/measurementData.ts'

const table = parseTable(studyExample, ',')
const grid = (source = table, options = {}) =>
  visitGrid(source, 'Participant', 'Study day', { ...exampleSchedule, ...options })
const withRows = (...rows) => ({ ...table, rows: [...table.rows, ...rows] })

test('multi-visit requests stay separate from paired outcomes and literature', () => {
  assert.ok(measurementRequest('Run a longitudinal analysis'))
  assert.ok(longitudinalRequest('Plot participant trajectories across visits'))
  assert.equal(longitudinalRequest('Run a paired change workflow'), false)
  assert.equal(measurementRequest('Find longitudinal studies of fatigue'), false)
})
test('visit mapping preserves observed days and distinguishes absent visits from missing scores', () => {
  const g = grid()
  assert.equal(g.tracks.length, 16)
  assert.equal(g.outside, 1)
  assert.equal(g.tracks[6][1], null)
  assert.deepEqual(g.tracks[1][2], { day: 56, score: null })
  assert.deepEqual(g.tracks[8][3], { day: 87, score: 40 })
  assert.deepEqual(g.tracks[4][2], { day: 53, score: 33 })
  assert.deepEqual(pairCounts(contrast(g)), {
    included: 11,
    missingBaseline: 1,
    missingFollowup: 4,
    missingBoth: 0,
  })
  assert.equal(pairCounts(contrast(grid(table, { target: 28 }))).included, 13)
  assert.doesNotMatch(JSON.stringify(g), /P01|P02/)
})
test('out-of-order rows, distinct participants, zero and out-of-window rows', () => {
  const g = grid({
    ...table,
    rows: [
      ['id1', '85', '3'],
      ['id2', '12', '999'],
      [' id1 ', '0', '0'],
    ],
  })
  assert.equal(g.outside, 1)
  assert.deepEqual(contrast(g), [[0, 3], 'missingBoth'])
  assert.doesNotMatch(JSON.stringify(g), /999/)
})
test('reject repeats including blank scores, conflicting windows and malformed rows', () => {
  assert.throws(() => grid(withRows(['P01', '27', 'NA'])), /duplicate/)
  assert.throws(() => grid(withRows(['NA', '121', '4'])), /Missing participant/)
  assert.throws(() => grid(withRows(['PX', 'NA', '4'])), /whole study day/)
  assert.throws(() => grid(withRows(['PX', '0', 'bad'])), /finite decimal/)
  assert.throws(() => grid(table, { tolerance: 14 }), /overlap/)
  assert.throws(() => grid(table, { target: 1 }), /follow-up/)
  assert.throws(() => visitGrid(table, 'Participant', 'Participant', exampleSchedule), /separate/)
  for (const list of ['0,2', '0, ,3', '0,2,1', '1,2,3', '0,1,1', '0,1,36501', '0,1,2.2'])
    assert.deepEqual(parseDays(list), [])
})
test('comparisons require identical timing and contrast definitions', () => {
  const run = (schedule) => ({ spec: { paired: { longitudinal: { schedule } } } })
  for (const change of [
    { tolerance: 0 },
    { target: 28 },
    { days: [0, 56, 84] },
    { endpoint: 'Other' },
  ]) {
    assert.match(
      incompatible(run(exampleSchedule), run({ ...exampleSchedule, ...change })),
      /windows/,
    )
  }
})
