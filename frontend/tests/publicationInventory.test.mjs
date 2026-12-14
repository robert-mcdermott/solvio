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
    searchCoverage([{ ...search, count: 2001, bibliography: { countOnly: true } }], 0),
    `${(2001).toLocaleString()} matches · count only`,
  )
})

test('phrase groups filter independently of metadata alerts and export the full screen', () => {
  const screen = { priority: 'PD-1', flag: 'mouse' }
  const data = {
    rows: [
      { ...row, triage: { group: 'priority', priority: ['PD-1'], flag: [] } },
      { ...row, pmid: '2', triage: { group: 'review', priority: ['PD-1'], flag: ['mouse'] } },
      { ...row, pmid: '3', triage: { group: 'unmatched', priority: [], flag: [] } },
      { ...row, pmid: '4', excluded: true },
      { ...row, pmid: '5', triage: { group: 'flag', priority: [], flag: ['mouse'] } },
    ],
  }
  const ids = (subset) => filterPublications(data, '', subset, '').map((r) => r.pmid)
  assert.deepEqual(ids('priority'), ['1'])
  assert.deepEqual(ids('review'), ['2'])
  assert.deepEqual(ids('unmatched'), ['3'])
  assert.deepEqual(ids('flag'), ['5'])
  assert.deepEqual(ids('flagged'), [])
  assert.deepEqual(ids('retained'), ['1', '2', '3', '5'])
  const lines = auditCsv(data, query, '2026-12-14', screen).trim().split('\r\n')
  assert.equal(lines.length, 6)
  assert.ok(lines[2].includes('"PD-1","mouse","Manual review","PD-1","mouse"'))
  assert.ok(lines[4].includes('Not screened'))
  assert.ok(!auditCsv(inventory, query, 'date').includes('Priority phrases'))
})
