import test from 'node:test'
import assert from 'node:assert/strict'
import { screeningCsv } from '../src/screeningDecisions.ts'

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
