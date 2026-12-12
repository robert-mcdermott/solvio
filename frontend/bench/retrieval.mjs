import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { indexPapers, rankPapers, searchTerms } from '../src/search.ts'
import { summarize } from './score.mjs'

import { readingList } from './reading-list.mjs'

function scifact(split) {
  const archive = fileURLToPath(new URL('../../.solvio/scifact.zip', import.meta.url))
  const checksum = '536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165'
  if (createHash('sha256').update(readFileSync(archive)).digest('hex') !== checksum)
    throw Error('Unexpected SciFact archive. See docs/retrieval.md for the pinned dataset.')
  function lines(name) {
    return execFileSync('unzip', ['-p', archive, 'scifact/' + name], {
      encoding: 'utf8',
      maxBuffer: 12 * 1024 * 1024,
    })
      .trim()
      .split(/\r?\n/)
  }
  const papers = lines('corpus.jsonl').map((line) => {
    const { _id: id, title, text: excerpt } = JSON.parse(line)
    return { id, source: { title, excerpt, authors: '', detail: '', doi: '', kind: '', key: '' } }
  })
  const queries = new Map(
    lines('queries.jsonl').map((line) => {
      const { _id, text } = JSON.parse(line)
      return [_id, text]
    }),
  )
  if (!['train', 'test'].includes(split)) throw Error('Choose train or test.')
  const qrels = new Map()
  for (const row of lines('qrels/' + split + '.tsv').slice(1)) {
    const [query, id, grade] = row.split('\t')
    if (+grade <= 0) continue
    if (!qrels.has(query)) qrels.set(query, new Set())
    qrels.get(query).add(id)
  }

  return { papers, queries, qrels }
}
const split = process.argv[2] || 'test'
const custom = split === '--list'
const args = process.argv.slice(custom ? 4 : 3)
if (args.length && (args[0] !== '--vectors' || args.length > 2))
  throw Error('Expected --vectors followed by an optional file.')
const { papers, queries, qrels } = custom
  ? readingList(JSON.parse(readFileSync(process.argv[3], 'utf8')))
  : scifact(split)
console.log({ split, papers: papers.length, queries: qrels.size })
for (const [name, build] of Object.entries({ allTerms: indexPapers, ranked: rankPapers })) {
  const start = performance.now()
  const search = build(papers)
  const indexMs = Math.round(performance.now() - start)
  const runs = []
  for (const [id, relevant] of qrels) {
    const before = performance.now()
    const result = search(queries.get(id))
      .slice(0, 5)
      .map((p) => p.id)
    runs.push({ relevant, result, ms: performance.now() - before })
  }
  console.log(name, { indexMs, ...summarize(runs) })
}

if (args[0] === '--vectors') {
  const script = fileURLToPath(new URL('../../benchmarks/pgvector.py', import.meta.url))
  const input = JSON.stringify({
    documents: Object.fromEntries(
      papers.map((p) => [p.id, searchTerms(p.source.title + ' ' + p.source.excerpt)]),
    ),
    queries: Object.fromEntries(
      Array.from(qrels.keys(), (id) => [id, searchTerms(queries.get(id))]),
    ),
  })
  const supplied = args.slice(1)
  const output = JSON.parse(
    execFileSync('uv', ['run', '--no-project', script, ...supplied], {
      input,
      encoding: 'utf8',
      maxBuffer: 16 * 1024 * 1024,
    }),
  )
  const runs = Array.from(qrels, ([id, relevant]) => ({ relevant, ...output[id] }))
  console.log(supplied.length ? 'pgvector / external' : 'pgvector / hashed TF-IDF', summarize(runs))
}
