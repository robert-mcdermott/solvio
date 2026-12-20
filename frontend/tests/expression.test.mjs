import assert from 'node:assert/strict'
import { test } from 'node:test'
import { spawnSync } from 'node:child_process'
import { parseTable, readDataset } from '../src/dataset.ts'
import { adjustP, twoSidedT, variancePrior } from '../src/expressionStats.ts'
import {
  expressionExample,
  initialExpression,
  expressionDraft,
  analyzeExpression,
  direction,
  runRecord,
  expressionCSV,
  reopenExpression,
  planProblem,
} from '../src/expression.ts'

const matrix = { ...parseTable(expressionExample, ','), sha256: 'abc' }
const plan = initialExpression(matrix)
const filters = { alpha: 0.05, minimum: 1 }
function near(x, y, tolerance = 1e-8) {
  assert.ok(Math.abs(x - y) <= Math.max(1e-300, Math.abs(y)) * tolerance, x + ' vs ' + y)
}

test('two-sided t distribution, pooled prior and adjustments preserve input order and ties', () => {
  near(twoSidedT(-1, 1), 0.5)
  near(twoSidedT(2.2281388519649385, 10), 0.05)
  near(twoSidedT(0, 10), 1)
  near(twoSidedT(1.96, 1000000), 0.04999606766, 1e-6)
  assert.deepEqual(variancePrior(Array(10).fill(2), 4), { scale: 2, df: null })
  const p = [0.05, 0.001, 0.9, 0.05, 0.8]
  adjustP(p, 'BH').forEach((v, i) => near(v, [1 / 12, 0.005, 0.9, 1 / 12, 0.9][i]))
  assert.deepEqual(adjustP(p, 'Bonferroni'), [0.25, 0.005, 1, 0.25, 1])
  assert.throws(() => adjustP([NaN], 'BH'))
  assert.throws(() => adjustP([1.01], 'BH'))
})

test('synthetic matrix, contrast reversal, display thresholds, fingerprint and counts', () => {
  const report = analyzeExpression(matrix, plan)
  near(report.prior.df, 4.701624938717584)
  near(report.prior.scale, 0.16703043842878085)
  const g = report.genes[0]
  assert.equal(g.name, 'GATA3')
  near(g.effect, -3.322, 0.0002)
  near(g.adjusted, 2.439536474191223e-8)
  const rev = analyzeExpression(matrix, {
    ...plan,
    reference: plan.comparison,
    comparison: plan.reference,
    baseline: plan.contrast,
    contrast: plan.baseline,
  })
  near(rev.genes[0].effect, -g.effect)
  near(rev.genes[0].p, g.p)
  assert.equal(direction(g, filters), 'Lower')
  assert.equal(direction(g, { ...filters, minimum: 4 }), 'Other')
  const record = runRecord(report, filters)
  assert.deepEqual(record.counts, { Higher: 38, Lower: 39, Other: 523 })
  const text = JSON.stringify(record)
  assert.doesNotMatch(text, /GATA3|KRT5|Basal_1/)
  assert.deepEqual(reopenExpression(matrix, text), { plan, filters })
  assert.throws(() => reopenExpression({ ...matrix, sha256: 'def' }, text), /fingerprint/)
  record.counts.Higher++
  assert.throws(() => reopenExpression(matrix, JSON.stringify(record)), /summary/)
  assert.throws(
    () =>
      reopenExpression(matrix, JSON.stringify({ ...record, filters: { alpha: 0, minimum: 1 } })),
    /threshold/,
  )
})

test('full import adjusts over all tested genes, reports missing tests and exports literal text', () => {
  const table = parseTable(
    'Gene,log2FoldChange,unadjusted_p,padj\n=A,2,.01,.2\nB,-2,.04,.3\nC,0,.06,.9\nD,NA,NA,NA\nE,1,0,0',
    ',',
  )
  const settings = { ...initialExpression(table), baseline: 'A', contrast: 'B' }
  assert.equal(settings.method, 'import')
  const report = analyzeExpression(table, settings)
  assert.deepEqual(report.skipped, [{ row: 4, name: 'D', reason: 'No raw p-value' }])
  assert.equal(report.genes.length, 4)
  assert.equal(report.genes[0].p, 0)
  near(report.genes[1].adjusted, 0.02)
  near(report.genes[2].adjusted, (0.04 * 4) / 3)
  table.rows[0][1] = '-3.1234567890123457'
  assert.equal(analyzeExpression(table, settings).genes[1].effect, -3.1234567890123457)
  const csv = expressionCSV(report, filters)
  assert.match(csv, /"'=A"/)
  assert.match(csv, /No raw p-value/)
  assert.equal(csv.trim().split('\n').length, 6)
  assert.match(planProblem(table, { ...settings, p: 3 }), /unadjusted/)
  assert.match(planProblem(table, { ...settings, effect: 0 }), /distinct/)
  assert.match(planProblem(table, { ...settings, baseline: 'b' }), /distinct/)
  for (const p of ['-1', '1.5', '1e-900', '0x1', '<.05', 'Inf']) {
    table.rows[0][2] = p
    assert.throws(() => analyzeExpression(table, settings), /raw p-value/)
  }
})

