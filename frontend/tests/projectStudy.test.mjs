import assert from 'node:assert/strict'
import test from 'node:test'
import { again, foundIn } from '../src/projectStudy.ts'

const entry = {
  id: 'a', kind: 'task', thread: 't', asked: 'Q?', answer: 'Yes.', started: '2026-03-04T12:00:00Z',
  files: [{ name: 'trial.csv', size: 10 }],
}

test('an answer says where it comes from and how certain it is', () => {
  const report = foundIn({ ...entry, certainty: 'moderate' })
  assert.match(report, /2026/)
  assert.ok(report.endsWith(' · Research report · Certainty: moderate · trial.csv'))
  assert.ok(foundIn({ ...entry, kind: 'analysis', label: 'Generated code · checked' })
    .endsWith(' · One analysis · Generated code · checked · trial.csv'))
  // An older report has no certainty.
  assert.ok(foundIn(entry).endsWith(' · Research report · trial.csv'))
})

test('a repeated question is counted in words', () => {
  assert.equal(again({ again: ['b'] }), 'Asked again in another chat.')
  assert.equal(again({ again: ['b', 'c'] }), 'Asked again in 2 other chats.')
})
