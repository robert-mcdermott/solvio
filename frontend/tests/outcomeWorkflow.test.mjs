import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { runLibrarySteps, librarySteps } from '../src/libraryWorkflow.ts'
import { outcomePlan, outcomeRequest } from '../src/outcomeWorkflow.ts'
import { labInvestigationRequest, planPipeline, pipelineRequest } from '../src/workflowPipeline.ts'
import { replayCalculation } from '../src/chatReplay.ts'

const dataset = (csv) => ({ ...parseTable(csv, ','), sha256: 'e'.repeat(64) })
const input = dataset(
  'patient_id,stage,arm,crp,age,lab,year\n' +
    Array.from({ length: 40 }, (_, i) =>
      [
        i + 1,
        i === 0 ? 'NA' : i % 3,
        i % 2 ? 'treated' : 'control',
        i === 5 ? 'NA' : (i % 7) + i * 2,
        i === 3 ? 'NA' : i + 25,
        i * 3 + 2,
        2020 + i,
      ].join(','),
    ).join('\n'),
)
const pin = { id: 'version', format: 'csv', number: 1 }
const question = 'What can we learn about CRP in this table?'

test('route focused questions without swallowing constraints or hand-picked analyses', () => {
  for (const prompt of [
    question,
    'In this table, what stands out about CRP?',
    'Could you investigate CRP in this table?',
    'Tell me about CRP in this table.',
  ]) {
    assert.equal(outcomeRequest(prompt), 'CRP')
    assert.equal(librarySteps(prompt).python, true)
  }
  for (const other of [
    'Explore CRP by age in this table',
    'Investigate what predicts CRP in this table',
    'Explore CRP in this table without saving',
    'Explore CRP in this table in Podman',
    'Explore CRP in this table and check the literature',
    'What stands out in this table?',
    'Do not explore CRP in this table',
  ]) {
    assert.equal(outcomeRequest(other), undefined)
  }
  assert.equal(pipelineRequest('Run the follow-up checks in Python and R.'), true)
  assert.equal(pipelineRequest('Run the follow-up checks in Python and R for women only.'), false)
})

test('choose by overlap rather than signal and preflight all stages on the reproduced input', async () => {
  const saved = await runLibrarySteps(input, question)
  saved.run.files = [pin]
  const { settings } = saved.run
  assert.equal(settings.screen, 'coverage-v1')
  assert.deepEqual(
    settings.plan.steps.map((s) => [s.operation, s.x, s.y]),
    [
      ['summary', 'c4', null],
      ['counts', 'c3', null],
      ['groups', 'c4', 'c3'],
      ['scatter', 'c6', 'c4'],
    ],
  )
  assert.match(saved.text, /39 pairs/)
  const changed = {
    ...input,
    rows: input.rows.map((r, i) => r.map((v, j) => (j === 3 && i !== 5 ? String(75 - i) : v))),
  }
  assert.deepEqual(outcomePlan(changed, 'CRP'), settings.plan)
  await replayCalculation(input, saved)
  const { stages } = await planPipeline(input, saved)
  assert.deepEqual(
    stages.map((s) => [s.analysis.verifyR, s.analysis.explore.method, s.rows]),
    [
      [true, 'groups', 39],
      [true, 'curve', 39],
    ],
  )
  await assert.rejects(planPipeline(changed, saved), /differs/)
  await assert.rejects(planPipeline(input, { ...saved, text: 'other result' }), /differs/)
  await assert.rejects(planPipeline({ ...input, sha256: 'a'.repeat(64) }, saved), /original file/)
  settings.plan.steps[3].x = 'c5'
  await assert.rejects(planPipeline(input, saved), /no longer matches/)
})

test('do not manufacture comparisons for identifiers, codes, repeated rows or unresolved measurements', () => {
  for (const target of ['patient id', 'arm', 'stage', 'year', 'cr'])
    assert.throws(() => outcomePlan(input, target), /continuous measurement/)
  assert.throws(
    () => outcomePlan({ ...input, rows: [...input.rows, input.rows[0]] }, 'crp'),
    /identifiers/,
  )
  assert.throws(
    () => outcomePlan(dataset('value,id\n1,1\n2,2\n3,3\n4,4\n5,5\n6,6'), 'value'),
    /eligible/,
  )
  assert.throws(
    () =>
      outcomePlan(
        { ...input, columns: input.columns.map((c) => (c === 'lab' ? 'CRP' : c)) },
        'crp',
      ),
    /continuous measurement/,
  )
})

test('no staged partial analysis if a later model cannot fit', async () => {
  const small = { ...input, rows: input.rows.slice(0, 10) }
  const saved = await runLibrarySteps(small, question)
  saved.run.files = [pin]
  await assert.rejects(planPipeline(small, saved), /12 complete rows.*No container jobs started/)
})

test('recognize direct investigations and follow-ups without discarding restrictions', () => {
  const prompt = 'Investigate sepal length in this table and write a report.'
  assert.equal(librarySteps(prompt).investigate, true)
  const direct = librarySteps('Investigate CRP in this table and check which conclusions hold up.')
  assert.equal(direct.alternatives, true)
  assert.equal(direct.outcome, 'CRP')
  assert.equal(librarySteps('Investigate CRP in this table and test alternative analyses without sharing')?.alternatives, undefined)
  assert.equal(librarySteps(prompt).outcome, 'sepal length')
  assert.equal(librarySteps('Explore sepal length in this table').investigate, undefined)
  assert.equal(librarySteps('Investigate CRP in this table and write a report adjusted for age')?.investigate, undefined)
  assert.equal(labInvestigationRequest('Check the robustness of these results and prepare a scientific report.'), true)
  assert.equal(labInvestigationRequest('Investigate these findings without sharing'), false)
})
