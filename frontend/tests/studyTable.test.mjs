import test from 'node:test'
import assert from 'node:assert/strict'
import { cell, evidenceCsv } from '../src/studyEvidence.ts'

const row = {
  id: 'a',
  version: 2,
  passages: ['Enrolled 31.', 'Analyzed 24.'],
  original: { size: 1, outcomes: null },
  reviews: {},
  origin: { model: 'demo' },
}
const paper = {
  id: 'a',
  source: { title: '=SUM(A1)', kind: 'PubMed', publicationAlerts: [{ kind: 'concern' }] },
}

test('missing, absent excerpts, unreviewed and proposed evidence remain distinct', () => {
  assert.equal(cell(row, 'outcomes').label, 'Not reported in excerpt')
  assert.equal(cell(row, 'methods').label, 'Unreviewed')
  assert.equal(cell({ ...row, passages: [] }, 'design').label, 'No excerpt')
  assert.equal(cell(row, 'size').label, 'Proposed')
  const corrected = cell(
    { ...row, reviews: { size: { status: 'missing', passage: null } } },
    'size',
  )
  assert.equal(corrected.text, '')
  assert.equal(corrected.originalText, 'Enrolled 31.')
})

test('export retains original and reviewed evidence, notes, source alerts and formula protection', () => {
  const reviews = { size: { status: 'conflict', passage: 2, by: 'Editor', note: '@two, "counts"' } }
  const csv = evidenceCsv([paper], [{ ...row, reviews }])
  assert.equal(csv.trim().split('\r\n').length, 7)
  assert.match(csv, /"'=SUM\(A1\)"/)
  assert.match(csv, /"Expression of concern"/)
  assert.match(
    csv,
    /"Sample size","Conflict","2","Analyzed 24.","1","Enrolled 31.","conflict","'@two, ""counts""","Editor"/,
  )
})
