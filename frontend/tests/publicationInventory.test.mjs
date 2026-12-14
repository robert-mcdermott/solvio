import { test } from 'node:test'
import assert from 'node:assert/strict'
import { auditCsv, filterPublications, pubmedQueryUrl } from '../src/publicationInventoryData.ts'
import { searchCoverage } from '../src/publications.ts'

const row = {
  pmid: '1',
  title: '=Check this title',
  year: 2024,
  abstract: true,
  alerts: [],
  journal: 'Example Journal',
  doi: '10.1234/test',
  excluded: false,
}
const inventory = {
  rows: [
    row,
    { ...row, pmid: '2', abstract: false, year: null, alerts: [{ kind: 'correction', pmid: '9' }] },
    { ...row, pmid: '3', excluded: true },
  ],
}
const query = '"melanoma"[Title/Abstract] AND 2024:2025[dp]'

test('retained, flagged, missing and excluded subsets stay distinct', () => {
  const ids = (year, subset, term = '') =>
    filterPublications(inventory, year, subset, term).map((r) => r.pmid)
  assert.deepEqual(ids('', 'retained'), ['1', '2'])
  assert.deepEqual(ids('2024', 'retained'), ['1'])
  assert.deepEqual(ids('Undated', 'missing'), ['2'])
  assert.deepEqual(ids('', 'flagged', 'example journal'), ['2'])
  assert.deepEqual(ids('', 'excluded'), ['3'])
  assert.deepEqual(ids('', 'excluded', 'no such title'), [])
})

test('all checked PMIDs and alert links are auditable regardless of filter', () => {
  const lines = auditCsv(inventory, query, '2026-12-14').trim().split('\r\n')
  assert.equal(lines.length, 4)
  assert.ok(lines[1].includes("'=Check this title"))
  assert.ok(lines[2].includes('(PMID 9)'))
  assert.ok(lines[3].includes('Excluded by publication status'))
  assert.ok(lines[3].includes('https://pubmed.ncbi.nlm.nih.gov/3/'))
  assert.equal(new URL(pubmedQueryUrl(query)).searchParams.get('term'), query)
})

test('counts do not imply records were screened beyond the limit', () => {
  const search = { kind: 'PubMed', count: 3, kept: 2, bibliography: inventory }
  assert.equal(searchCoverage([search], 0), '2 retained · 3 PMIDs checked')
  assert.equal(
    searchCoverage([{ ...search, count: 999, bibliography: { countOnly: true } }], 0),
    '999 matches · count only',
  )
})
