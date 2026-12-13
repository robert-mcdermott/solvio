import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { test } from 'node:test'
import { fitPayload, fitProgram } from '../browser-python/fit-program.mjs'
import { readDataset } from '../src/dataset.ts'
import { schema } from '../src/dataPlans.ts'
import {
  fitPlan,
  prepareFit,
  checkOutput,
  diagnosticsCsv,
  runFit,
  suggestFit,
  wantsFit,
} from '../src/fit.ts'

const load = (rows) => readDataset(new File(['Name,Month,Score\n' + rows], 'private.csv'))
const table = await load('private,1,3\nsecret,2,NA\nredacted,3,7\nprivate,4,9\nother,,\n')
const plan = {
  operation: 'ols',
  x: 'c2',
  y: 'c3',
  missing: 'common',
  xScale: 'linear',
  yScale: 'linear',
}
const review = prepareFit(table, plan)
const fields = schema(table)
const runtime = { digest: 'f'.repeat(64), python: '3.14.2', version: '314.0.8' }
function native({ source, input }) {
  return JSON.parse(
    execFileSync('uv', ['run', '--offline', '--no-project', 'python', '-I', '-c', source], {
      input,
      encoding: 'utf8',
    }),
  )
}
test('fit proposals constrain columns, method, scales and program text', () => {
  const question = 'Fit a line for Score versus Month. Treat NA as missing.'
  assert.ok(wantsFit(question))
  assert.ok(wantsFit('Fit a robust line for log10(Score) versus Month'))
  assert.deepEqual(suggestFit(question, fields), plan)
  assert.deepEqual(fitPlan(plan, fields), plan)
  assert.deepEqual(suggestFit('Fit a line', fields), plan)
  const robust = { ...plan, operation: 'theil_sen', yScale: 'log10' }
  assert.deepEqual(suggestFit('Fit a robust line for log10(Score) versus Month', fields), robust)
  const previous = { ...plan, operation: 'scatter', unit: '', yUnit: '' }
  assert.deepEqual(suggestFit('Change X to log10', fields, previous, robust), {
    ...robust,
    xScale: 'log10',
  })
  assert.deepEqual(suggestFit('Use both axes linear', fields, previous, robust), {
    ...robust,
    yScale: 'linear',
  })
  assert.equal(suggestFit('robust fit', fields, undefined, plan).operation, 'theil_sen')
  for (const patch of [
    { code: 'unsafe' },
    { x: 'c1' },
    { y: 'c2' },
    { y: 'c4' },
    { missing: 'skip' },
    { operation: 'linear' },
    { yScale: 'log10(x)' },
  ])
    assert.throws(() => fitPlan({ ...plan, ...patch }, fields))
  assert.throws(() => fitProgram({ ...review.recipe, source: 'text' }))
  assert.throws(() => fitPayload('theil_sen', Array(301).fill([0, 1])))
  for (const pair of [[0, '2'], [Infinity, 0], [1], [1, 2, 3], [1e110, 3]])
    assert.throws(() => fitPayload('ols', [pair, pair, pair]))
  assert.doesNotMatch(review.source, /Name|Score|private|secret/)
  assert.equal(review.input, '[[1,3],[3,7],[4,9]]')
  assert.deepEqual(review.excluded, { missingXOnly: [], missingYOnly: [2], missingBoth: [5] })
})
test('reject missing, degenerate, excessive or nonpositive log inputs before launching Python', async () => {
  assert.throws(() => prepareFit(table, { ...plan, missing: 'blank' }), /row 2/)
  const data = await load('a,0,1\nb,0,2\nc,0,3\n')
  assert.throws(() => prepareFit(data, plan), /vary/)
  assert.throws(() => prepareFit(data, { ...plan, xScale: 'log10' }), /row 1/)
  const small = await load('a,1,2\nb,2,3\n')
  assert.throws(() => prepareFit(small, plan), /complete pairs/)
  assert.throws(
    () => prepareFit({ ...table, rows: Array(2001).fill(['a', '1', '2']) }, plan),
    /2000/,
  )
})
test('standalone least squares program reproduces line, residuals and original row indices', () => {
  const output = native(review)
  const stats = checkOutput(review, output)
  assert.deepEqual([stats.slope, stats.intercept, stats.rmse], [2, 1, 0])
  assert.match(diagnosticsCsv({ ...review, ...stats }), /4,4,9,9,0/)
  for (const patch of [
    { slope: 1 },
    { intercept: Infinity },
    { rmse: 1 },
    { x: [1, 2, 3] },
    { fitted: [3, 7, 10] },
    { residuals: [] },
  ]) {
    assert.throws(() => checkOutput(review, { ...output, ...patch }), /verify/)
  }
})
test('Theil–Sen skips tied predictors, tolerates one outlier and uses joint intercept', async () => {
  const data = await load('a,1,3\nb,1,3\nc,2,5\nd,3,7\ne,4,9\nf,5,81\n')
  const robust = prepareFit(data, { ...plan, operation: 'theil_sen' })
  const stats = checkOutput(robust, native(robust))
  assert.equal(stats.slope, 2)
  assert.equal(stats.intercept, 1)
  assert.equal(stats.diagnostics.at(-1).residual, 70)
  assert.ok(Math.abs(stats.rmse - 70 / Math.sqrt(6)) < 1e-12)
  assert.ok(native(prepareFit(data, plan)).slope > 2)
})
test('log axes and large offsets retain original inputs for replay', async () => {
  const data = await load('a,1,10\nb,10,1000\nc,100,100000\n')
  const logs = prepareFit(data, { ...plan, xScale: 'log10', yScale: 'log10' })
  const stats = checkOutput(logs, native(logs))
  assert.equal(stats.slope, 2)
  assert.equal(stats.intercept, 1)
  assert.match(diagnosticsCsv({ ...logs, ...stats }), /log10_x,log10_y/)
  assert.match(logs.input, /100000/)
  const shifted = prepareFit(
    await load('a,100000000001,1\nb,100000000002,3\nc,100000000003,5\n'),
    plan,
  )
  assert.equal(checkOutput(shifted, native(shifted)).slope, 2)
})
test('reviewed source and runtime must match before measurements leave the page', async () => {
  const output = native(review)
  const ready = { source: review.source, python: runtime.python, version: runtime.version }
  for (const patch of [
    { source: 'changed' },
    { version: 'stale' },
    { python: 'different' },
    { failed: true },
    {},
  ]) {
    const sent = []
    let stopped = false
    const worker = {
      postMessage(data) {
        sent.push(data)
        queueMicrotask(() =>
          this.onmessage({
            data: sent.length === 1 ? { ...ready, ...patch } : { output: JSON.stringify(output) },
          }),
        )
      },
      terminate() {
        stopped = true
      },
    }
    const pending = runFit(review, runtime, new AbortController().signal, () => worker)
    if (Object.keys(patch).length) {
      await assert.rejects(pending, /failed/)
      assert.deepEqual(sent, [review.recipe])
    } else {
      const result = await pending
      assert.equal(result.slope, 2)
      assert.deepEqual(sent, [review.recipe, JSON.parse(review.input)])
      assert.equal(result.programHash.length, 64)
    }
    assert.ok(stopped)
  }
})
test('changed input or script and cancellation cannot produce a result', async () => {
  for (const patch of [{ input: '[]' }, { source: 'x' }]) {
    await assert.rejects(
      runFit({ ...review, ...patch }, runtime, new AbortController().signal, () => assert.fail()),
      /Review/,
    )
  }
  const controller = new AbortController()
  let stopped = false
  await assert.rejects(
    runFit(review, runtime, controller.signal, () => ({
      postMessage() {
        controller.abort()
      },
      terminate() {
        stopped = true
      },
    })),
    { name: 'AbortError' },
  )
  assert.ok(stopped)
})
