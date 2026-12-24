import assert from 'node:assert/strict'
import test from 'node:test'
import { reproduce } from '../src/chatReplay.ts'
import { readDataset } from '../src/dataset.ts'
import {
  applyTemplate,
  codedGroupGoal,
  compareLibraryInputs,
  librarySteps,
  reviseWorkflow,
  runLibrarySteps,
} from '../src/libraryWorkflow.ts'
import { makeTemplate } from '../src/workflowTemplate.ts'

const pin = { id: 'a', number: 1, format: 'csv' }
const other = { id: 'b', number: 2, format: 'csv' }
const question = 'Compare response by stage in this table.'
const goal = 'Summarize response, compare response by stage'
const data = new File(['stage,response\n0,4\n1,8\n1,10\n2,12\nNA,60\n0,NA'], 'a.csv')
const a = await readDataset(data)
const b = await readDataset(new File(['response,stage\n1,0\n2,0\n3,1\n4,2\n5,3'], 'b.csv'))

test('exact numeric groups preserve zero and missing labels and remain distinct from correlations', async () => {
  assert.equal(codedGroupGoal(a, question), goal)
  assert.equal(codedGroupGoal(a, 'Plot response by stage in this table.'), goal)
  assert.equal(codedGroupGoal(a, 'Box plot of response by stage in this table.'), goal)
  const both = await runLibrarySteps(
    a,
    'Correlate response with stage, then plot response by stage',
  )
  assert.equal(both.figure.kind, 'grouped')
  assert.equal(both.run.settings.plan.focus, 1)
  assert.deepEqual(librarySteps(question + ' Verify with Python.'), {
    goal,
    action: 'compose',
    python: true,
  })
  const saved = await runLibrarySteps(a, goal)
  saved.run.files = [pin]
  assert.equal(saved.figure.kind, 'grouped')
  assert.match(saved.text, /Numeric group codes are labels/)
  const result = await reproduce(a, saved)
  assert.deepEqual(
    result.results[1].report.groups.map((g) => [g.value, g.observed, g.statistics.mean]),
    [
      ['0', 1, 4],
      ['1', 2, 9],
      ['2', 1, 12],
      [null, 1, 60],
    ],
  )
  assert.equal(result.results[1].report.groups[0].missing, 1)
  const revised = await reviseWorkflow(a, saved, { action: 'append', clause: 'count stage' })
  assert.match(revised.text, /4 shared across all steps/)
  const repeated = await runLibrarySteps(b, 'Repeat this workflow on this table', {
    table: a,
    saved,
  })
  assert.equal(repeated.run.settings.plan.steps[1].y, 'c2')
  const explicit = await runLibrarySteps(a, 'Summarize response, correlate response with stage')
  assert.equal(explicit.figure.kind, 'scatter')
  assert.doesNotMatch(explicit.text, /Numeric group codes/)
})

test('saved numeric group templates match reordered data and compare composition on measured shared codes', async () => {
  const original = await runLibrarySteps(a, goal)
  original.run.files = [pin]
  const spec = await makeTemplate(original, data)
  assert.deepEqual(spec.steps[1].y, { label: 'stage', kind: 'number' })
  const saved = await applyTemplate(spec, [a, b], [pin, other])
  const direct = await compareLibraryInputs(a, b, goal, [pin, other])
  assert.equal(saved.run.output, direct.run.output)
  assert.match(saved.text, /Numeric group codes/)
  const result = await reproduce(a, saved, b)
  const mix = result.report.composition[1]
  assert.deepEqual(
    mix.weights.map((w) => w.label),
    ['0', '1', '2'],
  )
  assert.equal(mix.observed.leftMean, 8.5)
  assert.equal(mix.observed.rightMean, 2.5)
  const relabelled = await readDataset(new File(['response,stage\n1,A\n2,A\n3,B\n4,B'], 'b.csv'))
  await assert.rejects(applyTemplate(spec, [relabelled], [other]), /exact header and data type/)
})

test('invalid or ambiguous numeric groups stop a new analysis, revision and template run', async () => {
  const source = await runLibrarySteps(a, goal)
  source.run.files = [pin]
  const spec = await makeTemplate(source, data)
  for (const [codes, error] of [
    [['1', '1.0', '2', '2'], /multiple spellings/],
    [['1', '01', '02', '02'], /multiple spellings/],
    [['-9', '1', '1', '2'], /nonnegative integer/],
    [['0', '0.5', '0.5', '1'], /nonnegative integer/],
    [['1', '2', '3', '4'], /repeated/],
    [['1', '1', 'NA', 'NA'], /2 to 12/],
    [[...Array.from({ length: 13 }, (_, i) => String(i)), '0'], /2 to 12/],
  ]) {
    const rows = codes.map((value, i) => [String(i + 1), value].join(','))
    const t = await readDataset(new File([['response,stage', ...rows].join('\n')], 'test.csv'))
    await assert.rejects(runLibrarySteps(t, goal), error)
    const base = await runLibrarySteps(t, 'Count stage, summarize response')
    base.run.files = [other]
    await assert.rejects(
      reviseWorkflow(t, base, { action: 'append', clause: 'compare response by stage' }),
      error,
    )
    if (!codes.includes('01')) {
      await assert.rejects(applyTemplate(spec, [t], [other]), error)
      await assert.rejects(compareLibraryInputs(a, t, goal, [pin, other]), error)
    }
  }
})

test('a single request preserves existing two-arm tests and never drops filters or requested engines', async () => {
  const binary = await readDataset(new File(['response,stage\n1,1\n2,1\n3,2\n4,2'], 'b.csv'))
  assert.equal(codedGroupGoal(binary, question), undefined)
  for (const altered of [
    ' for women only',
    ' after adjustment',
    ' on the server',
    ' with a t-test',
    ' for stage 1',
    ' in a container',
    ' without saving',
  ])
    assert.equal(codedGroupGoal(a, question.slice(0, -1) + altered), undefined)
  assert.equal(librarySteps('Using Python, compare response by stage in this table.'), undefined)
  assert.equal(
    librarySteps('Compare response by stage in this table without saving. Verify with Python.'),
    undefined,
  )
})
