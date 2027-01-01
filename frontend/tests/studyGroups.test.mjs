import assert from 'node:assert/strict'
import test from 'node:test'
import {
  alsoApart, confirmedOf, geneValues, groupWarnings, groupingLines, kindText, moveKind, peopleText, sizeOf, titlesText, wishOf,
} from '../src/studyGroups.ts'

const kind = (more = {}) => ({
  id: 'a'.repeat(12), has: [{ fact: 'smoking', value: 'current' }], samples: 3, titles: ['Patient 1', 'Patient 2'], ...more,
})
const rules = (moves = {}) => ({ groups: [], every: [], compare: 0, person: null, beside: [], moves })
const person = (more = {}) => ({ known: true, blank: 0, count: 5, several: 0, how: 'patient', ...more })

test('a kind says what its samples have in common', () => {
  assert.equal(kindText(kind()), 'current')
  // A code means nothing without the name of its fact.
  assert.equal(kindText(kind({ has: [{ fact: 'smokercurrent', value: '1' }] })), 'smokercurrent 1')
  assert.equal(kindText(kind({ has: [{ fact: 'age', value: null }, { fact: 'sex', value: 'female' }] })), 'age not recorded · female')
  assert.equal(kindText(kind({ has: [] })), 'Every other sample')
  assert.equal(kindText(kind({ unusable: true })), 'current · no values in the table')
  assert.equal(kindText(kind({ shared: true })), 'current · also in the first data')
})

test('titles are shown where they add something', () => {
  assert.equal(titlesText(kind()), '“Patient 1”, “Patient 2” …')
  assert.equal(titlesText(kind({ samples: 1, titles: ['Current'] })), '')
})

test('a kind can be moved and goes back without a trace', () => {
  const there = moveKind(rules(), kind(), -1, 1)
  assert.deepEqual(there.moves, { ['a'.repeat(12)]: 1 })
  assert.deepEqual(moveKind(there, kind({ moved: true, was: -1 }), 1, -1).moves, {})
  assert.deepEqual(moveKind(there, kind({ moved: true, was: -1 }), 1, 0).moves, { ['a'.repeat(12)]: 0 })
  assert.deepEqual(moveKind(rules(), kind(), 0, 0).moves, {})
})

test('the range of the values reads as a sentence', () => {
  assert.equal(geneValues('from 1 to 16, so they look log-transformed already'), 'The study’s gene values go from 1 to 16, so they look log-transformed already.')
  assert.match(geneValues('whole numbers from 0 to 90, such as read counts'), /^The study’s gene values are whole numbers/)
})

test('people with several samples are said', () => {
  assert.equal(sizeOf({ samples: 52, people: 49 }), '52 samples from 49 people')
  assert.equal(sizeOf({ samples: 1, people: 1 }), '1 sample')
  assert.equal(sizeOf({ samples: 5, people: null }), '5 samples')
  assert.match(peopleText(person({ known: false }), []), /doesn’t record/)
  assert.equal(peopleText(person(), [{ samples: 5, people: 5 }]), 'Every sample comes from a different person.')
  assert.match(peopleText(person({ several: 1 }), []), /^One person has samples in more than one group/)
  assert.match(peopleText(person({ several: 1, count: 2 }), []), /has to compare each person with themselves\.$/)
  assert.match(peopleText(person({ several: 1 }), []), /too few to compare each person with themselves/)
  assert.match(peopleText(person({ blank: 1 }), [{ samples: 5, people: null, repeated: 2 }]), /^Some people gave several samples/)
  assert.match(peopleText(person({ blank: 1 }), [{ samples: 5, people: 4 }]), /counts once\. For 1 sample, the study doesn’t say whose it is\.$/)
})

test('warnings name what else differs and which group is small', () => {
  const groups = [{ name: 'case', samples: 2 }, { name: 'control', samples: 9 }]
  const beside = [
    { fact: 'hospital', groups: ['Lyon 2', 'Oslo 9'], chosen: false, apart: true, warn: true },
    { fact: 'age', groups: ['median 40', 'median 60'], chosen: true, apart: false, warn: false },
  ]
  const [small, apart, ...more] = groupWarnings({ groups, beside })
  assert.equal(small, '“case” has fewer than three samples, so little can be concluded.')
  assert.match(apart, /in hospital \(case: Lyon 2; control: Oslo 9\)/)
  assert.deepEqual(more, [])
  assert.equal(alsoApart({ beside }), '')
  const signs = ['stage', 'grade', 'size', 'nodes', 'markers'].map((fact) => ({ fact, apart: true, warn: false }))
  assert.match(alsoApart({ beside: signs.slice(0, 2) }), /no value in common for stage and grade\./)
  assert.match(alsoApart({ beside: signs }), /for stage, grade, size and 2 other facts\./)
})

test('what is confirmed is what was on the screen', () => {
  const card = { samples: 'v1', rules: rules(), groups: [{ samples: 3 }, { samples: 2 }], add: [{ version: 'v2' }] }
  assert.deepEqual(confirmedOf(card), { samples: 'v1', rules: rules(), sizes: [3, 2], add: ['v2'] })
})

test('a long change goes along with the question only', () => {
  assert.equal(wishOf('women only'), 'women only')
  assert.ok(wishOf('women only '.repeat(100)).length < 1000)
})

test('an answer lists its groups with their rules', () => {
  const lines = groupingLines({
    groups: [
      { name: 'current', rule: 'smoking is “current”', samples: 52, people: 49, added: ['former (2)'] },
      { name: 'never', rule: 'smoking is “never”', samples: 21, people: 21 },
    ],
    compare: 1, every: 'tissue is “nose”', left: 31, total: 104,
  })
  assert.deepEqual(lines.map((l) => l.name), ['current', 'never', 'Every sample', 'Left out'])
  assert.equal(lines[0].text, '52 samples from 49 people. Rule: smoking is “current”. You added former (2).')
  assert.equal(lines[1].text, '21 samples, which the others are compared with. Rule: smoking is “never”.')
  assert.equal(lines[3].text, '31 of 104 samples.')
})

test('an answer says how many samples were in the first data too', () => {
  const lines = groupingLines({ groups: [], compare: 0, every: '', left: 63, total: 104, shared: 41 })
  assert.equal(lines.at(-1).text, '63 of 104 samples, 41 of them because the first data have them too.')
})
