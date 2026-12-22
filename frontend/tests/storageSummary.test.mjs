import assert from 'node:assert/strict'
import test from 'node:test'
import { storagePlan, storageSnapshot } from '../src/storageSummary.ts'

test('storage routing handles natural questions, exact paths, and optional browser calculations', () => {
  const plan = (q) => storagePlan('object.h5', 100, q, true)
  assert.equal(plan('What datasets are in this table?').field, null)
  assert.equal(plan('Inspect this table').field, null)
  assert.equal(plan('Show me a histogram of /data/signal in this table').field, '/data/signal')
  assert.equal(plan('Summarize dataset "/data/X" in this table').field, '/data/X')
  assert.equal(plan('Check the header of this table'), undefined)
  assert.equal(storagePlan('lab.tsv.gz', 4e6, 'Mean of SCORE in this table', true).field, 'SCORE')
  assert.equal(
    storagePlan('tiny.csv', 10, 'Plot a histogram of score in this table', true),
    undefined,
  )
  assert.equal(
    storagePlan('tiny.csv', 10, 'Plot a histogram of score in this table from storage', true).field,
    'score',
  )
  assert.throws(
    () => storagePlan('tiny.csv', 10, 'Inspect this table without downloading', false),
    /No file was downloaded/,
  )
  assert.throws(() => storagePlan('data.parquet', 10, 'Inspect this table', false), /Podman/)
  assert.throws(() => plan('Find differences by trial arm in this table'), /one exact/)
})

test('a summary must match the complete selection and file version', () => {
  const source = { id: 'id', sha256: 'a'.repeat(64), number: 3, name: 'data.h5' }
  const target = { format: 'hdf5', field: '/counts' }
  const environment = {
    numpy: '2',
    pyarrow: '24',
    h5py: '3',
    script: 'c'.repeat(64),
    lock: 'd'.repeat(64),
  }
  const stats = { edges: [2, 2], bins: [2], sd: 0, mean: 2, observed: 2, missing: 1, zeros: 0 }
  const report = {
    image: 'b'.repeat(64),
    environment,
    result: {
      plan: { ...target, size: 123, sha256: source.sha256 },
      fields: [{ name: '/counts', kind: 'numeric', shape: [3] }],
      stats,
    },
  }
  const result = storageSnapshot(report, source, 123, target)
  assert.equal(result.inspection.number, 3)
  assert.equal(result.chart.rows[0].value, 2)
  assert.match(result.text, /Missing 1/)
  assert.throws(() => storageSnapshot(report, source, 122, target))
  assert.throws(() => storageSnapshot(report, source, 123, { ...target, field: '/other' }))
  stats.bins[0]++
  assert.throws(() => storageSnapshot(report, source, 123, target))
})
