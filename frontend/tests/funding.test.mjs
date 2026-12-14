import { test } from 'node:test'
import assert from 'node:assert/strict'
import { awards, fundingCsv, linkedCounts, portfolioCsv } from '../src/funding.ts'

import { searchCoverage } from '../src/publications.ts'

const record = {
  kind: 'NIH RePORTER',
  key: 'Application 123',
  title: '=Synthetic',
  detail: 'FY 2025 · $0 · DEMO',
  authors: '',
  doi: '',
  url: 'https://reporter.nih.gov/project-details/123',
  award: {
    applicationId: 123,
    projectNumber: 'DEMO',
    coreProject: 'R01XX123456',
    fiscalYear: 2025,
    amountUsd: 0,
    subproject: false,
    noticeDate: null,
    institution: 'Sample, University',
    contactPi: 'A. Example',
    administrator: 'Admin',
    funders: ['Funder'],
  },
}

test('funding export preserves citation numbers, literal text, zero and missing amounts', () => {
  const rows = awards([
    { ...record, kind: 'PubMed' },
    record,
    { ...record, award: { ...record.award, amountUsd: null } },
  ])
  assert.deepEqual(
    rows.map((r) => r.number),
    [2, 3],
  )
  const [, zero, missing] = fundingCsv(rows).split('\r\n')
  assert.match(zero, /"'=Synthetic","2025","0","","Sample, University"/)
  assert.match(missing, /"2025","",""/)
  assert.match(zero, /"R01XX123456"/)
  assert.match(zero, /"Admin","Funder","https:/)
})

test('fiscal year remains metadata in RIS and BibTeX', async () => {
  globalThis.window = { location: { search: '' } }
  const { formatReferences } = await import('../src/references.ts')
  delete globalThis.window
  const ris = formatReferences([record], 'ris')
  assert.ok(ris.includes('FY 2025') && !ris.includes('PY  -'))
  assert.doesNotMatch(formatReferences([record], 'bib'), /year =/)
})

test('project searches distinguish linked IDs from retained abstracts and outages', () => {
  const first = { linkedPmids: ['123', '345'] }
  assert.equal(linkedCounts([first], 0), '2 linked IDs')
  assert.equal(linkedCounts([first, { kept: 1 }], 1), '2 linked IDs · 1 abstract')
  assert.equal(
    linkedCounts([first, { error: 'Timed out' }], 0),
    '2 linked IDs · Abstract lookup unavailable',
  )
  assert.equal(linkedCounts([{ linkedPmids: [] }], 0), '0 linked IDs')
  assert.equal(linkedCounts([{ error: 'Timed out' }], 0), 'Project lookup unavailable')
})

test('query matches stay separate from evidence counts and recipient records', () => {
  const pubmed = { kind: 'PubMed', count: 87, kept: 6 }
  const trials = { kind: 'ClinicalTrials.gov', count: 32, kept: 5 }
  const nih = { kind: 'NIH RePORTER', count: 25, kept: 5 }
  assert.equal(searchCoverage([pubmed], 6), '6 retained from 87 query matches')
  assert.equal(searchCoverage([trials], 5), '5 retained from 32 query matches')
  assert.equal(searchCoverage([pubmed, trials], 11), null)
  assert.equal(searchCoverage([nih], 5), '5 of 25 topic matches')
  assert.equal(
    searchCoverage([{ ...nih, portfolio: {}, kept: 23 }], 0),
    '23 award records · exact recipient',
  )
  assert.equal(searchCoverage([{ ...nih, count: null }], 0), null)
})

test('recipient export covers all records and protects formula-like text', () => {
  const rows = Array.from({ length: 27 }, (_, i) => ({
    id: i + 1,
    title: '=formula',
    year: 2025,
    amount: i === 0 ? null : 0,
  }))
  const lines = portfolioCsv({ recipient: 'Sample Center', rows }).trim().split('\r\n')
  assert.equal(lines.length, 28)
  assert.ok(lines[1].includes("'=formula"))
  assert.ok(lines[1].includes('"2025",""'))
  assert.ok(lines[27].includes('"2025","0"'))
  assert.ok(lines[27].includes('https://reporter.nih.gov/project-details/27'))
})
