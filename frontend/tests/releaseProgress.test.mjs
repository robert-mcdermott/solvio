import test from 'node:test'
import assert from 'node:assert/strict'
import { progressRequest, releaseAdvice, checkUpload } from '../src/releaseProgress.ts'

test('study release requests leave unrelated research and history questions alone', () => {
  for (const q of [
    "What's missing from my study releases?",
    'Which study releases are incomplete?',
    'Show me our pending releases',
    'Please check release status',
    'Which files do we still need for this release?',
  ])
    assert.equal(progressRequest(q)?.resume, false, q)
  for (const q of [
    'Retry study release first',
    'How did missing data affect our results?',
    'Review study release history',
    'Continue the analysis',
    'Which files are missing from our project?',
    'What is missing from the release of this software?',
    'Release the data',
    'Resume study release @lab/private.csv',
  ])
    assert.equal(progressRequest(q), undefined, q)
})

test('only an unambiguous request to resume selects a partial release', () => {
  const status = {
    pending: { 'Wave-01': ['assays.csv'], old: ['lab.csv'] },
    blocked: ['old'],
    queue: ['ready'],
  }
  const ask = (q) => releaseAdvice(status, progressRequest(q))
  assert.equal(ask('Can you resume the study release?').label, 'Wave-01')
  assert.match(ask('Which files are missing from release Wave-01?').message, /assays.csv/)
  assert.equal(ask('Which files are missing from release Wave-01?').label, undefined)
  assert.match(ask('Continue release ready.').message, /all its files/)
  assert.match(ask('Resume release old').message, /fresh label/)
  for (const name of ['old', 'ready', 'wave-01', 'constructor', 'absent'])
    assert.equal(ask('Continue release ' + name).label, undefined)
  status.pending['Wave-01.'] = ['labs.tsv']
  assert.equal(ask('Please finish my pending study release').label, undefined)
  assert.equal(ask('Resume study release Wave-01.').label, 'Wave-01.')
  assert.equal(ask('Resume study release Wave-01').label, 'Wave-01')
})

test('reuse requests open an exact version review and require an unambiguous selection', () => {
  const query = progressRequest('Please reuse the original files for study release Batch-2.')
  assert.ok(query.review)
  assert.equal(releaseAdvice({ pending: { 'Batch-2': ['labs.csv'] } }, query).label, 'Batch-2')
  const implicit = progressRequest('Use baseline inputs for this release')
  assert.ok(implicit.review)
  assert.equal(
    releaseAdvice({ pending: { a: ['a.csv'], b: ['b.csv'] } }, implicit).label,
    undefined,
  )
  assert.equal(progressRequest('Use baseline inputs for this model'), undefined)
})

test('the upload size limit and duplicate checks span multiple submissions', () => {
  const prior = [{ name: 'baseline.csv', size: 16 * 1024 ** 2 - 1 }]
  assert.throws(() => checkUpload(prior, prior), /already/)
  assert.throws(() => checkUpload([{ name: 'visits.tsv', size: 2 }], prior), /16 MiB/)
  assert.doesNotThrow(() => checkUpload([{ name: 'visits.tsv', size: 1 }], prior))
})
