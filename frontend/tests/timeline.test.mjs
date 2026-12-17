import { test } from 'node:test'
import assert from 'node:assert/strict'
import { timelineData, selectedRows, timelineCsv } from '../src/timeline.ts'

const search = {
  kind: 'PubMed', service: 'NCBI', query: 'example AND outcomes',
  time: '2026-01-02T03:04:05Z', count: 57, limit: 6, kept: 3,
}
const paper = (id, fields = {}) => ({
  kind: 'PubMed', title: 'Example ' + id, key: 'PMID ' + id, doi: '', detail: 'J Example · 2022',
  excerpt: 'Private excerpt', url: '', ...fields,
})

test('uses publication metadata, reports missing years, and preserves citation numbers', () => {
  const data = timelineData({
    sources: [
      paper(1, {kind: 'ClinicalTrials.gov', detail: 'Updated 2024'}),
      paper(2, {publicationYear: 2023}),
      paper(3, {publicationYear: null}),
      paper(4, {kind: 'OpenAlex', detail: '2019 · 2026 citations'}),
      paper(5, {kind: 'Semantic Scholar', detail: 'None · 2019 citations'}),
      paper(6, {kind: 'PubMed Central', detail: '2023 · Open access'}),
      paper(7, {detail: 'Journal 2000'}),
      paper(8, {kind: 'GEO', detail: '2025'}),
    ],
    searches: [search, { kind: 'ClinicalTrials.gov', query: 'registry only' }],
  })
  assert.deepEqual(data.years, [[2019, 1], [2023, 2], [null, 3]])
  assert.deepEqual(selectedRows(data, 2023).map(row => row.number), [2, 6])
  assert.deepEqual(selectedRows(data, null).map(row => row.number), [3, 5, 7])
  assert.deepEqual(selectedRows(data, 'all').map(row => row.number), [4, 2, 6, 3, 5, 7])
  assert.equal(data.excluded, 2)
  assert.equal(data.missing, 3)
  assert.equal(data.searches.length, 1)
})

test('merges identifier bridges once, preserving additional record and search links', () => {
  const data = timelineData({
    sources: [
      paper(11),
      paper(12, { kind: 'OpenAlex', key: 'W12', doi: 'https://doi.org/10.1234/EXAMPLE' }),
      paper(13, { kind: 'PubMed Central', key: 'PMC13', pmid: '11', doi: '10.1234/example' }),
      paper(14, { title: 'Example 11', detail: '2020' }),
    ],
    searches: [
      { ...search, count: 0, kept: 0 },
      { ...search, citations: [1, 4] },
      { ...search, kind: 'OpenAlex', citations: [2], duplicates: 1 },
      { ...search, kind: 'PubMed Central', citations: [3] },
    ],
  })
  assert.deepEqual(data.years, [[2020, 1], [2022, 1]])
  assert.equal(data.merged, 2)
  assert.equal(data.repeats, 1)
  assert.deepEqual(data.rows[1].also.map(r => r.number), [2, 3])
  assert.deepEqual(data.rows[1].attempts, [2, 3, 4])
  assert.equal(data.rows[1].number, 1)
})

test('CSV reflects the selected table, quotes cells and excludes private text', () => {
  const data = timelineData({
    sources: [
      paper(1, { title: '  =SUM(1,2) "quoted"\nnext line' }),
      paper(2, { publicationYear: null, title: 'Undated' }),
    ],
    searches: [search], question: 'Private question',
  })
  const csv = timelineCsv(data, 2022)
  assert.ok(csv.includes('"1","2022","legacy metadata","\'  =SUM(1,2) ""quoted""\nnext line"'))
  assert.ok(csv.includes(search.query) && csv.includes(search.time))
  assert.ok(csv.includes('""limit"":6'))
  assert.doesNotMatch(csv, /Undated|Private/)
  assert.ok(timelineCsv(data, null).includes('"2","","unknown","Undated"'))
  assert.ok(timelineCsv(data, 'all').includes('"Undated"'))
})

test('does not invent dates from other record types or from publication titles', () => {
  const data = timelineData({ sources: [
    paper(1, { title: 'Study 2009', detail: '' }),
    paper(2, { publicationYear: 9999 }),
    paper(3, { kind: 'Zotero', publicationYear: 2026 }),
  ], searches: [search] })
  assert.deepEqual(data.years, [[null, 2]])
  assert.equal(data.excluded, 1)
  assert.deepEqual(timelineData({ sources: [], searches: [] }).years, [])
})

test('records without publication dates or display metadata still appear', () => {
  const data = timelineData({ sources: [paper(1, { detail: undefined })], searches: [search] })
  assert.deepEqual(data.years, [[null, 1]])
})