test('sample membership, count guard, incomplete genes and constant measurements', () => {
  const table = parseTable('Gene,a,b,c,d,e,f\nA,1,2,3,3,4,5\nB,3,3,3,1,1,1\nC,,3,3,4,4,4', ',')
  const settings = { ...plan, method: 'welch', reference: [1, 2, 3], comparison: [4, 5, 6] }
  assert.throws(() => analyzeExpression(table, settings), /counts/)
  table.rows[0][1] = '1.5'
  const report = analyzeExpression(table, settings)
  assert.equal(report.genes.length, 1)
  assert.deepEqual(
    report.skipped.map((s) => s.reason),
    ['No within-group variation', 'Incomplete expression'],
  )
  assert.match(planProblem(table, { ...settings, comparison: [3, 4, 5] }), /distinct/)
  assert.match(planProblem(table, { ...settings, comparison: [4, 5] }), /three independent/)
  assert.throws(() => analyzeExpression(table, { ...settings, method: 'moderated' }), /10 testable/)
  table.rows[1][0] = 'A'
  assert.throws(() => analyzeExpression(table, settings), /Repeated/)
  table.rows[1][0] = ''
  assert.throws(() => analyzeExpression(table, settings), /identifier/)
})

test('large file allowance stays opt-in and bounded', async () => {
  const csv =
    'Gene,logFC,p\n' +
    Array.from({ length: 50000 }, (_, i) => 'Feature_' + i + ',2.54,0.01325\n').join('')
  const f = new File([csv], 'expression.csv')
  await assert.rejects(readDataset(f), /1 MiB/)
  assert.equal((await readDataset(f, true)).rows.length, 50000)
  assert.throws(() => parseTable(csv + 'extra,1,.001', ',', true), /50,000/)
  const header = Array.from({ length: 100 }, (_, i) => 'x' + i).join(',') + '\n'
  assert.throws(() => parseTable(header.repeat(10002), ',', true), /1,000,000/)
})

test('all 600 genes agree with independent R limma, p.adjust and Welch calculations', (t) => {
  const r = spawnSync(
    'Rscript',
    [
      '--vanilla',
      '-e',
      `
  if(!requireNamespace("limma",quietly=TRUE)) quit(status=77)
  library(limma)
  d=as.matrix(read.csv(file("stdin"),row.names=1))
  fit=eBayes(lmFit(d,cbind(1,rep(c(0,1),each=6))))
  options(digits=16)
  p=fit$p.value[,2]
  write.table(cbind(fit$coefficients[,2],fit$t[,2],p,p.adjust(p,"BH"),p.adjust(p,"bonferroni"),apply(d,1,function(v)t.test(v[7:12],v[1:6])$p.value)),row.names=FALSE,col.names=FALSE,sep=",")
  `,
    ],
    { input: expressionExample, encoding: 'utf8', timeout: 15000 },
  )
  if (r.error?.code === 'ENOENT' || r.status === 77) return t.skip('R with limma unavailable')
  assert.equal(r.status, 0, r.stderr)
  const expected = r.stdout
    .trim()
    .split('\n')
    .map((line) => line.split(',').map(Number))
  assert.equal(expected.length, 600)
  for (const gene of analyzeExpression(matrix, plan).genes) {
    const row = expected[gene.row - 1]
    ;[gene.effect, gene.t, gene.p, gene.adjusted].forEach((v, i) => near(v, row[i], 1e-7))
  }
  for (const gene of analyzeExpression(matrix, { ...plan, correction: 'Bonferroni' }).genes)
    near(gene.adjusted, expected[gene.row - 1][4], 1e-7)
  for (const gene of analyzeExpression(matrix, { ...plan, method: 'welch' }).genes)
    near(gene.p, expected[gene.row - 1][5], 1e-7)
})

test('limma TSV imports the feature ID and raw P.Value, preserving the complete family', () => {
  const table = parseTable(
    'feature_id\tlogFC\tAveExpr\tt\tP.Value\tadj.P.Val\tB\nA\t2\t7\t4\t0.01\t0.02\t0\nB\t-1\t5\t-1\t0.4\t0.4\t-3\n',
    '\t',
  )
  const settings = { ...initialExpression(table), baseline: 'Luminal', contrast: 'Basal' }
  assert.equal(settings.method, 'import')
  assert.deepEqual([settings.gene, settings.effect, settings.p], [0, 1, 4])
  const report = analyzeExpression(table, settings)
  assert.deepEqual(
    report.genes.map((g) => [g.name, g.effect, g.adjusted]),
    [
      ['A', 2, 0.02],
      ['B', -1, 0.4],
    ],
  )
  assert.match(planProblem(table, { ...settings, p: 5 }), /unadjusted/)
})

test('explicit contrasts propose numbered sets in the requested direction and still require review', () => {
  const data = {
    columns: [
      'gene',
      'Case_3',
      'Case_1',
      'Control2',
      'Case_2',
      'Control1',
      'Control3',
      'annotation',
    ],
    rows: [],
  }
  const draft = expressionDraft(data, 'Make a volcano plot for Case vs Control')
  assert.deepEqual(draft.plan.comparison, [1, 2, 4])
  assert.deepEqual(draft.plan.reference, [3, 5, 6])
  assert.equal(draft.plan.baseline, 'Control')
  assert.equal(draft.plan.contrast, 'Case')
  assert.deepEqual(
    expressionDraft(data, 'Make a volcano plot for Case vs Control in my TSV, run pathway enrichment.').plan,
    draft.plan,
  )
  assert.deepEqual(
    expressionDraft(data, 'Compare differential expression in Control versus Case').plan.reference,
    [1, 2, 4],
  )
  for (const text of [
    'Case vs Case',
    'Case vs Control excluding Control1',
    'Case vs Control and run pathway enrichment excluding Control1',
    'Control vs Other',
    'Case vs Control and plot',
    'Case vs Control vs Case',
  ]) {
    assert.deepEqual(expressionDraft(data, 'Show a volcano plot for ' + text).plan.reference, [])
  }
  for (const extra of ['CASE.1', 'Case_01']) {
    assert.deepEqual(
      expressionDraft(
        { ...data, columns: [...data.columns, extra] },
        'Show a volcano plot for Case vs Control',
      ).plan.reference,
      [],
    )
  }
})
