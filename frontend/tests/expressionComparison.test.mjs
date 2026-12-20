import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  cohortSources,
  compareExpression,
  comparisonCSV,
  comparisonIssue,
} from '../src/expressionComparison.ts'
import { expressionComparisonRequest, expressionCohorts } from '../src/investigationPlan.ts'
import { expressionPathways } from '../src/expressionPathways.ts'
import { readSets } from '../src/locus.ts'

const filters = { alpha: 0.05, minimum: 1 }
const library = { source: 'Synthetic', count: 3, sha256: 'fixture' }
const sets = readSets('Group\tna\tA\tB\tC\tD\nSecond\tna\tE\nAbsent\tna\tY')
function saved(input) {
  return {
    chart: { synthetic: true },
    figure: {
      kind: 'volcano',
      baseline: 'Ref',
      contrast: 'Case',
      correction: 'BH',
      ...filters,
      pathways: { library },
    },
    run: { input, settings: { kind: 'expression', plan: { method: 'import' } } },
  }
}
function build(input, effects) {
  const report = {
    sha256: input,
    genes: Object.entries(effects).map(([name, effect]) => ({
      name,
      effect,
      adjusted: 0.05,
      p: 0.01,
    })),
  }
  return { report, pathways: expressionPathways(report, filters, library, sets) }
}

test('comparison intent keeps evidence and new analyses separate and uses the latest revision per input', () => {
  for (const q of [
    'Compare pathways across my saved expression results',
    'Which genes are shared between these cohorts?',
    'Investigate disagreements across my expression cohorts using published evidence',
    'Why do these cohorts disagree on pathway enrichment?',
    'Draft Results and Discussion for my cross-cohort expression analysis',
    'Can you compare gene effects in both datasets?',
  ])
    assert.ok(expressionComparisonRequest(q), q)
  for (const q of [
    'Compare my results with published gene studies',
    'Compare my cohorts',
    'Interpret gene effects in published cohorts',
    'Explain gene differences between our cohorts without using saved data',
    'Do not compare my pathway analyses',
    'How do I analyze expression?',
    'Investigate the pathways in both cohorts',
  ])
    assert.ok(!expressionComparisonRequest(q), q)
  const choices = ['x', 'y', 'x', 'z'].map((id, i) => ({ source: saved(id), i }))
  choices.splice(1, 0, { source: {} })
  assert.deepEqual(
    expressionCohorts(choices).map((r) => r.i),
    [1, 2, 3],
  )
})

test('excludes repeated inputs, incompatible designs, and incomplete or reordered verifications', () => {
  assert.match(comparisonIssue(cohortSources([saved('x'), saved('x')])), /distinct/)
  const sources = cohortSources([saved('x'), saved('y')])
  for (const key of Object.keys(sources[1].design)) {
    const other = structuredClone(sources)
    other[1].design[key] = 'changed'
    assert.match(comparisonIssue(other), /different/)
  }
  assert.throws(() => compareExpression(sources, new Map()), /Verify/)
  assert.throws(
    () => compareExpression(sources, new Map([['A1', build('y', { A: 1, B: 0 })]])),
    /Verify/,
  )
})

test('aligns by ID and distinguishes unmapped, missing, below cutoff and mixed effects across three studies', async () => {
  const sources = cohortSources([saved('x'), {}, saved('y'), saved('z')])
  const verified = new Map([
    ['A4', build('z', { A: 1, B: 2, C: 0, D: 0.2, E: 1, '=X': -2 })],
    ['A1', build('x', { A: 1, B: -1, C: 1, D: 0.1, E: 1, '=X': -2 })],
    ['A3', build('y', { D: 1, B: -2, A: 1, C: 0.1, '=X': -1 })],
  ])
  const data = compareExpression(sources, verified)
  assert.equal(data.background, 4)
  assert.equal(data.covered, 1)
  assert.equal(data.enriched.length, 0)
  assert.equal(data.tested, 5)
  assert.equal(data.consistent, 2)
  assert.equal(data.shared.length, 3)
  const first = data.paths.find((r) => r.name === 'Group')
  assert.equal(first.hitCount, 4)
  assert.equal(first.sharedHits, 2)
  const gene = (name) => data.genes.find((r) => r.name === name)
  assert.equal(gene('B').status, 'Mixed directions')
  assert.equal(gene('C').status, 'Below cutoff in one or more')
  assert.equal(gene('E').status, 'Missing')
  assert.equal(gene('E').values[1], undefined)
  assert.equal(gene('=X').status, 'Same direction')
  const csv = await comparisonCSV(data, true).text()
  assert.match(csv, /"'=X"/)
  assert.match(csv, /"A3 log2 FC"/)
  assert.match(csv, /"","","","Missing"/)
})

test('equal overlap counts can come from disjoint gene hits', () => {
  const data = compareExpression(
    cohortSources([saved('x'), saved('y')]),
    new Map([
      ['A1', build('x', { A: 1, B: 0 })],
      ['A2', build('y', { A: 0, B: 1 })],
    ]),
  )
  const path = data.paths.find((r) => r.name === 'Group')
  assert.equal(path.sharedHits, 0)
  assert.equal(path.hitCount, 2)
  assert.equal(data.shared.length, 0)
})
