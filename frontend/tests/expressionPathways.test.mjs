import { test } from 'node:test'
import assert from 'node:assert/strict'
import { pathwayLimit, requestsPathways, wantsExpression } from '../src/expressionIntent.ts'
import { expressionPathways } from '../src/expressionPathways.ts'
import { readSets } from '../src/locus.ts'
import { proposeRevision } from '../src/chatRevisions.ts'
import { suggestTool } from '../src/toolSuggestions.ts'

const filters = { alpha: 0.05, minimum: 1 }
const library = { source: 'Test', count: 3 }
const sets = readSets('Pair\tna\tA\tB\tB\nOther\tna\tC\tD\nNo match\tna\tx')
const genes = ['A', 'B', 'C', 'D', 'X'].map((name, i) => ({
  name,
  effect: i === 0 ? -1 : i === 2 ? 0.5 : 1,
  adjusted: i === 3 ? 0.1 : 0.05,
}))

test('pathways pool both directions, exclude unmatched IDs, and adjust across the full library', () => {
  const { summary, all } = expressionPathways({ genes }, filters, library, sets)
  assert.equal(summary.hits, 2)
  assert.equal(summary.totalHits, 3)
  assert.equal(summary.tested, 5)
  assert.equal(summary.background, 4)
  assert.equal(summary.rows.length, 1)
  assert.equal(summary.rows[0].overlap, 2)
  assert.ok(Math.abs(summary.rows[0].p - 1 / 6) < 1e-10)
  assert.ok(Math.abs(summary.rows[0].q - 0.5) < 1e-10)
  assert.equal(all[2].q, 1)
  assert.ok(!JSON.stringify(summary).includes('"matched"'))
  assert.throws(
    () => expressionPathways({ genes: genes.slice(-1) }, filters, library, sets),
    /No tested IDs/,
  )
  for (const alpha of [0.01, 1]) {
    assert.throws(
      () => expressionPathways({ genes }, { alpha, minimum: 0 }, library, sets),
      /both sides/,
    )
  }
})

test('pathway requests keep analysis and investigation review in chat', () => {
  const goal =
    'Make a volcano plot for Case vs Control, run pathway enrichment and compare with published studies.'
  const hint = suggestTool(goal, ['PubMed'])
  assert.equal(hint.id, 'differential_expression')
  assert.equal(hint.evidence, true)
  assert.equal(suggestTool(goal, []), undefined)
  assert.ok(requestsPathways(goal))
  for (const prompt of ['without pathways', 'skip pathway enrichment', 'use GSEA for pathways'])
    assert.equal(requestsPathways(prompt), false)
  const settings = { kind: 'expression', filters }
  assert.ok(proposeRevision('Run Reactome enrichment on this result.', settings).pathways)
  assert.equal(proposeRevision('Do not add pathway enrichment', settings), undefined)
  assert.equal(proposeRevision('Run pathway enrichment', { kind: 'survival' }), undefined)
})

test('researchers can start from an expression question without naming a plot', () => {
  for (const question of [
    'Which pathways are enriched in my gene expression results?',
    'Run Reactome enrichment on our limma results',
    'Perform pathway enrichment using my expression matrix',
  ]) {
    assert.ok(wantsExpression(question))
    const plan = suggestTool(question + ' and compare with the literature', ['PubMed'])
    assert.equal(plan?.id, 'differential_expression')
    assert.equal(plan.evidence, true)
  }
  const goal =
    'Investigate the top two enriched pathways in my expression results and prepare a cited report.'
  assert.equal(suggestTool(goal, ['PubMed']).evidence, true)
  assert.equal(pathwayLimit(goal), 2)
  assert.equal(pathwayLimit('Which pathways are enriched?'), 3)
  assert.equal(pathwayLimit('Review only one of the pathways'), 1)
  assert.equal(pathwayLimit('Run pathway enrichment'), 1)
  assert.equal(wantsExpression('Run GSEA on my gene expression results'), false)
  assert.equal(wantsExpression('Which pathways are enriched in my GWAS results?'), false)
  assert.notEqual(
    suggestTool('Find published papers about pathways in gene expression data', ['PubMed'])?.kind,
    'table',
  )
})
