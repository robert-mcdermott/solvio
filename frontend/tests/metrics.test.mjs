import { readingList } from '../bench/reading-list.mjs'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { summarize } from '../bench/score.mjs'
import { rankPapers } from '../src/search.ts'

test('metrics include unanswered queries and normalize by all judged positives', () => {
  const rows = [
    { relevant: new Set(['b', 'x']), result: ['a', 'b', 'c', 'd', 'e', 'x'], ms: 1 },
    { relevant: new Set(['y']), result: [], ms: 5 },
  ]
  assert.deepEqual(summarize(rows), {
    recall5: 0.25,
    mrr5: 0.25,
    ndcg5: 0.1934,
    empty: 1,
    p95ms: 5,
  })
  assert.throws(() => summarize([{ ...rows[0], result: ['b', 'b'] }]))
})
test('ranked search handles missing terms without changing the input data', () => {
  const papers = [
    'Clinical trials in melanoma',
    'Cancer in older adults',
    'Melanoma in older adults',
  ].map((title, i) => ({ id: i, source: { title, excerpt: '' } }))
  const find = rankPapers(papers)
  assert.deepEqual(
    find('What treatment is studied in older adults with melanoma?').map((p) => p.id),
    [2, 1, 0],
  )
  assert.deepEqual(
    papers.map((p) => p.id),
    [0, 1, 2],
  )
  assert.deepEqual(find('the and of'), [])
})

test('a researcher reading list cannot silently score missing documents or duplicate query ids', () => {
  const data = {
    papers: [{ id: 'doc', title: 'Test study' }],
    queries: [{ id: 'q', text: 'test', relevant: ['doc'] }],
  }
  assert.deepEqual([...readingList(data).qrels.get('q')], ['doc'])
  assert.throws(() => readingList({ ...data, queries: [...data.queries, ...data.queries] }))
  assert.throws(() => readingList({ ...data, papers: [{ id: 'missing', title: 'Another study' }] }))
})
