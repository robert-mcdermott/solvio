// No network. Run with a separately obtained copy of the public regional table.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import {
  analyzeAssociations,
  suggestColumns,
  expected,
  score,
} from '../frontend/src/association.ts'
import { parseTable } from '../frontend/src/dataset.ts'
import { gunzipSync } from 'node:zlib'
import { readGenes, readSets, annotate, region } from '../frontend/src/locus.ts'

const bytes = readFileSync(process.argv[2])
assert.equal(
  createHash('sha256').update(bytes).digest('hex'),
  '5953e1dc1c23052d43ba309dea7cab19869700b0152607eb3ac82901c4b8d956',
)
const output = execFileSync(
  'Rscript',
  ['--vanilla', fileURLToPath(new URL('./gwas_reference.R', import.meta.url)), process.argv[2]],
  { encoding: 'utf8' },
)
const table = parseTable(output, '\t', true)
const ref = table.rows
// Exercise the browser sort with a different input order while preserving ties.
const input = { ...table, rows: ref.slice().sort((a, b) => +a[1] - b[1]) }
const fields = suggestColumns(input)
const { figure: f } = analyzeAssociations(
  input,
  { ...fields, ea: -1, other: -1, effect: -1 },
  'GRCh37',
  'none',
  true,
)
assert.ok(f.regional)
assert.equal(f.tested, 1990)
const byId = new Map(ref.map((r) => [r[2], r]))
for (const [i, v] of f.variants.entries()) {
  const r = byId.get(v.name)
  assert.equal(v.chr, +r[0])
  assert.equal(v.bp, +r[1])
  assert.equal(v.p, +ref[i][5])
  assert.equal(v.rank, i + 1)
  assert.ok(Math.abs(score(v.p) - +r[12]) < 1e-12)
  assert.ok(Math.abs(expected(v.rank, f.tested) - +ref[i][13]) < 1e-12)
  assert.equal(region(f, i, 50000).indices.length, +r[14])
}
const snps = {
  ...input,
  rows: input.rows.filter((r) => [r[3], r[4]].every((a) => /^[ACGT]$/.test(a))),
}
assert.equal(snps.rows.length, 1965)
for (const v of analyzeAssociations(snps, fields, 'GRCh37', 'beta', true).figure.variants) {
  const r = byId.get(v.name)
  assert.deepEqual([v.other, v.ea, v.effect], [r[3], r[4], +r[6]])
}
console.log(
  'PASS · 1,990 regional ranks, positions, heights, Q–Q coordinates and ±50 kb counts · 1,965 allele and beta mappings · 25 I/D omitted from allele checks only',
)

// Check reproducible coverage on the published regions with the installed
// release. These counts are regression targets, not biological ground truth.
function installed(name) {
  const url = new URL('../frontend/src/references/' + name + '.bin', import.meta.url)
  return gunzipSync(readFileSync(url)).toString('utf8')
}
const genes = readGenes(parseTable(installed('GRCh37'), '\t', true), 'GRCh37')
const mapped = annotate(f, genes)
assert.equal(mapped.mapped, 1135)
assert.equal(mapped.background.size, 14)
const id = f.variants.findIndex((v) => v.name === 'rs7574865')
assert.deepEqual(mapped.names[id], ['STAT4'])
assert.equal(readSets(installed('pathways')).filter((s) => s.ids.includes('STAT4')).length, 14)
assert.equal(mapped.hits.size, 0)
console.log(
  'PASS · 1,135 overlaps across 14 genes · rs7574865 in STAT4 · 14 pathway memberships · no regional enrichment',
)

// Optional browser input. Preserve every position, omit the unsupported I/D
// allele columns and all effects, and identify the limited scope explicitly.
if (process.argv[3]) {
  const lines = [
    'chromosome\tposition\trsid\tp_value\tbuild\tscope',
    ...input.rows.map((r) => [r[0], r[1], r[2], r[5], 'GRCh37', 'Regional extract'].join('\t')),
  ]
  writeFileSync(process.argv[3], lines.join('\n') + '\n', { flag: 'wx' })
}
