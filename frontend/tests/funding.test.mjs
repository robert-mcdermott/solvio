import { test } from 'node:test'
import assert from 'node:assert/strict'
import { awards, fundingCsv, linkedCounts } from '../src/funding.ts'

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
