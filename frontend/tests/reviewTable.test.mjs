import test from 'node:test'
import assert from 'node:assert/strict'
import { reviewCsv, studyMarkdown, passage } from '../src/reviewTable.ts'
globalThis.window = { location: { search: '' } }
const { investigationType } = await import('../src/api.ts')
delete globalThis.window

const row = {
  source: 2,
  fields: {
    design: null,
    population: null,
    size: 1,
    methods: null,
    outcomes: 3,
    limitations: null,
  },
  quotes: { 1: 'Of 120 enrolled, 96 contributed paired data.', 3: '-4 points at week 8.' },
}
const table = { version: 1, rows: [row], skipped: [{ source: 1, reason: 'Publication alert' }] }
const sources = [
  { title: '=A2', publicationAlerts: [{ kind: 'correction' }] },
  { title: 'Fictional cohort', key: 'demo' },
]

test('study review preserves citation gaps and separates unselected fields from exclusions', () => {
  assert.equal(investigationType({ studyReview: true }), 'study')
  assert.equal(passage(row, 'size'), row.quotes[1])
  assert.equal(passage(row, 'limitations'), undefined)
  const text = studyMarkdown(table)
  assert.match(text, /Record \[2\]/)
  assert.match(text, /Outcomes — §3 -4 points/)
  assert.match(text, /Limitations — No passage selected/)
  assert.match(text, /\[1\] Publication alert/)
  assert.equal(studyMarkdown(undefined), '')
})
test('investigation exports preserve original record numbers and escape spreadsheet formulas', () => {
  const csv = reviewCsv(table, sources)
  assert.equal(csv.trim().split('\r\n').length, 8)
  assert.match(csv, /"2","demo","Fictional cohort"/)
  assert.match(csv, /"Proposed","Outcomes","3","'-4 points at week 8\."/)
  assert.match(csv, /"'=A2"/)
  assert.match(csv, /"Correction published","Publication alert"/)
})
