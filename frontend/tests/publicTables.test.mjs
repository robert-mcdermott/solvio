import test from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import { calculate } from '../src/dataPlans.ts'
import {
  checkSnapshot,
  matches,
  datasetIntent,
  proposedTable,
  publicBundle,
  replayPublic,
  localSuggestion,
} from '../src/publicTables.ts'
import { hash } from '../src/visits.ts'

const csv = 'width,height\n1,2\n3,4\n'
const sha256 = await hash(csv)
const source = {
  id: 'demo',
  version: 'v1',
  attribution: 'Example authors',
  license: 'CC0',
  url: 'https://example.org/demo.csv',
  rows: 2,
  fields: [
    { id: 'c1', label: 'width', kind: 'number' },
    { id: 'c2', label: 'height', kind: 'number' },
  ],
  csvSha256: sha256,
  columns: 2,
  header: '',
  mode: 'review',
  sha256,
}
const result = { source, csv, sha256, retrieved: '2026-12-10T00:00:00Z' }
test('A verified snapshot opens the exact bytes used for replay', async () => {
  const file = await checkSnapshot(result, source)
  assert.equal(file.name, 'demo.csv')
  assert.equal(await file.text(), csv)
  const adjusted = { ...source, sha256: 'raw', header: 'width,height' }
  assert.equal(await (await checkSnapshot({ ...result, source: adjusted }, adjusted)).text(), csv)
})
test('Approvals and imports reject changes in destination, version, limits, schema or bytes', async () => {
  for (const patch of [
    { url: 'https://example.org/other' },
    { version: 'v2' },
    { mode: 'restricted' },
  ]) {
    assert.equal(matches({ ...source, ...patch }, source), false)
    await assert.rejects(checkSnapshot({ ...result, source: { ...source, ...patch } }, source))
  }
  for (const patch of [{ csv: csv.replace('1', '9') }, { sha256: 'bad' }, { retrieved: 'unknown' }])
    await assert.rejects(checkSnapshot({ ...result, ...patch }, source))
  for (const patch of [
    { rows: 1 },
    { columns: 3 },
    { header: 'bad,header' },
    { sha256: 'wrong' },
  ]) {
    const changed = { ...source, ...patch }
    await assert.rejects(checkSnapshot({ ...result, source: changed }, changed))
  }
})

test('Data chat entry prefers explicit requests and avoids literature and unrelated chat', () => {
  const items = [{ id: 'penguins' }, { id: 'iris' }]
  for (const text of [
    'Find a public dataset for plant measurements',
    'Load the Iris and penguins datasets',
  ])
    assert.deepEqual(datasetIntent(text, items), { id: '' })
  assert.deepEqual(
    datasetIntent('Use the Iris dataset and compare petal length by species', items),
    { id: 'iris' },
  )
  assert.deepEqual(
    datasetIntent('Plot flipper_length_mm versus body_mass_g for Palmer penguins', items),
    { id: 'penguins' },
  )
  for (const text of [
    'Find papers on the Iris dataset',
    'Do not download the iris dataset',
    'What is a penguin?',
    'Fetch https://example.org/iris.csv',
    'Compare eye color and iris pigmentation',
  ])
    assert.equal(datasetIntent(text, items), undefined)
  assert.equal(datasetIntent('Get the iris dataset', []), undefined)
})

test('Planner uses one approved source and a checked selection', () => {
  const analysis = { operation: 'scatter', x: 'c1', y: 'c2', missing: 'blank' }
  const request = { dataset: 'demo', version: 'v1', analysis }
  const { item, plan } = proposedTable(request, [source])
  assert.equal(item, source)
  assert.equal(plan.x, 'c1')
  assert.equal(localSuggestion('Plot height versus width', source).plan.x, 'c1')
  assert.equal(localSuggestion('Load the demo dataset', source), undefined)
  assert.equal(proposedTable({ ...request, analysis: null }, [source]).plan, undefined)
  for (const change of [
    { dataset: 'other' },
    { version: 'old' },
    { analysis: { ...analysis, y: 'c4' } },
    { url: 'other' },
    { analysis: { ...analysis, code: 'x' } },
  ])
    assert.throws(() => proposedTable({ ...request, ...change }, [source]))
})

test('Replay verifies registered bytes, uses fresh results and never imports saved links', async () => {
  const table = await readDataset(await checkSnapshot(result, source))
  const settings = {
    operation: 'summary',
    x: 'c1',
    y: null,
    missing: 'blank',
    unit: 'cm',
    yUnit: '',
  }
  const value = calculate(table, settings)
  const saved = JSON.parse(publicBundle(result, value, { width: 85, palette: 'teal' }))
  assert.ok(!JSON.stringify(saved).includes('example.org'))
  const replay = (data, items = [source]) =>
    replayPublic(new File([JSON.stringify(data)], 'replay.json'), items)
  assert.equal(saved.citation.license, 'CC0')
  assert.equal(saved.citation.attribution, 'Example authors')
  const restored = await replay({
    ...saved,
    citation: { reference: 'https://example.com' },
    url: 'https://example.com',
  })
  assert.deepEqual(restored.session.replay.plan, settings)
  assert.equal(restored.session.replay.verification.matched, true)
  assert.equal(restored.session.snapshot.source.url, source.url)
  await assert.rejects(replay(saved, []))
  await assert.rejects(replay({ ...saved, version: 'other' }))
  const forged = csv.replace('1', '9')
  await assert.rejects(replay({ ...saved, csv: forged, sha256: await hash(forged) }))
  saved.analysis.distribution[0].count = 9999
  const checked = (await replay(saved)).session.replay
  assert.equal(checked.verification.matched, false)
  assert.deepEqual(checked.result.report, value.report)
})

test('All four browser methods restore without a fetch and keep figure settings', async (t) => {
  t.mock.method(globalThis, 'fetch', () => {
    throw Error('unexpected download')
  })
  const data = 'width,height,group\n1,2,A\n3,4,B\n4,6,B\n2,3,A\n5,NA,A\n'
  const digest = await hash(data)
  const item = {
    ...source,
    rows: 5,
    columns: 3,
    sha256: digest,
    csvSha256: digest,
    fields: [...source.fields, { id: 'c3', label: 'group', kind: 'label' }],
  }
  const snapshot = { ...result, source: item, csv: data, sha256: digest }
  const table = await readDataset(await checkSnapshot(snapshot, item))
  const figure = { width: 85, palette: 'mono' }
  for (const [operation, x, y] of [
    ['summary', 'c1', null],
    ['counts', 'c3', null],
    ['groups', 'c1', 'c3'],
    ['scatter', 'c1', 'c2'],
  ]) {
    const plan = { operation, x, y, unit: '', yUnit: '', missing: 'common' }
    const analysis = calculate(table, plan)
    const file = new File([publicBundle(snapshot, analysis, figure)], 'saved.json')
    const { session } = await replayPublic(file, [item])
    assert.deepEqual(session.replay.plan, plan)
    assert.equal(session.replay.verification.matched, true)
    if (y) assert.deepEqual(session.replay.figure, figure)
  }
  assert.equal(globalThis.fetch.mock.callCount(), 0)
})
