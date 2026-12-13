import test from 'node:test'
import assert from 'node:assert/strict'
import { evidenceBrief } from '../src/evidenceBrief.ts'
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

test('portable brief preserves the trail of an outcome correction and escapes untrusted text', () => {
  const selected = {
    ...row,
    template: 'outcomes',
    origin: { record: 4, model: 'model' },
    original: { analyzed: 1, enrolled: 1, planned: null },
    reviews: {
      analyzed: {
        status: 'conflict',
        note: '<img src=a> & count',
        passage: 2,
        by: 'Reader',
        at: 'Yesterday',
      },
    },
  }
  const pdf = evidenceBrief(
    [{ ...paper, source: { ...paper.source, title: '</header><script>example</script>' } }],
    [selected],
  )
  assert.match(pdf, /1 of 8 fields reviewed/)
  assert.match(pdf, /Original §1 · Enrolled 31\./)
  assert.match(pdf, /§2 Analyzed 24\./)
  assert.match(pdf, /Conflict/)
  assert.match(pdf, /Expression of concern/)
  assert.match(pdf, /No passage selected/)
  assert.doesNotMatch(pdf, /<script|<img/)
  assert.match(pdf, /&lt;img src=a&gt; &amp; count/)
  assert.match(pdf, /Chat record \[4\]/)
  assert.equal(evidenceCsv([paper], [selected]).trim().split('\r\n').length, 9)
})

test('pending and disputed decisions stay distinct from final evidence in both exports', () => {
  const first = { by: 'Editor A', status: 'verified', passage: 1, note: 'Enrollment' }
  const second = { by: 'Editor B', status: 'verified', passage: 2, note: '<other>' }
  const study = { ...row, original: {}, pairs: { size: { state: 'pending', canSecond: true } } }
  assert.equal(cell(study, 'size').label, 'Awaiting second review')
  assert.equal(cell(study, 'size').passage, undefined)
  study.pairs.size = { state: 'disputed', first, second }
  assert.equal(cell(study, 'size').label, 'Disagreement')
  const brief = evidenceBrief([paper], [study])
  assert.match(brief, /0 of 6 fields reviewed/)
  assert.match(brief, /Review 1 · Editor A/)
  assert.match(brief, /Review 2 · Editor B/)
  assert.match(brief, /&lt;other&gt;/)
  study.pairs.size.state = 'resolved'
  study.reviews = { size: { ...first, note: 'Denominator defined at enrollment' } }
  assert.match(cell(study, 'size').label, /Resolved/)
  const csv = evidenceCsv([paper], [study])
  assert.match(csv, /"resolved","Editor A","verified","1","Enrolled 31\.","Enrollment"/)
  assert.match(csv, /"Editor B","verified","2","Analyzed 24\."/)
  assert.match(evidenceBrief([paper], [study]), /Denominator defined at enrollment/)
})
