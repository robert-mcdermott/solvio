import test from 'node:test'
import assert from 'node:assert/strict'
import { screeningCsv, screeningScope } from '../src/screeningDecisions.ts'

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
