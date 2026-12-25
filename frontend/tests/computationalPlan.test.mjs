import test from 'node:test'
import assert from 'node:assert/strict'
import {
  asksPlanner,
  planComputation,
  planningFields,
  planningGoal,
  planNotes,
} from '../src/computationalPlan.ts'
import { parseTable } from '../src/dataset.ts'
import { reproduce } from '../src/chatReplay.ts'

const question =
  'Choose an appropriate analysis to see whether score tracks dose, adjusting for age.'
const primary = { method: 'linear', outcome: 'c2', exposure: 'c3', adjust: ['c4'] }
const table = {
  ...parseTable(
    [
      'participant_id,score,dose,age,arm,email',
      ...Array.from({ length: 80 }, (_, i) => {
        const age = 20 + ((i * 7) % 31)
        return [
          i,
          (((i % 11) - 5) ** 2 + 0.04 * age + Math.sin(i * 1.8)).toFixed(6),
          i % 11,
          i === 11 ? '' : age,
          i % 3,
          i % 2 ? 'a' : 'b',
        ].join(',')
      }),
    ].join('\n'),
    ',',
  ),
  name: 'private-filename.csv',
  delimiter: ',',
  sha256: 'e'.repeat(64),
}
const run = (q, proposal, follow, input = table) =>
  planComputation(
    input,
    q,
    async (request) => (request.target === 'computation' ? proposal : follow(request)),
    () => {},
  )

test('selects an adjusted model then checks residual curvature without transferring rows or changing the primary fit', async () => {
  const requests = []
  const result = await planComputation(
    table,
    question,
    async (request) => {
      requests.push(request)
      return requests.length === 1 ? primary : { action: 'curvature' }
    },
    () => {},
  )
  assert.deepEqual(requests[0], {
    target: 'computation',
    question,
    columns: [
      { id: 'c2', label: 'score', kind: 'continuous' },
      { id: 'c3', label: 'dose', kind: 'continuous' },
      { id: 'c4', label: 'age', kind: 'continuous' },
      { id: 'c5', label: 'arm', kind: 'category' },
    ],
  })
  const { diagnostics } = result.run.planning
  assert.ok(diagnostics.includes('incomplete') && diagnostics.includes('curvature'))
  assert.deepEqual(requests[1], {
    target: 'refinement',
    family: 'linear',
    diagnostics,
    options: ['retain', 'compare', 'curvature'],
    question,
  })
  assert.equal(requests.length, 2)
  assert.equal(result.run.planning.action, 'curvature')
  assert.equal(result.run.settings.plan.patterns, 'curvature')
  const base = await run(question, primary, () => ({ action: 'retain' }))
  assert.deepEqual(result.figure.intervals[0], base.figure.intervals[0])
  assert.equal(result.figure.n, 79)
  await reproduce(table, result)
})
test('a failed or invalid follow-up keeps the checked fit but never masks cancellation', async () => {
  for (const fn of [
    () => {
      throw Error('Unavailable')
    },
    () => ({ action: 'interactions' }),
    () => ({ action: 'compare', code: 'x' }),
  ]) {
    const result = await run(question, primary, fn)
    assert.equal(result.run.planning.action, 'unavailable')
    assert.match(planNotes(result.run.planning), /Only the checked primary/)
    assert.equal(result.run.settings.plan.investigation, undefined)
  }
  await assert.rejects(
    run(question, primary, () => {
      throw new DOMException('Cancelled', 'AbortError')
    }),
    /Cancelled/,
  )
})
test('rejects unsupported designs and private instructions before model planning', async () => {
  assert.ok(asksPlanner(question))
  for (const q of [
    'Use R',
    'Run in Python',
    'among women',
    'paired measurements',
    'only patients over 50',
    'without using AI',
    'after treatment',
    'fit a spline',
    'estimate a causal effect',
    'use log10',
  ])
    assert.equal(planningGoal(question + ' ' + q), false, q)
  assert.throws(
    () => planningFields({ ...table, rows: [...table.rows, table.rows[0]] }),
    /repeated identifiers/,
  )
  await assert.rejects(run(question, primary, undefined, { ...table, sha256: null }), /unchanged/)
})
test('rejects switched roles, unknown IDs, unrequested variables, missing terms and executable output', async () => {
  for (const patch of [
    { outcome: 'c3', exposure: 'c2' },
    { exposure: 'c1' },
    { adjust: [] },
    { adjust: ['c4', 'c5'] },
    { method: 'logistic' },
    { code: 'x' },
  ]) {
    await assert.rejects(run(question, { ...primary, ...patch }), /full objective/)
  }
  await assert.rejects(run(question.replace('age', 'age and smoking'), primary), /full objective/)
  await assert.rejects(
    run('Choose a test to investigate the association.', {
      method: 'curve',
      outcome: 'c2',
      exposure: 'c3',
      adjust: [],
    }),
    /full objective/,
  )
})
test('an unadjusted curve uses built-in sensitivity checks and no extra model call', async () => {
  const result = await run('Does score vary with dose? Pick a suitable analysis.', {
    method: 'curve',
    outcome: 'c2',
    exposure: 'c3',
    adjust: [],
  })
  assert.equal(result.run.planning.action, 'automatic')
  assert.ok(result.figure.investigation)
  await reproduce(table, result)
})
test('never silently chooses an event for unknown binary labels', async () => {
  const data = {
    ...table,
    rows: table.rows.map((row, i) => row.map((v, j) => (j === 1 ? (i % 2 ? 'A' : 'B') : v))),
  }
  await assert.rejects(
    run(question, { ...primary, method: 'logistic' }, undefined, data),
    /counts as the event/,
  )
})
