import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import {
  compareBootstrap,
  exportBootstrap,
  readBootstrapRecord,
  sameRuntime,
} from '../src/bootstrapReplay.ts'
import { describe, stageLabel, verifyRun } from '../src/bootstrap.ts'
import { readDataset } from '../src/dataset.ts'
import { draftSource } from '../src/pythonDraft.ts'
import { hash } from '../src/visits.ts'

const template = readFileSync(
  new URL('../../deploy/analysis/bootstrap.py', import.meta.url),
  'utf8',
)
const csv = 'label,before,after\nunselected,1,3\nmissing,927,NA\nother,2,6\n'
const table = await readDataset(new File([csv], 'demo.csv'))
const runtime = { version: '314.0.8', python: '3.14.2', digest: 'b'.repeat(64), bytes: 123 }
const profile = {
  mode: 'bootstrap',
  engine: 'pyodide',
  version: runtime.version,
  python: runtime.python,
  profile: runtime.digest,
  bootstrap: await hash(template),
}
const plan = { operation: 'paired_change', missing: 'common', x: 'c2', y: 'c3' }
const spec = await describe(table, plan, 'points', 17, template)
const original = {
  ...spec,
  key: 'c'.repeat(32),
  created: 123456,
  expires: null,
  state: 'completed',
  pairs: 2,
  table: table.sha256,
  profile,
  output: { included: 2, excluded: 1, estimate: 3, interval95: [2, 4] },
}
const entry = await verifyRun(table, original, template)
const legacy = { ...original, source: entry.source }
const read = (value, data = table) =>
  readBootstrapRecord(new File([JSON.stringify(value)], 'run.json'), data, template, runtime)

test('Old files and versioned exports restore the reviewed plan and numeric projection without execution', async () => {
  const exported = JSON.parse(exportBootstrap(entry, ''))
  assert.equal(exported.format, 'solvio.bootstrap.v1')
  for (const record of [legacy, exported]) {
    const { saved, plan: restored, review, source } = await read(record)
    assert.deepEqual(restored, plan)
    assert.deepEqual(review.spec, spec)
    assert.equal(saved.recordSha256, await hash(JSON.stringify(record)))
    assert.ok(sameRuntime(saved, runtime))
    assert.equal(source, draftSource(template, 'paired_change', 17))
    assert.equal(review.spec.sha256, await hash('[[1,3],[null,null],[2,6]]'))
  }
})

test('Check the exact original file, projection, counts, settings and bundled program', async () => {
  const changed = await readDataset(new File([csv.replace('unselected', 'changed')], 'demo.csv'))
  await assert.rejects(read(legacy, changed), /original table/)
  await assert.rejects(read(legacy, { ...table, sha256: null }), /original table/)
  const { selection, output } = legacy
  for (const patch of [
    { state: 'queued' },
    { format: 'other' },
    { key: 'not-a-run' },
    { table: 'x' },
    { sha256: 'a'.repeat(64) },
    { source: legacy.source + '\nprint(7)' },
    { profile: { ...profile, bootstrap: 'a'.repeat(64) } },
    { pairs: 1 },
    { output: { ...output, excluded: 9 } },
    { output: { ...output, estimate: '3' } },
    { output: { ...output, interval95: [4, 2] } },
    { output: { ...output, interval95: [null, 3] } },
    { output: { ...output, interval95: [1, 3, 5] } },
    { profile: { ...profile, engine: 'other' } },
    ...[
      { seed: 18 },
      { seed: -1 },
      { x: '1' },
      { x: 2 },
      { y: 999 },
      { operation: 'toString' },
      { operation: 'custom' },
      { missing: 'guess' },
      { script: 'b'.repeat(64) },
      { unit: '\n' },
      { unit: 'x'.repeat(51) },
    ].map((update) => ({ selection: { ...selection, ...update } })),
  ])
    await assert.rejects(read({ ...legacy, ...patch }))
})

test('Reject malformed, invalid UTF-8 and oversized files before replay', async () => {
  for (const file of [
    new File(['{'], 'x.json'),
    new File(['null'], 'x.json'),
    new File(['[]'], 'x.json'),
    new File([new Uint8Array([255])], 'x.json'),
    new File([JSON.stringify(legacy)], 'x.csv'),
    new File([' '.repeat(262145)], 'x.json'),
  ]) {
    await assert.rejects(readBootstrapRecord(file, table, template, runtime))
  }
})

