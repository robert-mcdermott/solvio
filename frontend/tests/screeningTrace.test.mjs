import test from 'node:test'
import assert from 'node:assert/strict'
import { screeningFlow } from '../src/screeningCounts.ts'
import { auditCsv, chatRows, inspectable, projectRows } from '../src/screeningTrace.ts'

function entry(round, choice = 'Include', resolution = null, title = 'Original title') {
  return {
    round,
    choice,
    resolution,
    title,
    reviewer: 'private name',
    excerpt: 'private excerpt',
    rationale: 'private note',
  }
}
const trace = {
  selected: ['22'],
  audit: {
    rounds: ['first', 'second', 'third'].map((id) => ({
      id,
      finalized: '2026-01-01T11:00:00Z',
      question: 'private question',
    })),
    papers: [
      { pmid: '22', entries: [entry(1), entry(2, 'Include', 'deferred'), entry(3)] },
      {
        pmid: '17',
        entries: [entry(1, 'Outcome', 'reason'), entry(3, 'Population')],
        excluded: 'Different reasons across screenings',
      },
      {
        pmid: '9',
        entries: [entry(2), entry(3, 'Outcome', 'inclusion', '=changed, "title"')],
        hold: 'both',
      },
      { pmid: '24', entries: [entry(2)] },
    ],
  },
}

test('each project branch and category reconciles to entries or distinct PMIDs', () => {
  const counts = {
    rounds: trace.audit.rounds,
    records: 8,
    total: 4,
    excluded: 1,
    conflicts: 1,
    included: 2,
    resolved: 3,
    flow: {
      exclusions: { 'Different reasons across screenings': 1 },
      holds: { both: 1 },
      resolutions: { deferred: 1, inclusion: 1, reason: 1 },
    },
  }
  for (const selected of [[], ['22'], ['24', '22']]) {
    const data = { ...trace, selected }
    const flow = screeningFlow(counts, selected.length)
    for (const { main, branches } of flow.stages) {
      for (const metric of [main, ...branches]) {
        assert.equal(projectRows(data, metric.id).length, metric.count, metric.label)
        for (const [category, n] of metric.details) {
          assert.equal(projectRows(data, metric.id, category).length, n, category)
        }
      }
    }
  }
})

test('repeated entries skip the first occurrence per PMID and preserve original round numbers', () => {
  const repeats = projectRows(trace, 'repeated')
  assert.deepEqual(
    repeats.map((r) => [r.pmid, r.entries[0].round]),
    [
      ['22', 2],
      ['22', 3],
      ['17', 3],
      ['9', 3],
    ],
  )
  assert.equal(projectRows(trace, 'distinct')[0].entries.length, 3)
  assert.deepEqual(
    projectRows(trace, 'held')[0].entries.map((e) => e.choice),
    ['Include', 'Outcome'],
  )
  assert.equal(projectRows(trace, 'unselected')[0].pmid, '24')
  assert.equal(projectRows(trace, 'screened', 'Inclusion disagreement')[0].entries[0].round, 3)
})

test('the full audit CSV protects literal titles and omits free text notes and identities', () => {
  const csv = auditCsv(trace)
  assert.equal(csv.split('\r\n').length, 9)
  assert.match(
    csv,
    /"3","third".+"9","'=changed, ""title""","Repeat","Outcome","Inclusion disagreement","Held out","Both differences"/,
  )
  assert.equal(csv.match(/Selected for synthesis/g).length, 3)
  assert.doesNotMatch(csv, /private/)
  assert.doesNotMatch(auditCsv({ ...trace, selected: [] }), /Selected for synthesis/)
})

test('chat exposes saved sources only and maps passage presence by source number', () => {
  const chat = {
    pmids: ['22', '9', '17'],
    sources: [{ title: 'A' }, { title: 'B' }, { title: 'C' }],
  }
  const table = {
    rows: [
      { source: 3, quotes: { 1: 'quote' } },
      { source: 1, quotes: { 2: 'quote' } },
      { source: 2, quotes: {} },
    ],
  }
  assert.deepEqual(
    chatRows(chat, 'covered', table).map((r) => r.index),
    [0, 2],
  )
  assert.deepEqual(
    chatRows(chat, 'missing', table).map((r) => r.pmid),
    ['9'],
  )
  assert.equal(chatRows(chat, 'selected')[0].covered, undefined)
  assert.equal(chatRows(chat, 'missing').length, 0)
  for (const id of [
    'screened',
    'distinct',
    'held',
    'unselected',
    'excluded',
    'repeated',
    'eligible',
  ]) {
    assert.equal(inspectable(chat, id), false)
    assert.deepEqual(chatRows(chat, id, table), [])
  }
})
