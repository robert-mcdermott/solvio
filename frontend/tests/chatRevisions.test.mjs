import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { initialExpression, expressionExample } from '../src/expression.ts'
import { initialSurvival, survivalExample } from '../src/survival.ts'
import { initialPlan, exampleStudies } from '../src/forest.ts'
import { makeRecord, reproduce, recalculate } from '../src/chatReplay.ts'
import {
  revisionSource,
  missingExpressionSettings,
  exampleRevision,
  proposeRevision,
  previewRevision,
} from '../src/chatRevisions.ts'

async function fixture(text, plan) {
  const table = await readDataset(new File([text], 'private.csv'), text === expressionExample)
  const settings = plan(table)
  const calc = recalculate(table, settings, true)
  const run = await makeRecord({ input: table.sha256, report: calc.report, settings })
  const saved = { ...calc.snapshot, figure: calc.figure, run }
  const propose = (q) => proposeRevision(q, settings)
  const revise = (q) => previewRevision(table, saved, propose(q))
  assert.ok(propose(exampleRevision(settings))?.settings)
  return { saved, table, propose, revise }
}
const expression = () =>
  fixture(expressionExample, (t) => ({
    kind: 'expression',
    plan: initialExpression(t),
    filters: { alpha: 0.05, minimum: 1 },
    selected: 9,
  }))

test('a display cutoff request preserves the original tests, selected gene and source', async () => {
  const { saved, table, revise, propose } = await expression()
  const copy = structuredClone(saved)
  const { snapshot } = await revise(
    'Change the fold-change cutoff to 2 and regenerate the volcano plot.',
  )
  assert.deepEqual(saved, copy)
  assert.deepEqual(snapshot.run.settings.filters, { alpha: 0.05, minimum: 2 })
  assert.equal(snapshot.run.input, saved.run.input)
  assert.notEqual(snapshot.run.output, saved.run.output)
  assert.deepEqual(snapshot.figure.genes, saved.figure.genes)
  assert.equal(snapshot.figure.initial, 9)
  assert.equal((await reproduce(table, snapshot)).filters.minimum, 2)
  assert.equal(
    propose('Could you please set the adjusted p-value threshold to .01?').settings.filters.alpha,
    0.01,
  )
  await assert.rejects(
    previewRevision(table, { ...saved, text: 'changed summary' }, propose('Set FDR to .01')),
    /differs/,
  )
  await assert.rejects(
    previewRevision({ ...table, sha256: 'a'.repeat(64) }, saved, propose('Set FDR to .01')),
    /original file/,
  )
})

test('ordinary questions pass through and unsafe partial changes never create a plan', async () => {
  const { propose } = await expression()
  for (const prompt of [
    'What does this cutoff mean?',
    'Why use BH?',
    'Do not change the threshold',
    'Should we change the cutoff to 2?',
    'Explain the volcano plot.',
  ])
    assert.equal(propose(prompt), undefined)
  for (const prompt of [
    'Change the fold-change cutoff to 2 and set FDR to .02',
    'Set FDR to 0',
    'Set the fold-change cutoff to 2 and regenerate the forest plot',
    'Set FDR to 1.5',
    'Use a cutoff of 3',
    'Set absolute log₂ fold change to -1',
    'Set the fold-change cutoff to 1',
    'Set the adjusted p threshold to .1 and filter out missing values',
  ])
    assert.ok(propose(prompt)?.error, prompt)
})

test('correction change recomputes adjusted values while preserving raw p-values', async () => {
  const { revise, saved } = await expression()
  const { snapshot } = await revise('Switch to Bonferroni correction')
  assert.equal(snapshot.figure.correction, 'Bonferroni')
  assert.deepEqual(
    snapshot.figure.genes.map((g) => g.p),
    saved.figure.genes.map((g) => g.p),
  )
  assert.notDeepEqual(
    snapshot.figure.genes.map((g) => g.adjusted),
    saved.figure.genes.map((g) => g.adjusted),
  )
  assert.ok(proposeRevision('Set FDR to 0.01', snapshot.run.settings).error)
})

test('survival revisions respect elapsed units and observed follow-up', async () => {
  const { revise, saved, propose } = await fixture(survivalExample, (t) => ({
    kind: 'survival',
    plan: initialSurvival(t),
    time: 12,
  }))
  const { snapshot } = await revise('Show survival at 6 months')
  assert.equal(snapshot.figure.initial, 6)
  assert.deepEqual(snapshot.figure.curves, saved.figure.curves)
  assert.ok(propose('Show survival at 1 year').error)
  await assert.rejects(revise('Show survival at 900 months'), /follow-up between/)
})

