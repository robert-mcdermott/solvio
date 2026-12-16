import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import {
  associationExample,
  suggestColumns,
  analyzeAssociations,
  associationSnapshot,
  associationCSV,
  score,
  expected,
  threshold,
} from '../src/association.ts'
import { parseTable } from '../src/dataset.ts'
import { chatSkill } from '../src/skillCatalog.ts'
import { plotRequest, recallSource } from '../src/chartRecall.ts'
import { fitsChat, selectedValue, modelSummary } from '../src/chatFigures.ts'

function run(input = associationExample, measure = 'beta') {
  const table = parseTable(input, ',', true)
  return analyzeAssociations(table, suggestColumns(table), 'GRCh38', measure)
}
const small = 'ID,CHR,BP,P,build\nv1,chrX,2,0.0001,hg38\nv2,1,100,0.2,GRCh38\nv3,Y,5,NA,GRCh38'
test('plots retain ranks, observed zeros in scores, ties, exclusion IDs and denominators', () => {
  const { figure: f, missing } = run(small + '\nv4,23,7,1,hg38\nv5,2,1,0.2,hg38')
  assert.deepEqual(missing, ['v3'])
  assert.deepEqual(
    f.variants.map((v) => [v.name, v.rank, v.chr]),
    [
      ['v1', 1, 23],
      ['v2', 2, 1],
      ['v5', 3, 2],
      ['v4', 4, 23],
    ],
  )
  assert.equal(f.measure, 'none')
  assert.equal(threshold(f.total), 0.01)
  assert.ok(Math.abs(expected(1, f.tested) - Math.log10(8)) < 1e-14)
  assert.equal(score(f.variants[0].p), 4)
  assert.ok(score(f.variants.at(-1).p) === 0)
  assert.match(associationCSV(f, missing), /"v3".*"Missing p"/)
})
test('reject mixed builds, repeated loci, coordinate, allele and probability errors', () => {
  for (const invalid of ['0', '-1', '1e-305', '<0.001', '1.1', 'NaN', 'Infinity', '12%'])
    assert.throws(() => run(small.replace('0.0001', invalid)), /p-values/)
  assert.throws(() => run(small.replace('hg38', 'hg19')), /genome build/)
  assert.throws(() => run(small.replace('chrX,2', 'chrX,156040896')), /position/)
  assert.throws(() => run(small.replace('chrX,2', 'chr1,100')), /duplicates/)
  assert.throws(() => run(small.replace('chrX', 'chrM')), /position/)
  assert.throws(() => run(small.replace('v2', 'V1')), /unique/)
  assert.throws(() => run(associationExample, 'OR'), /scale/)
  assert.throws(() => run(associationExample.replace(',A,G,', ',A,A,')), /allele/)
  assert.throws(() => run('chr,pos,p,ea,other_allele\n1,8,.01,A,C\n1,8,.2,C,A'), /duplicates/)
  assert.throws(
    () => run('chr,pos,p,ea,other_allele,OR\n1,8,.01,A,C,0\n1,9,.2,C,A,1', 'OR'),
    /positive/,
  )
})
test('chat routes analysis, recalls the saved variant and never puts the arrays into model context', () => {
  assert.equal(chatSkill('/gwas'), 'association')
  assert.equal(chatSkill('Plot my GWAS summary statistics'), 'association')
  assert.equal(chatSkill('Explain Manhattan plots'), undefined)
  assert.equal(plotRequest('Show the Q–Q plot again'), 'association')
  const { figure: f } = run()
  const source = { figure: f, text: 'summary', chart: { title: 'Variant associations', rows: [] } }
  const saved = { id: 's', status: 'complete', plan: { savedAnalysis: true }, attachment: source }
  const query = 'Show SIM-429 on the Manhattan plot'
  const match = recallSource([saved], undefined, query)
  assert.equal(f.variants[match.index].name, 'SIM-429')
  assert.equal(recallSource([saved], 'other', query), undefined)
  assert.equal(modelSummary(source).figure, undefined)
  assert.match(selectedValue(source.chart, f, match.index).detail, /GRCh38.*beta.*8400/)
  assert.ok(fitsChat(f))
})
test('large association snapshots retain original rank and selected row', () => {
  const { figure: f } = run(
    'chr,pos,p\n' +
      Array.from({ length: 50000 }, (_, i) => [1, i + 1, (i + 1) / 50000].join(',')).join('\n'),
  )
  const fig = associationSnapshot(f, 21002)
  assert.equal(fig.variants[fig.initial].rank, 21003)
  assert.equal(fig.tested, 50000)
  assert.equal(fig.variants.at(-1).rank, 50000)
  assert.ok(fig.variants.length <= 600 && fitsChat(fig))
})
test('synthetic Manhattan heights, Q–Q coordinates and Bonferroni calls agree with R', (t) => {
  const r = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
 options(digits=16)
 x=read.csv(file("stdin"))
 p=sort(x$p_value)
 write.table(cbind(-log10(p),-log10(ppoints(length(p),a=0.5)),p.adjust(p,"bonferroni")<=0.05),row.names=FALSE,col.names=FALSE)
 `,
    ],
    { input: associationExample + '\n', encoding: 'utf8' },
  )
  if (r.error?.code === 'ENOENT') return t.skip('R unavailable')
  assert.equal(r.status, 0, r.stderr)
  const { figure: f } = run()
  const rows = r.stdout.trim().split('\n')
  assert.equal(rows.length, f.tested)
  rows.forEach((line, i) => {
    const [y, x, pass] = line.split(/\s+/).map(Number)
    const v = f.variants[i]
    assert.ok(Math.abs(score(v.p) - y) < 1e-12)
    assert.ok(Math.abs(expected(v.rank, f.tested) - x) < 1e-12)
    assert.equal(v.p <= threshold(f.total), Boolean(pass))
  })
})

test('GWAS accepts Catalog double precision betas and gives scale-specific errors', () => {
  const rows =
    'rsid,chr,bp,p,ea,other_allele,beta\nrs1,2,101,0.1,T,C,-0.11653381625595151\nrs2,2,103,0.8,A,C,0'
  assert.equal(run(rows).figure.variants[0].effect, -0.11653381625595151)
  assert.throws(() => run(rows.replace('95151', '951511')), /numeric beta/)
})
