import { test } from 'node:test'
import assert from 'node:assert/strict'
import { comparisonCsv, timelineCsv, timelineData } from '../src/timeline.ts'
import { publicationFigure } from '../src/figure.ts'

const source = (i, year) => ({
  publicationYear: year, key: 'PMID ' + i, kind: 'PubMed', title: 'Example paper ' + i,
  authors: 'Example A', type: 'Article', detail: 'Journal', doi: '', url: '',
  excerpt: 'Saved abstract ' + i,
})
const search = {
  kind: 'PubMed', service: 'NCBI', query: 'Example query', limit: 6,
  count: 400, citations: [1, 2, 3], time: '2025-12-31T22:00:00Z',
}
const data = timelineData({
  sources: [
    source(1, 2024),
    { ...source(2, null), excerpt: '=unsafe, "quoted"' },
    source(3, 2024),
    { ...source(4, 2024), kind: 'ClinicalTrials.gov' },
    { ...source(5, 2024), kind: 'PubMed Central', key: 'PMC5', pmid: '1' },
  ],
  searches: [search, { ...search, count: null, citations: [], time: '2026-01-01T01:00:00Z' }],
})

test('the comparison export follows column order and guards untrusted excerpt text', () => {
  const csv = comparisonCsv(data, [data.rows[2], data.rows[0]])
  const [header, first, second, end] = csv.split('\r\n')
  assert.match(header, /"authors","record_type","details","saved_excerpt"/)
  assert.match(first, /^"2","","unknown","Example paper 2"/)
  assert.ok(first.endsWith('"\'=unsafe, ""quoted"""'))
  assert.match(second, /^"1","2024"/)
  assert.match(second, /Saved abstract 1/)
  assert.equal(end, '')
  assert.doesNotMatch(csv, /Example paper 3/)
  assert.doesNotMatch(timelineCsv(data, 'all'), /Saved abstract|unsafe/)
})

test('figure uses filtered publication counts and original record numbers without source text', () => {
  const all = publicationFigure(data, 'all', 85)
  assert.deepEqual(all.bars.map(b => [b.label, b.count]), [['2024', 2], ['Unknown', 1]])
  assert.equal(all.bars[1].width * 2, all.bars[0].width)
  assert.equal(all.ticks[0].value, 0)
  assert.deepEqual(all.metadata.groups, [{ year: 2024, records: [1, 3] }, { year: null, records: [2] }])
  assert.equal(all.metadata.nonPublications, 1)
  assert.equal(all.metadata.additionalMatches, 1)
  assert.match(all.description, /2025-12-31 to 2026-01-01 · Partial results/)
  assert.doesNotMatch(JSON.stringify(all), /Example query|Example paper|unsafe|Saved abstract|PMID/)
  const unknown = publicationFigure(data, null, 175)
  assert.deepEqual(unknown.metadata.groups, [{ year: null, records: [2] }])
  assert.match(unknown.subtitle, /1 of 3/)
  assert.equal(unknown.metadata.filter, 'unknown')
  assert.equal(publicationFigure(data, 2024, 85).bars.length, 1)
  assert.throws(() => publicationFigure(data, 2011, 85), /No records/)
})

test('physical dimensions, bars and whole-count axes remain bounded across both presets', () => {
  for (const width of [85, 175]) {
    for (const count of [1, 5, 7, 18]) {
      const view = timelineData({
        sources: Array.from({ length: count }, (_, i) => source(i + 1, 2001)),
        searches: [{ ...search, time: undefined }],
      })
      const fig = publicationFigure(view, 'all', width)
      assert.ok(Math.abs(fig.width * 25.4 / 72 - width) < 0.01)
      assert.equal(fig.retrieval, 'Date unavailable')
      assert.ok(fig.ticks.every(t => Number.isInteger(t.value) && t.x < fig.width))
      assert.ok(fig.ticks.at(-1).value >= count)
      assert.ok(fig.bars.every(b => fig.left + b.width + 15 < fig.width && b.y < fig.baseline))
    }
  }
})