test('forest revisions use original row numbers and identify exclusions', async () => {
  const { revise, table, saved } = await fixture(exampleStudies, (t) => ({
    kind: 'forest',
    plan: initialPlan(t, true),
    omitted: [1],
  }))
  const { snapshot, detail } = await revise('Exclude study row 2')
  assert.match(detail, /Birch 2021/)
  assert.deepEqual(snapshot.run.settings.omitted, [1, 2])
  assert.equal(snapshot.figure.studies.length, saved.figure.studies.length - 1)
  const restored = await previewRevision(
    table,
    snapshot,
    proposeRevision('Restore study row 2', snapshot.run.settings),
  )
  assert.equal(restored.snapshot.run.output, saved.run.output)
  await assert.rejects(revise('Exclude study row 7'), /valid study row/)
  await assert.rejects(revise('Exclude study row 99'), /valid study row/)
})

test('axis changes preserve units and complete pairs and missing rules remain explicit', async () => {
  const { revise, saved } = await fixture(sampleTable, () => ({
    kind: 'table',
    plan: {
      operation: 'scatter',
      x: 'c2',
      y: 'c3',
      unit: 'start',
      yUnit: 'end',
      missing: 'common',
    },
  }))
  const { snapshot } = await revise('Swap the axes')
  assert.equal(snapshot.figure.x, saved.figure.y)
  assert.equal(snapshot.figure.y, saved.figure.x)
  assert.deepEqual(
    snapshot.figure.pairs,
    saved.figure.pairs.map(([x, y]) => [y, x]),
  )
  await assert.rejects(revise('Use blank-only missing values'), /data row 5/)
  const counts = await fixture('Group\nStudy\nNA\nControl\n', () => ({
    kind: 'table',
    plan: { operation: 'counts', x: 'c1', y: null, unit: '', yUnit: '', missing: 'common' },
  }))
  const change = await counts.revise('Use blank-only missing values')
  assert.equal(change.snapshot.run.settings.plan.missing, 'blank')
  assert.match(change.snapshot.text, /3 observed/)
})

test('implicit chat revisions stop at unrelated turns, changed projects and incomplete results', async () => {
  const { saved } = await expression()
  const source = {
    id: 'a',
    project_origin: 'one',
    plan: { savedAnalysis: true },
    status: 'complete',
    attachment: saved,
  }
  const question = {
    id: 'b',
    project_origin: 'one',
    plan: { analysisRef: 'a' },
    status: 'complete',
  }
  assert.equal(revisionSource([source], 'one'), source)
  assert.equal(revisionSource([source, question], 'one'), source)
  assert.equal(revisionSource([source, question], 'two'), undefined)
  const other = { ...question, plan: {} }
  assert.equal(revisionSource([source, other], 'one'), undefined)
  assert.equal(revisionSource([source, other], 'one', 'a'), source)
  assert.equal(revisionSource([source], 'one', 'missing'), undefined)
  assert.equal(revisionSource([{ ...source, status: 'running' }], 'one'), undefined)
  assert.equal(
    revisionSource([{ ...source, attachment: { ...saved, run: undefined } }], 'one'),
    undefined,
  )
})

test('FDR follow-ups understand percentages and reject mixed or inconsistent instructions', async () => {
  const { propose, revise } = await expression()
  const { snapshot } = await revise('Can you tighten the FDR to 1% and redraw the plot?')
  assert.equal(snapshot.run.settings.filters.alpha, 0.01)
  assert.equal(propose('Use an FDR of 0.01').settings.filters.alpha, 0.01)
  assert.equal(
    propose('Lower the adjusted p-value to 2 % and redraw the volcano plot').settings.filters.alpha,
    0.02,
  )
  for (const q of [
    'Tighten the FDR to 10%',
    'Lower the FDR to 0.2',
    'Set the fold change to 10%',
    'Set the FDR to 120%',
    'Set FDR to 1% and drop gene X',
  ]) {
    assert.ok(propose(q)?.error, q)
  }
})

test('view-only chart changes offer recovery only for the relevant saved volcano plot', async () => {
  const { saved } = await expression()
  const source = {
    id: 'source',
    attachment: { ...saved, run: undefined },
    project_origin: 'one',
    plan: { savedAnalysis: true },
    status: 'complete',
  }
  assert.equal(revisionSource([source], 'one', undefined, true), source)
  assert.equal(revisionSource([source], 'two', undefined, true), undefined)
  assert.equal(
    missingExpressionSettings('Can you tighten the FDR to 1% and redraw the plot?'),
    true,
  )
  assert.equal(missingExpressionSettings('What is the current FDR cutoff?'), false)
})
