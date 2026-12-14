import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  parseReferences,
  inventoryFor,
  referenceCoverage,
  referenceCsv,
  screeningCoverage,
} from '../src/referenceCoverage.ts'

const paper = { pmid: '1', title: '=test', excluded: false, abstract: true, alerts: [] }
function turn(id, rows) {
  return {
    id,
    status: 'complete',
    plan: { bibliography: { screen: { priority: 'fatigue', flag: 'protocol' } } },
    searches: [
      {
        time: '2026-02-01',
        kind: 'PubMed',
        query: '"fatigue"[tiab]',
        count: rows.length,
        kept: rows.filter((r) => !r.excluded).length,
        bibliography: { rows },
      },
    ],
  }
}
const a = turn('a', [
  paper,
  { ...paper, pmid: '2', excluded: true, exclusion: 'Editorial notice' },
  { ...paper, pmid: '3', abstract: false, alerts: [{ kind: 'correction' }] },
])
const b = turn('b', [
  { ...paper, pmid: '3', excluded: true },
  { ...paper, pmid: '4' },
])

test('reference input deduplicates exact PMIDs and rejects the whole list on invalid input', () => {
  assert.deepEqual(parseReferences('PMID: 1, 2;1\npmid:3  3'), {
    ids: ['1', '2', '3'],
    duplicates: 2,
  })
  assert.deepEqual(parseReferences('  '), { ids: [], duplicates: 0 })
  for (const invalid of [
    '1, 01',
    '0',
    '12.3',
    '3 doi:10.1222',
    'PMID:',
    '123456789012',
    '1, -5',
    ',,',
    '2e3',
    '1 '.repeat(9000),
    Array.from({ length: 501 }, (_, i) => i + 1).join(','),
  ]) {
    assert.ok(parseReferences(invalid).error)
    assert.equal(parseReferences(invalid).ids, undefined)
  }
})

test('only completed inventories with reconciled row counts can establish a missing PMID', () => {
  const empty = inventoryFor(turn('zero', []))
  assert.deepEqual(referenceCoverage(['1'], [empty]).missing, ['1'])
  for (const invalid of [
    { ...a, status: 'running' },
    { ...a, plan: { reviewOf: 'old', bibliography: {} } },
    turn('dup', [paper, paper]),
    { ...a, searches: [...a.searches, ...b.searches] },
    ...[
      { count: 8 },
      { kept: 0 },
      { error: 'Timed out' },
      { kind: 'ClinicalTrials.gov' },
      { bibliography: { countOnly: true, rows: [] }, count: 0, kept: 0 },
    ].map((change) => ({ ...a, searches: [{ ...a.searches[0], ...change }] })),
  ])
    assert.equal(inventoryFor(invalid), undefined)
})

test('retrieval, retention, per-search unique hits and gaps use distinct publications', () => {
  const result = referenceCoverage(['1', '2', '3', '4', '5'], [inventoryFor(a), inventoryFor(b)])
  assert.equal(result.hits, 4)
  assert.equal(result.retained, 3)
  assert.deepEqual(result.missing, ['5'])
  assert.deepEqual(result.counts, [
    { hits: 3, unique: 2 },
    { hits: 2, unique: 1 },
  ])
  assert.equal(result.rows[1].status, 'Excluded everywhere found')
  assert.equal(result.rows[2].status, 'Mixed retention')
  assert.match(result.rows[2].results[0], /Correction published, No abstract/)
})

test('audit CSV includes absent results, query, screening terms and escaped titles', () => {
  const csv = referenceCsv(['1', '2', '5'], [inventoryFor(a), inventoryFor(b)])
  assert.equal(csv.trim().split('\r\n').length, 7)
  assert.ok(csv.includes('"2026-02-01","""fatigue""[tiab]","fatigue","protocol"'))
  assert.ok(csv.includes('"5","Absent","b"'))
  assert.ok(csv.includes('"\'=test"'))
  assert.match(csv, /Editorial notice/)
})

test('screening omissions are distinct from exclusions, conflicts and deselections', () => {
  const pool = {
    papers: [{ pmid: '1' }, { pmid: '4' }],
    conflicts: [{ pmid: '2' }],
    excludedPmids: ['3'],
  }
  const rows = screeningCoverage(['1', '2', '3', '4', '5'], pool, ['1'])
  assert.deepEqual(
    rows.map((r) => r.status),
    ['Selected', 'Held out', 'Excluded', 'Eligible, unselected', 'Outside screenings'],
  )
})
