import { test } from 'node:test'
import assert from 'node:assert/strict'
import { watchCsv } from '../src/watchCoverage.ts'

test('coverage CSV preserves the exact query, failed checks, partial results and real zeros', () => {
  const rows = watchCsv([
    {
      time: '2026-12-13T05:12:00Z',
      from: '2026-12-05',
      through: '2026-12-13',
      status: 'partial',
      count: 93,
      checked: 60,
      kept: 59,
      added: 0,
      excludedPublications: 1,
      query: '(cancer AND fatigue) AND hasabstract',
    },
    { status: 'failed', error: 'Timed out', failure: 'timeout', checked: 6 },
    { status: 'empty', count: 0, checked: 0, kept: 0, added: 0 },
  ]).split('\r\n')
  assert.equal(rows.length, 5)
  assert.match(rows[1], /"2026-12-05","2026-12-13","partial","93","60","59","0","1"/)
  assert.ok(rows[1].endsWith('"(cancer AND fatigue) AND hasabstract"'))
  assert.ok(rows[2].includes('"failed","","6","",""'))
  assert.ok(rows[2].includes('"timeout","Timed out"'))
  assert.ok(rows[3].includes('"empty","0","0","0","0"'))
})

test('coverage CSV protects literal cells and excludes digests, receipts and unrelated metadata', () => {
  const csv = watchCsv([
    { status: 'unknown', query: '=SUM(1,2)', error: '"review"', digest: 'private', delivered: 135 },
  ])
  assert.ok(csv.includes("'=SUM(1,2)"))
  assert.ok(csv.includes('"""review"""'))
  assert.doesNotMatch(csv, /private|135/)
})
