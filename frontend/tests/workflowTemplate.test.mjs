import test from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import {
  makeTemplate,
  readTemplate,
  templateRequest,
  templateLimit,
} from '../src/workflowTemplate.ts'
import { runLibrarySteps, applyTemplate } from '../src/libraryWorkflow.ts'
import { reproduce } from '../src/chatReplay.ts'
import { hash } from '../src/visits.ts'

const file = new File(
  ['arm,score,age,unused\nactive,1,10,raw\nactive,2,20,raw\nplacebo,3,30,raw\nplacebo,4,40,raw'],
  'one.csv',
)
const a = await readDataset(file)
const saved = await runLibrarySteps(
  a,
  'Count arm, summarize score, compare score by arm, then plot score versus age in this table',
)
const first = { id: 'first', number: 1, format: 'csv' }
const second = { id: 'second', number: 2, format: 'csv' }
saved.run.files = [first]
const spec = await makeTemplate(saved, file)
const b = await readDataset(
  new File(['age,score,arm\n21,3,control\n30,5,control\n50,6,treated\n60,7,treated'], 'two.csv'),
)
async function load(data, name = 'test.workflow.json', digest) {
  const raw = typeof data === 'string' ? data : JSON.stringify(data)
  return readTemplate(new File([raw], name), digest ?? (await hash(raw)))
}

test('a reusable workflow includes only required columns and calculation choices', async () => {
  assert.equal(spec.steps.length, 4)
  assert.equal(spec.focus, 3)
  assert.equal(spec.python, false)
  assert.deepEqual(await load(spec), spec)
  assert.doesNotMatch(JSON.stringify(spec), /active|placebo|unused|raw|one.csv|first|[a-f0-9]{64}/)
  await assert.rejects(makeTemplate(saved, new File(['a,b\n1,2'], 'one.csv')), /fingerprint/i)
  await assert.rejects(makeTemplate({ ...saved, text: 'tampered' }, file))
  await assert.rejects(makeTemplate({ ...saved, run: { ...saved.run, files: [] } }, file))
})

test('rebinds reordered columns, recomputes results and reproduces both individual and paired runs', async () => {
  const result = await applyTemplate(spec, [b], [second])
  assert.equal(result.run.input, b.sha256)
  assert.notEqual(result.run.output, saved.run.output)
  assert.equal(result.run.settings.plan.focus, 3)
  assert.match(result.text, /control/)
  await reproduce(b, result)
  const both = await applyTemplate(spec, [a, b], [first, second])
  assert.equal(both.run.settings.plan.external, b.sha256)
  assert.equal(both.run.settings.plan.standardize, 'pooled')
  await reproduce(a, both, b)
  await assert.rejects(applyTemplate(spec, [a, b], [first, first]), /different library files/)
})

test('mismatched data types, missing fields and repeated measurements stop the run', async () => {
  for (const [header, error] of [
    ['age,marker,arm', /exact header/],
    ['visit,score,arm', /clustered/],
    ['age,arm,score', /exact header/],
  ]) {
    const data = await readDataset(
      new File([header + '\n1,2,A\n2,3,B\n3,4,B\n4,5,A\n'], 'invalid.csv'),
    )
    await assert.rejects(applyTemplate(spec, [a, data], [first, second]), error)
  }
})

test('only a bounded, fingerprinted specification with supported steps can be applied', async () => {
  const [counts, summary, , scatter] = spec.steps
  for (const bad of [
    'not json',
    ' '.repeat(templateLimit + 1),
    { ...spec, version: 'newer' },
    { ...spec, python: 'yes' },
    { ...spec, missing: 'ignore' },
    { ...spec, focus: 4 },
    { ...spec, focus: 0.5 },
    { ...spec, source: '@me/file.csv' },
    { ...spec, focus: 0, steps: [counts, counts] },
    { ...spec, focus: 0, steps: [counts] },
    { ...spec, focus: 0, steps: [...spec.steps, summary] },
    { ...spec, focus: 0, steps: [counts, { ...summary, operation: 'script' }] },
    {
      ...spec,
      focus: 0,
      steps: [counts, { ...summary, x: { ...summary.x, label: 'participant_id' } }],
    },
    { ...spec, focus: 0, steps: [counts, { ...summary, x: { ...summary.x, label: 'age\nbad' } }] },
    { ...spec, focus: 0, steps: [counts, { ...summary, x: { ...summary.x, label: 'arm' } }] },
    { ...spec, focus: 0, steps: [counts, { ...summary, x: { ...summary.x, formula: 'age' } }] },
    { ...spec, focus: 0, steps: [counts, { ...scatter, y: counts.x }] },
    { ...spec, focus: 0, steps: [counts, { ...scatter, y: scatter.x }] },
  ])
    await assert.rejects(load(bad), /unmodified/)
  await assert.rejects(load(spec, 'bad.json'), /unmodified/)
  await assert.rejects(load(spec, undefined, a.sha256), /fingerprint/)
})

test('recognizes explicit one- and two-file template requests without dropping extra requirements', () => {
  assert.deepEqual(templateRequest('Run this table on this table.'), { tables: 1, python: false })
  assert.deepEqual(
    templateRequest(
      'Please apply the template this table to this table and this table. Verify with Python.',
    ),
    { tables: 2, python: true },
  )
  for (const s of [
    'Run this table',
    'Run this table on this table for women only',
    'Use this table with this table in R',
    'Do not run this table on this table',
    'Run this table on this table and this table and this table',
  ])
    assert.equal(templateRequest(s), undefined)
})
