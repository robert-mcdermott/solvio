import { test } from 'node:test'
import assert from 'node:assert/strict'
import { rankPapers, indexPapers } from '../src/search.ts'

// Synthetic bibliographic records, including near misses for short gene symbols.
const records = [
  ['A', 'BRCA2 and DNA repair', 'Jensen', '2024', 'Comparisons included BRCA1.'],
  ['B', 'PD-1 in melanoma', 'García', '2022', 'T cell exhaustion and immunotherapy.'],
  ['C', 'T cell exhaustion', 'Lee', '2023', 'A review of melanoma and PD-1.'],
  ['D', 'BRCA1 in families', 'Wu', '2021', 'Follow-up data on DNA repair.'],
  ['E', 'Trial endpoint definitions', 'López', '2020', 'Quality of life and attrition.'],
  ['F', 'IL-10 expression', 'Taylor', '2019', 'T cell biology review.'],
  ['G', 'IL-1 expression in tissue', 'Chen', '2019', 'Histology and inflammation.'],
  ['H', 'Endpoint definitions', 'Jones', '2023', 'Review of endpoint definitions.'],
].map(([id, title, authors, detail, excerpt]) => ({
  id,
  source: { title, authors, detail, excerpt, kind: 'Zotero', key: id, doi: '10.1234/' + id },
}))
const search = indexPapers(records)
const queries = [
  ['BRCA1', 'D'],
  ['DNA repair', 'A'],
  ['T cell exhaustion', 'C'],
  ['pd 1', 'B'],
  ['melanoma 2023', 'C'],
  ['garcia', 'B'],
  ['Lopez 2020', 'E'],
  ['attrition', 'E'],
  ['il-1', 'G'],
  ['IL 10', 'F'],
  ['endpoint definitions', 'H'],
  ['10.1234/D', 'D'],
]
test('ranked first match for known items', () => {
  for (const [query, id] of queries) assert.equal(search(query)[0]?.id, id, query)
})
test('reject unrelated terms and preserve import order without a query', () => {
  assert.deepEqual(search('nonexistent'), [])
  assert.deepEqual(search('BRCA2 2021'), [])
  assert.deepEqual(
    search('IL-1').map((r) => r.id),
    ['G'],
  )
  assert.deepEqual(search(' '), records)
})

test('ranked search also preserves known items', () => {
  const ranked = rankPapers(records)
  assert.deepEqual(
    queries.filter(([query, id]) => ranked(query)[0]?.id !== id),
    [],
  )
  assert.deepEqual(
    ranked('IL-1').map((p) => p.id),
    ['G'],
  )
  assert.deepEqual(ranked(''), records)
  assert.deepEqual(ranked('unrelated'), [])
})

test('an uppercase gene symbol that resembles a stop word remains searchable', () => {
  const paper = { id: 'gene', source: { title: 'WAS', excerpt: 'Gene record' } }
  assert.deepEqual(rankPapers([paper])('WAS'), [paper])
})
