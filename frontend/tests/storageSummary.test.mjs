import { modelPlan } from '../src/storedQuestions.ts'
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

test('worksheets and storage models are selected from the research question', () => {
  const file = ['scores.xlsx']
  const books = ['scores.xlsx', 'people.tsv.gz']
  assert.equal(storagePlan(file[0], 1000, 'What sheets are in this table?', true).field, null)
  assert.equal(
    storagePlan(file[0], 1000, 'Mean of score in this table on sheet "Visit data"', true).sheet,
    'Visit data',
  )
  const fit = modelPlan(
    books,
    'Join this table and this table on id and regress score on age adjusting for bmi on sheet "Visit data"',
  )
  assert.deepEqual(fit, {
    key: 'id',
    method: 'regression',
    field: 'score',
    predictors: ['age', 'bmi'],
    sheet: 'Visit data',
    format: 'xlsx',
  })
  assert.equal(modelPlan(file, 'Compare score by arm in this table').method, 'groups')
  assert.equal(
    modelPlan(['lab.parquet'], 'What is the correlation between age and score in this table?')
      .method,
    'correlation',
  )
  assert.equal(
    modelPlan(['lab.h5'], 'Correlate /assay/a with /assay/b in this table').field,
    '/assay/a',
  )
  assert.equal(
    modelPlan(['lab.csv'], 'Regress score on age in this table from storage').field,
    'score',
  )
  assert.equal(
    modelPlan(books, 'Regress score on age in this table and this table').discover,
    'resolve',
  )
  assert.equal(
    modelPlan(file, 'Fit logistic regression of score on age in this table').family,
    'logistic',
  )
  assert.equal(
    modelPlan(file, 'Run a weighted regression of score on age in this table'),
    undefined,
  )
  assert.throws(
    () => modelPlan(books, 'Join this table and this table by id and correlate id with age'),
    /join key/,
  )
})

test('an explicit join works after both filenames and preserves the requested adjustment', () => {
  const result = modelPlan(
    ['labs.tsv', 'baseline.xlsx'],
    'Using this table and this table, join on person_id, then regress score on age and bmi',
  )
  assert.equal(result.key, 'person_id')
  assert.deepEqual(result.predictors, ['age', 'bmi'])
})
