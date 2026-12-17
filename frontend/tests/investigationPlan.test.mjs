import assert from 'node:assert/strict'
import { test } from 'node:test'
import { walkingFile, readDataset, parseTable } from '../src/dataset.ts'
import { calculate, localPlan, modelPlan, projection } from '../src/dataPlans.ts'
import {
  checkInvestigationPlan,
  investigationFields,
  reportRequest,
  investigationOrigins,
  selectedFields,
  walkingQuestion,
} from '../src/investigationPlan.ts'
import { tableSummary } from '../src/resultSummary.ts'
import { makeRecord, recalculate, reproduce } from '../src/chatReplay.ts'

const table = await readDataset(walkingFile())
const fields = investigationFields(table)
const { plan } = localPlan(walkingQuestion, fields)

test('planning uses only reviewed labels, kinds and IDs, preserving original column positions', () => {
  assert.deepEqual(
    fields.map((f) => f.id),
    ['c2', 'c3', 'c4'],
  )
  const selected = selectedFields(
    fields.map((f, i) => ({ ...f, label: ['Before', ' After ', ' '][i] })),
  )
  const request = projection(
    'Plot before vs after',
    selected,
    { id: 'test', model: 'example', provider: 'test' },
    'off',
  )
  assert.deepEqual(request.columns, [
    { id: 'c2', label: 'Before', kind: 'number' },
    { id: 'c3', label: 'After', kind: 'number' },
  ])
  assert.doesNotMatch(JSON.stringify(request), /P01|Participant|Site|walking|\.csv|rows/)
  const raw = { operation: 'scatter', x: 'c2', y: 'c3', missing: 'blank' }
  assert.deepEqual(modelPlan(raw, selected), plan)
  for (const patch of [
    { x: 'c1' },
    { x: 'c4' },
    { y: 'c2' },
    { code: 'text' },
    { operation: 'paired_change' },
  ])
    assert.throws(() => modelPlan({ ...raw, ...patch }, selected))
  assert.match(
    checkInvestigationPlan(table, fields.slice(1), plan, walkingQuestion),
    /reviewed list/,
  )
})

test('a reviewed walking-distance analysis replays from the synthetic input', async () => {
  assert.equal(checkInvestigationPlan(table, fields, plan, walkingQuestion), '')
  const settings = { kind: 'table', plan }
  const { snapshot, figure, report } = recalculate(table, settings, true)
  assert.equal(snapshot.chart.synthetic, true)
  assert.equal(figure.pairs.length, 10)
  assert.equal(report.missing, 2)
  const run = await makeRecord({ settings, input: table.sha256, report })
  const repeated = await reproduce(table, { ...snapshot, figure, run })
  assert.deepEqual(repeated.figure, figure)
  assert.doesNotMatch(JSON.stringify(snapshot), /P01/)
})

test('preflight checks visits, declared units, types and variation before approval', () => {
  const check = (patch, question = walkingQuestion) =>
    checkInvestigationPlan(table, fields, { ...plan, ...patch }, question)
  assert.match(check({ yUnit: 'ft' }), /unit conflicts/)
  assert.match(check({}, 'Plot baseline and week 12'), /visit differs/)
  assert.match(check({ x: 'c4' }), /numeric column/)
  assert.match(check({ x: 'c3', y: 'c2', operation: 'followup' }), /follow-up/)
  for (const values of ['1,2\n2,\n,3', '1,2\n1,3', '1,2\n2,2']) {
    const t = parseTable('X,Y\n' + values, ',')
    assert.match(
      checkInvestigationPlan(t, investigationFields(t), { ...plan, x: 'c1', y: 'c2' }, ''),
      /complete pairs/,
    )
  }
  const missing = parseTable('Baseline,Week 8\n1,2\n2,3\n,', ',')
  assert.match(
    checkInvestigationPlan(
      missing,
      investigationFields(missing),
      { ...plan, operation: 'followup', x: 'c1', y: 'c2' },
      '',
    ),
    /Both follow-up groups/,
  )
})

test('eligible descriptive plans can produce a reviewable summary', () => {
  for (const [operation, x, y] of [
    ['summary', 'c2', null],
    ['counts', 'c4', null],
    ['groups', 'c3', 'c4'],
    ['followup', 'c2', 'c3'],
  ]) {
    const draft = { ...plan, operation, x, y }
    assert.equal(checkInvestigationPlan(table, fields, draft, ''), '')
    assert.ok(tableSummary(calculate(table, draft), true).chart.rows.length)
  }
})

test('a new analysis from a saved chart goes back to its approved investigation', () => {
  const round = {
    id: 'one',
    mode: 'investigation',
    status: 'complete',
    plan: { orchestrated: true, checkpoint: 'approved' },
  }
  const latest = { ...round, id: 'two' }
  const rounds = [
    round,
    latest,
    { ...round, id: 'third', project_origin: 'outside' },
    { ...round, id: 'failed', status: 'failed' },
  ]
  const results = ['one', 'third', 'failed', undefined].map((investigationRef, i) => ({
    turn: { id: 'saved' + i, plan: { savedAnalysis: true, investigationRef } },
  }))
  const origins = investigationOrigins(rounds, results)
  assert.equal(origins.get('one'), round)
  assert.equal(origins.get('saved0'), round)
  assert.equal(origins.get('saved1'), undefined)
  assert.equal(origins.get('saved2'), undefined)
  assert.equal(origins.get('saved3'), latest)
})

test('report previews distinguish existing results, figure requests and new research', () => {
  assert.equal(reportRequest('Make me a report')?.figures, false)
  assert.deepEqual(reportRequest('Create a cited report with figures from both analyses'), {
    figures: true,
    evidence: true,
    latest: false,
  })
  assert.deepEqual(reportRequest('Could you export my latest result in a report without charts?'), {
    figures: false,
    evidence: false,
    latest: true,
  })
  for (const question of [
    'Write a report on lung cancer screening results',
    'Explain this report',
    'Plot these results',
    'Search PubMed and create a report with my findings',
  ]) {
    assert.equal(reportRequest(question), undefined)
  }
})