test('Container imports change runtime and do not carry embedded figure code, images or extra inputs into replay', async () => {
  const { version, ...base } = profile
  for (const engine of ['docker', 'podman', undefined]) {
    const record = {
      ...legacy,
      profile: {
        ...base,
        engine,
        image: 'a'.repeat(64),
        python: '3.12.6',
        environment: { wheel: { name: 'seaborn' } },
      },
      output: { ...original.output, histogram: 'ignored-image' },
      figureSource: 'ignored-code',
      data: 'ignored-rows',
      comparison: { saved: { estimate: 100 } },
    }
    const restored = await read(record)
    assert.equal(restored.saved.engine, engine ?? 'podman')
    assert.equal(restored.saved.histogram, true)
    assert.equal(restored.saved.estimate, 3)
    assert.ok(!sameRuntime(restored.saved, runtime))
    assert.ok(!JSON.stringify(restored).includes('ignored-'))
  }
})

test('Detect any difference before rounding, distinguish a collapsed interval and retain both results', async () => {
  const { saved } = await read({
    ...legacy,
    output: { ...original.output, estimate: 3.000000000000001 },
  })
  assert.deepEqual(compareBootstrap(saved, original.output), {
    match: false,
    estimate: false,
    interval: true,
  })
  const reexport = JSON.parse(exportBootstrap({ ...entry, saved }, ''))
  assert.deepEqual(reexport.output, original.output)
  assert.equal(reexport.comparison.saved.estimate, saved.estimate)
  assert.equal(reexport.comparison.match, false)
  assert.equal((await read(reexport)).saved.estimate, 3)
  assert.ok(!JSON.stringify(reexport).includes('unselected'))
  assert.ok(!sameRuntime(saved, { ...runtime, digest: 'c'.repeat(64) }))
  assert.ok(!sameRuntime(saved, { ...runtime, python: '3.14.3' }))
  assert.ok(!sameRuntime(saved, { ...runtime, version: '314.0.9' }))
  const collapsed = { ...original.output, interval95: null }
  assert.ok(compareBootstrap(collapsed, collapsed).match)
  assert.ok(!compareBootstrap(original.output, collapsed).match)
  assert.ok(!compareBootstrap(collapsed, original.output).match)
  assert.ok(
    !compareBootstrap(original.output, { ...original.output, interval95: [2, 3.999999999999999] })
      .match,
  )
})

test('bootstrap progress distinguishes restored estimates from fresh calculations', () => {
  assert.equal(stageLabel({ state: 'completed' }), '')
  assert.match(stageLabel({ state: 'running', stage: 'estimate' }), /Step 1 of 2/)
  assert.equal(stageLabel({ state: 'failed', stage: 'histogram' }), 'Step 2 of 2 · Histogram')
  assert.match(stageLabel({ state: 'queued', stage: 'resume_histogram' }), /from checkpoint/)
  assert.match(stageLabel({ state: 'completed', stage: 'resume_histogram' }), /Estimate restored/)
  assert.equal(stageLabel({ state: 'completed', stage: 'histogram' }), '2 of 2 stages complete')
})

test('chat interval retains aggregate results and excludes original rows and run metadata', async () => {
  const { intervalFigure } = await import('../src/intervalFigure.ts')
  const { recallSource } = await import('../src/chartRecall.ts')
  const { selectedValue } = await import('../src/chatFigures.ts')
  const figure = intervalFigure({
    profile: { engine: 'docker', image: 'private' },
    selection: {
      operation: 'paired_change', missing: 'common', seed: 23, unit: 'm', table: 'private',
    },
    output: { estimate: -3, included: 12, excluded: 2, interval95: [-4, -1], histogram: 'private' },
    data: 'private',
  }, 'Post − pre')
  assert.doesNotMatch(JSON.stringify(figure), /private/)
  assert.match(selectedValue({}, figure, 0).detail, /Mean paired change · Post − pre · -3 m/)
  assert.match(selectedValue({}, figure, 1).detail, /12 complete · 2 excluded .*seed 23 · docker/)
  const turn = { id: 'i', plan: { savedAnalysis: true }, status: 'complete', attachment: { chart: {}, figure } }
  assert.equal(recallSource([turn], undefined, 'Show my bootstrap interval plot again').turn.id, 'i')
})
