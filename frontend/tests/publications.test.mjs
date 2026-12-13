import { test } from 'node:test'
import assert from 'node:assert/strict'
import { alertText, linkedPmid, exclusionText } from '../src/publications.ts'
import { timelineData, timelineCsv, comparisonCsv } from '../src/timeline.ts'

test('only canonical numeric notice links survive for display', () => {
  for (const pmid of ['0', '12/url', ' 456', '123456789012', 'https://example.org', null]) {
    assert.equal(linkedPmid({ kind: 'correction', pmid }), '')
  }
  assert.equal(alertText({}), '')
  assert.equal(
    exclusionText({ excludedPublications: 2, excludedMatches: 1 }),
    ' · 3 excluded by publication status',
  )
})

test('conflicting records and publication notices stay visible in both exports', () => {
  const article = {
    kind: 'PubMed',
    title: 'Sample',
    doi: '10.1234/paper',
    publicationYear: 2020,
    publicationAlerts: [{ kind: 'identifier_conflict' }],
  }
  const data = timelineData({
    searches: [],
    sources: [
      { ...article, key: 'PMID 1' },
      {
        ...article,
        key: 'PMID 2',
        publicationAlerts: [...article.publicationAlerts, { kind: 'correction', pmid: '456' }],
      },
    ],
  })
  assert.equal(data.rows.length, 2)
  for (const csv of [timelineCsv(data, 'all'), comparisonCsv(data, data.rows)]) {
    assert.match(csv, /Conflicting publication identifiers/)
    assert.match(csv, /Correction published · PMID 456/)
  }
})
