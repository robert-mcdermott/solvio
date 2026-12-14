import test from 'node:test'
import assert from 'node:assert/strict'
import { screeningCsv, screeningScope, screeningHistory } from '../src/screeningDecisions.ts'

test('final screening CSV preserves votes, agreement, AI disclosure and literal rationale', () => {
  const item = {
    question: 'Which cohorts?',
    papers: [
      { pmid: '1', title: 'A' },
      { pmid: '2', title: 'B' },
    ],
    first: { name: 'one', assisted: true, choices: { 1: 'Include', 2: 'Defer' } },
    second: { name: 'two', choices: { 1: 'Include', 2: 'Outcome' } },
    disputed: ['2'],
  }
  assert.throws(() => screeningCsv(item), /Resolve/)
  const csv = screeningCsv({
    ...item,
    final: { 1: 'Include', 2: 'Study design' },
    resolution: {
      name: 'three',
      created: '2026-12-14',
      decisions: { 2: { choice: 'Study design', reason: '=formula, "text"' } },
    },
  })
  const [, a, b] = csv.split('\r\n')
  assert.ok(a.endsWith('"one","Include","Yes","two","Include","Include","","","Agreement"'))
  assert.ok(
    b.endsWith(
      '"one","Defer","Yes","two","Outcome","Study design","three","2026-12-14","\'=formula, ""text"""',
    ),
  )
})

test('screening scope distinguishes a subset from all inclusions without claiming retrieval', () => {
  const summary = { total: 7, included: 3, resolved: 2, assisted: true, pmids: ['101', '102'] }
  const text = screeningScope(summary)
  assert.match(text, /2 of 3 final inclusions selected from 7 screened/)
  assert.match(text, /1 included but outside/)
  assert.match(text, /AI suggestions/)
  assert.match(text, /No new search/)
  const all = screeningScope({ ...summary, included: 2, resolved: 0, assisted: false })
  assert.match(all, /Both reviewers agreed/)
  assert.doesNotMatch(all, /outside|AI suggestions/)
})

test('combined coverage distinguishes duplicate entries, exclusions, conflicts and source memberships', () => {
  const origin = {
    rounds: [
      { id: 'A', finalized: 'day one', pmids: ['1', '2'], included: 3, total: 5 },
      { id: 'B', finalized: 'day two', pmids: ['2', '3'], included: 3, total: 4 },
    ],
    pmids: ['1', '2', '3'],
    records: 9,
    total: 7,
    excluded: 2,
    conflicts: 1,
    included: 4,
    resolved: 0,
    assisted: false,
  }
  const text = screeningScope(origin, {
    rows: [{ quotes: { 1: 'excerpt' } }, { quotes: {} }, { quotes: { 4: 'excerpt' } }],
  })
  assert.match(text, /Passages selected for 2 of 3 papers/)
  assert.match(text, /7 distinct PMIDs \(2 repeated entries\)/)
  assert.match(text, /2 excluded, 1 held out/)
  assert.match(text, /3 of 4 eligible papers selected/)
  const lines = screeningHistory(origin)
  assert.match(lines[0], /A · Finalized day one · 3 of 5 included · Selected PMIDs 1, 2/)
  assert.match(lines[1], /B · Finalized day two · 3 of 4 included · Selected PMIDs 2, 3/)
})
