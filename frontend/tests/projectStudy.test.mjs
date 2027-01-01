import assert from 'node:assert/strict'
import test from 'node:test'
import { again, foundIn, repeatRequest, searchQuestion } from '../src/projectStudy.ts'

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

test('a repeat names the studies behind a finding instead of their files', () => {
  const files = [
    { name: 'GSE994_samples.csv', size: 1, study: 'GSE994' }, { name: 'GSE994_values.csv.gz', size: 2, study: 'GSE994' },
    { name: 'ages.csv', size: 3 },
  ]
  const made = repeatRequest('p', { ...entry, files })
  assert.deepEqual([made.files, made.studies, made.findings], [['GSE994', 'ages.csv'], ['GSE994'], []])
})

test('a search in GEO names the finding and no files', () => {
  const asked = 'in @"Public data/GSE994_values.csv.gz", is NQO1 higher in current smokers of trial.csv?'
  const text = searchQuestion(asked, 'NQO1, current minus never smokers.', ['GSE994_values.csv.gz', 'trial.csv'])
  assert.deepEqual(text.split('\n').slice(1), [
    'The finding: NQO1, current minus never smokers.',
    'It answered this question: Is NQO1 higher in current smokers?',
  ])
  assert.match(searchQuestion('Is CDH3 higher in a.csv and b.csv, with sex?', 'x', ['a.csv', 'b.csv']), /Is CDH3 higher, with sex\?$/)
  // Nothing is left of a question that only named a file.
  assert.equal(searchQuestion('@trial.csv', 'Difference', ['trial.csv']).split('\n').length, 2)
})
