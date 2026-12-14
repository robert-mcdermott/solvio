import assert from 'node:assert/strict'
import test from 'node:test'
import {
  populationView,
  screeningPopulation,
  studyPopulation,
  coordinate,
} from '../src/population.ts'
import { reviewPairs } from '../src/cohortReviews.ts'

const included = ['10', '2', '3', '4'].map((pmid) => ({ pmid, title: 'Paper ' + pmid }))
const overlaps = [
  { signal: 'Shared trial mention A', pmids: ['10', '2', '3'] },
  { signal: 'Matching excerpt', pmids: ['2', '10'] },
  { signal: 'Shared trial mention B', pmids: ['3', '4'] },
]
function label(a, b, decision) {
  return {
    passages: { [a]: 1, [b]: 2 },
    decision,
    reviewer: 'private reviewer',
    rationale: 'private note',
  }
}
function screening(...cohortReviews) {
  return screeningPopulation(
    included,
    ['10', '2', '4'],
    overlaps,
    reviewPairs({ overlaps, cohortReviews }),
  )
}

test('direct signals share a cell without joining different trials through a third paper', () => {
  const data = screening()
  const view = populationView(data)
  assert.equal(view.cells.size, 4)
  assert.equal(view.cells.get(coordinate(2, 1)).key, '10-2')
  assert.equal(view.cells.has(coordinate(1, 4)), false)
  assert.deepEqual(
    populationView(data, '2').papers.map((p) => p.number),
    [3, 4],
  )
  assert.deepEqual(
    populationView(data, 'selection').pairs.map((p) => p.key),
    ['10-2'],
  )
  assert.equal(populationView({ ...data, selection: [1, 4] }, 'selection').pairs.length, 0)
})

test('a subgroup prompt requires three direct judgments in view, including two shared edges', () => {
  const base = [label(10, 2, 'independent'), label(2, 3, 'shared')]
  const data = screening(...base, label(3, 10, 'shared'))
  assert.deepEqual(populationView(data).checks.get('10-2'), [3])
  assert.equal(populationView(data, 'selection').checks.size, 0)
  assert.equal(populationView(screening(...base)).checks.size, 0)
  assert.equal(populationView(screening(...base, label(3, 10, 'uncertain'))).checks.size, 0)
  assert.equal(
    populationView(screening(label(10, 2, 'shared'), ...base.slice(1), label(3, 10, 'shared')))
      .checks.size,
    0,
  )
})

test('only the two latest assessments can trigger reversal checks and notes stay private', () => {
  for (const decisions of [
    ['independent', 'shared'],
    ['shared', 'independent'],
    ['uncertain', 'shared'],
    ['shared', 'shared', 'independent'],
    ['independent', 'uncertain', 'shared'],
  ]) {
    const data = screening(...decisions.map((d) => label(2, 10, d)))
    assert.equal(data.pairs[0].decision, decisions[0])
    assert.equal(data.pairs[0].revised, decisions.length === 2 && !decisions.includes('uncertain'))
    assert.doesNotMatch(JSON.stringify(data), /private/)
  }
})

test('study pairs match labels by PMID and preserve source numbers and comparison indices', () => {
  const sources = ['PMID 2', 'Ignored', 'PMID 3', 'PMID 10'].map((key) => ({ key, title: key }))
  const rows = [1, 3, 4].map((source) => ({ source, fields: {}, quotes: {} }))
  const groups = [{ signal: 'Trial mention', records: [1, 3, 4] }]
  const pairs = [
    { left: 1, right: 3, signal: 'opposite' },
    { left: 1, right: 4, signal: 'overlap' },
    { left: 3, right: 4, signal: 'overlap' },
  ]
  for (const version of [1, 2, 3]) {
    const data = studyPopulation({ rows, comparison: { version, pairs, groups } }, sources, [
      label(10, 2, 'shared'),
    ])
    assert.deepEqual(data.groups, version === 3 ? groups : [])
    assert.deepEqual(
      data.papers.map((p) => p.number),
      [1, 3, 4],
    )
    assert.equal(data.pairs[0].key, '1')
    assert.equal(data.pairs[0].decision, 'shared')
    assert.equal(data.pairs[1].decision, undefined)
    assert.doesNotMatch(JSON.stringify(data), /private/)
  }
})
