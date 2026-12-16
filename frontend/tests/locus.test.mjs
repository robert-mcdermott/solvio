import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { parseTable } from '../src/dataset.ts'
import {
  analyzeAssociations,
  suggestColumns,
  associationSnapshot,
  associationCSV,
} from '../src/association.ts'
import { readGenes, readSets, annotate, enrich, region, pathwayCSV, geneCSV } from '../src/locus.ts'

const table = parseTable(
  'CHR,BP,P\n1,100,.002\n1,110,.003\n1,111,.3\n1,500,.7\n1,600,NA\nX,100,.2',
  ',',
)
const f = analyzeAssociations(table, suggestColumns(table), 'GRCh37', 'none').figure
const spans =
  'gene,chromosome,start,end,build\nA,1,100,110,GRCh37\nB,1,110,115,GRCh37\nC,1,500,500,GRCh37\nD,X,100,100,GRCh37\nE,1,600,600,GRCh37'
const genes = (text = spans) => readGenes(parseTable(text, ','), 'GRCh37')
const a = annotate(f, genes())
const sets = readSets('Pair\tna\tA\tB\tB\tE\nControl\tna\tC\tD\nAbsent\tna\tOTHER')

test('windows clip to one chromosome and preserve full ranks and missing denominator', () => {
  const loc = region(f, 0, 10)
  assert.deepEqual(loc, { chr: 1, start: 90, end: 110, indices: [0, 1] })
  assert.equal(region(f, 0, 1000).start, 1)
  assert.equal(f.total, 6)
  assert.equal(f.tested, 5)
  assert.deepEqual(a.names, [['A'], ['A', 'B'], ['D'], ['B'], ['C']])
  assert.deepEqual([...a.hits], ['A', 'B'])
  assert.equal(a.background.size, 4)
  assert.match(geneCSV(f, a), /"A B"/)
  assert.throws(() => annotate({ ...f, tested: 6 }, genes()), /original/)
})
test('regional files keep scope through replay, omit the cutoff and cannot enrich', () => {
  const r = analyzeAssociations(table, suggestColumns(table), 'GRCh37', 'none', true)
  const exported = parseTable(associationCSV(r.figure, r.missing), ',', true)
  assert.throws(
    () => analyzeAssociations(exported, suggestColumns(exported), 'GRCh37', 'none'),
    /regional extract/,
  )
  assert.equal(associationSnapshot(r.figure, 1).regional, true)
  assert.match(associationCSV(r.figure, r.missing), /"","",.*Regional extract/)
  assert.throws(() => enrich(annotate(r.figure, genes()), sets), /full test set/)
})
test('input validation rejects wrong builds, ambiguous intervals, malformed sets and unmatched libraries', () => {
  for (const s of [
    'A,1,1,2,GRCh37',
    'Z,1,1,2,GRCh38',
    'Z,1,0,20,GRCh37',
    'Z,1,5,2,GRCh37',
    'Z,24,5,80000000,GRCh37',
  ]) {
    assert.throws(() => genes(spans + '\n' + s))
  }
  for (const s of ['', 'A\tna', 'A\tna\tB\nA\tna\tC', 'A\tna\tinvalid name'])
    assert.throws(() => readSets(s))
  assert.throws(() => enrich(a, readSets('Test\tna\ta\tb')), /No gene IDs/)
  assert.throws(() => enrich({ ...a, hits: new Set() }, sets), /both/)
  assert.throws(() => enrich({ ...a, hits: a.background }, sets), /both/)
})
test('one vote per gene and BH includes sets with no coverage or overlap', () => {
  const rows = enrich(a, sets)
  assert.equal(rows[0].original, 3)
  assert.equal(rows[0].size, 2)
  assert.ok(Math.abs(rows[0].p - 1 / 6) < 1e-12)
  assert.ok(Math.abs(rows[0].q - 0.5) < 1e-12)
  assert.deepEqual(
    rows.slice(1).map((r) => r.q),
    [1, 1],
  )
  assert.match(pathwayCSV(a, rows), /"A B"/)
})
test('upper tails and multiplicity match independent R phyper and p.adjust', (t) => {
  const ids = Array.from({ length: 1000 }, (_, i) => 'G' + i)
  const sample = { background: new Set(ids), hits: new Set(ids.slice(0, 70)) }
  const groups = [
    [0, 0],
    [1, 1],
    [50, 1],
    [50, 5],
    [50, 20],
    [100, 50],
    [900, 69],
    [1000, 70],
  ]
  const rows = enrich(
    sample,
    groups.map(([K, k], i) => ({
      name: String(i),
      ids: [...ids.slice(0, k), ...ids.slice(70, 70 + K - k)],
    })),
  )
  const r = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      'K=c(0,1,50,50,50,100,900,1000);k=c(0,1,1,5,20,50,69,70);p=phyper(k-1,K,1000-K,70,lower.tail=FALSE);options(digits=16);cat(p,p.adjust(p,"BH"))',
    ],
    { encoding: 'utf8' },
  )
  if (r.error?.code === 'ENOENT') return t.skip('Rscript unavailable')
  assert.equal(r.status, 0, r.stderr)
  const ref = r.stdout.trim().split(/\s+/).map(Number)
  for (const row of rows) {
    assert.ok(Math.abs(row.p / ref[+row.name] - 1) < 1e-10)
    assert.ok(Math.abs(row.q / ref[+row.name + groups.length] - 1) < 1e-10)
  }
})
