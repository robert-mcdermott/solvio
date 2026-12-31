import test from 'node:test'
import assert from 'node:assert/strict'
import {
  asksForCode,
  checkCounts,
  elapsed,
  excluded,
  fileSize,
  filesLabel,
  interval,
  keepsDataLocal,
  outputLink,
  pValue,
  shown,
  workerState,
} from '../src/generatedCode.ts'

test('recognizes a request for code and its language', () => {
  for (const [text, language] of [
    ['Write Python code to compare IL6 between arms', 'python'],
    ['Analyze this in R with a mixed model', 'r'],
    ['Do this using python', 'python'],
    ['Use R to run a Fligner-Policello test', 'r'],
    ['In Python, fit a mixed model', 'python'],
    ['Run a custom script for the dose response', 'auto'],
    ['write your own program to bootstrap the median', 'auto'],
    ['Give me an R script for a Kaplan-Meier plot', 'r'],
  ])
    assert.equal(asksForCode(text), language, text)
  for (const text of [
    'Compute Pearson r between age and IL6',
    'What is the correlation, using R² to report fit?',
    'Use R = 0.5 as the cutoff',
    'Does the genetic code differ between arms?',
    'Compare outcomes by program site',
    'Does IL6 differ by arm?',
    '',
  ])
    assert.equal(asksForCode(text), undefined, text)
})

test('never offers an upload when the question asks to keep data here', () => {
  for (const text of [
    'Compare arms, keep it local only',
    'Compare arms and run this locally',
    'Keep my data local. Compare arms',
    'Compare arms in my browser',
    'Fit a curve but do not upload the file',
    'Compare arms without sending data anywhere',
  ])
    assert.equal(keepsDataLocal(text), true, text)
  assert.equal(keepsDataLocal('Does IL6 differ by arm? Use Mann-Whitney'), false)
  assert.equal(keepsDataLocal('Fit a local regression curve'), false)
})

test('words that describe the data or the science are not a request to keep it here', () => {
  for (const text of [
    'This is confidential. Compare arms',
    'Fit a dose-response curve to our sensitive assay data',
    'Do drug-sensitive and resistant cell lines differ in IC50?',
    'Does private insurance predict survival?',
    'Compute the phi coefficient for smoking and relapse',
    'Does radiation reduce local recurrence?',
    'Do the locally advanced cases differ in age?',
  ])
    assert.equal(keepsDataLocal(text), false, text)
})

test('formats numbers without hiding size or precision', () => {
  assert.equal(shown(1200), '1,200')
  assert.equal(shown(1_100_000), '1,100,000')
  assert.equal(shown(11.2874), '11.29')
  assert.equal(shown(0.000012), '1.20e-5')
  assert.equal(shown(-3), '-3')
  assert.equal(interval({ name: 'x', value: 1, low: 0.51234, high: 2 }), '0.5123 to 2')
  assert.equal(interval({ name: 'x', value: 1, low: 0.5 }), '')
  assert.equal(pValue(0), '<0.0001')
  assert.equal(pValue(0.04213), '0.0421')
  assert.equal(pValue(), '')
  assert.equal(excluded([{ n: 35, reason: 'Not female.' }, { n: 2, reason: 'no value' }]), '35 (Not female), 2 (no value)')
  assert.equal(elapsed(125_400) + ' ' + elapsed(-5), '2:05 0:00')
  assert.equal(fileSize(5.1e9), '5.1 GB')
  assert.equal(
    filesLabel([{ original: 'small.csv', size: 40, rows: 1200 }, { original: 'big.parquet', size: 5.1e9 }]),
    'small.csv · 1,200 rows, big.parquet · 5.1 GB',
  )
  assert.equal(fileSize(912) + fileSize(2400) + fileSize(2_450_000), '912 bytes2 KB2.5 MB')
})

test('builds same-origin links with the lab and an encoded name', () => {
  assert.equal(outputLink('t1', 'a b.png', null), '/api/code/analyses/t1/files/a%20b.png')
  assert.equal(
    outputLink('t1', 'x.csv', 'lab 1', true),
    '/api/code/analyses/t1/files/x.csv?lab=lab%201&download=1',
  )
  assert.equal(outputLink('t1', 'bundle.zip', null), '/api/code/analyses/t1/bundle.zip')
})

test('counts passed, failed and untested checks', () => {
  const passed = { name: 'a', problems: [] }
  const failed = { name: 'b', problems: ['Different values.'] }
  const skipped = { name: 'c', problems: [], note: 'No p-value.', skipped: true }
  assert.equal(checkCounts([passed, passed]), '2 passed')
  assert.equal(checkCounts([passed, failed, skipped]), '1 passed, 1 failed, 1 not tested')
  assert.equal(checkCounts([passed, skipped, skipped]), '1 passed, 2 not tested')
  const warned = { name: 'd', problems: [], warning: '3 rows were removed.' }
  assert.equal(checkCounts([passed, warned]), '1 passed, 1 warning')
})

test('describes a worker in words, not only by color', () => {
  assert.deepEqual(['ready', 'busy', 'offline'].map(workerState), ['ready', 'running a job', 'not connected'])
})
