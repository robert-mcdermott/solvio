import { analysisGoal } from '../src/toolSuggestions.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import {
  clarificationChoices,
  missingRepair,
  inspectTable,
  asksForGuidance,
  privateColumn,
} from '../src/tableGuide.ts'
import { runWorkflow } from '../src/tableWorkflow.ts'
import { calculate, localPlan, schema, checkPlan } from '../src/dataPlans.ts'

const inspect = (csv) => inspectTable(parseTable(csv, ','))
test('method choices reflect column roles rather than column count', () => {
  const cases = [
    ['id,time,status,arm\na,20,1,A\nb,2,0,B', 'kaplan_meier'],
    ['gene,log2FC,p\nA,2,.1\nB,-1,.02', 'differential_expression'],
    ['study,RR,lower,upper\na,2,1,3\nb,1,.5,2', 'forest_plot'],
    ['rsid,chr,bp,p\na,1,100,.3\nb,2,222,.2', 'association'],
    ['protein,R1,R2,T1,T2\na,1,2,3,2\nb,2,3,4,3', 'proteomics'],
  ]
  for (const [csv, skill] of cases)
    assert.deepEqual(
      inspect(csv).options.map((o) => o.skill),
      [skill],
    )
  assert.equal(inspect('gene,log2FC,padj\nA,2,.1\nB,-1,.02').options.length, 0)
})

test('do not silently compare repeated subjects, missing IDs or competing events', () => {
  for (const csv of [
    'ID,group,extra\np1,a,1\np2,a,4\np1,b,3\np2,b,6',
    'patient_id,arm,age\n1,A,2\n2,B,3\n,A,4',
    'id,time,status\na,1,0\nb,3,1\nc,5,2\nd,6,3',
    'duration,event\n1,0\n2,1',
  ]) {
    assert.equal(inspect(csv).options.length, 0)
    assert.ok(inspect(csv).warnings.length)
  }
  assert.equal(inspect('id,time,status\na,1,0\nb,3,1\nc,5,2').options[0].title, 'Review competing events')
  for (const col of ['Person_ID', 'patientID', 'record number', 'email', 'participant', 'MRN'])
    assert.ok(privateColumn(col))
})

test('suggested workflow checks pairwise variation and preserves the missing denominator', () => {
  const t = parseTable('Participant ID,Baseline,Week 8\n1,5,2\n2,1,NA\n3,2,1\n4,6,3\n5,,4', ',')
  const { options, missing } = inspectTable(t)
  assert.equal(missing, 2)
  assert.equal(options[0].plan.operation, 'followup')
  assert.equal(calculate(t, options[0].plan).report.observed, 4)
  const results = runWorkflow(t, options[1].workflow)
  assert.deepEqual(
    results.map((r) => r.report.observed),
    [4, 4, 3],
  )
  assert.ok(Math.abs(results[2].report.spearman - 1) < 1e-12)
  assert.equal(inspect('mass,score\n1,1\n2,1\n3,1\n,2\n,3').options.length, 0)
  assert.equal(inspect('x,y,z\n1,2,3\n3,4,5\n4,5,6').options.length, 0)
})

test('categorical design variables stay out of scatter suggestions', () => {
  const t = parseTable('id,arm,score\n1,1,3\n2,2,6\n3,3,7\n4,1,5', ',')
  const choice = inspectTable(t).options[0]
  assert.equal(choice.plan.operation, 'groups')
  assert.equal(choice.plan.x, 'c3')
  assert.equal(choice.plan.y, 'c2')
  assert.equal(calculate(t, choice.plan).report.groups.length, 3)
})

test('general requests go to review and explicit requests keep their own intent', () => {
  assert.ok(asksForGuidance('What can we learn from this dataset?'))
  assert.ok(asksForGuidance('Can you analyze my CSV?'))
  assert.equal(asksForGuidance('Test the difference between treatment arms'), false)
})

test('wide tables ask for a focus and respect explicit selections', () => {
  const table = parseTable('id,mass,age,score,month\n1,2,33,1,2\n2,4,50,5,3\n3,5,40,3,4', ',')
  const guide = inspectTable(table)
  assert.deepEqual(
    guide.focusable.map((c) => c.name),
    ['mass', 'age', 'score'],
  )
  assert.equal(guide.options.length, 0)
  assert.equal(inspectTable(table, 0).options.length, 0)
  assert.equal(inspectTable(table, 3).options[0].plan.x, 'c4')
  const scatter = inspectTable(table, 3, 1).options[0].workflow.steps[2]
  assert.deepEqual([scatter.x, scatter.y], ['c4', 'c2'])
  const offline = 'Plot age against score and compare with published studies without searching.'
  assert.equal(analysisGoal(offline), offline)
})

test('flag missing status and invalid times before survival review', () => {
  for (const row of ['c,-1,1', 'c,NA,0', 'c,2,NA']) {
    const result = inspect('id,time,status\na,1,0\nb,3,1\n' + row)
    assert.equal(result.options.length, 0)
    assert.ok(result.warnings.length)
  }
})

test('ask about the ambiguous measurement and only offer a verified missing-value repair', () => {
  const table = parseTable(
    'pulse,activity baseline,activity followup\n50,NA,60\n80,70,90\n70,71,93\n90,81,95',
    ',',
  )
  const fields = schema(table)
  for (const q of [
    'Do pulse and activity track together?',
    'How strongly is pulse associated with activity?',
    'Do pulse and activity move in tandem?',
  ]) {
    const { plan, notice } = localPlan(q, fields)
    assert.match(notice, /Which other measurement.*pulse/)
    assert.equal(plan.x, 'c1')
    assert.equal(plan.y, null)
    assert.ok(checkPlan(table, plan))
    assert.equal(missingRepair(table, plan), undefined)
    const resolved = { ...plan, y: 'c2' }
    assert.equal(missingRepair(table, resolved), 'Treat NA as missing (1 cell)')
    assert.equal(resolved.missing, 'blank')
    assert.equal(calculate(table, { ...resolved, missing: 'common' }).report.observed, 3)
    const invalid = parseTable(
      'pulse,activity baseline,activity followup\n50,NA,60\n80,<LOD,90\n70,71,93\n90,81,95',
      ',',
    )
    assert.equal(missingRepair(invalid, resolved), undefined)
  }
})

test('clarification choices prioritize ambiguous terms and omit coded identifiers', () => {
  const labels = [
    'ID',
    'age',
    'height',
    'weight',
    'arm',
    'pulse',
    'activity baseline',
    'activity followup',
  ]
  const fields = labels.map((label, i) => ({ id: 'c' + (i + 1), label, kind: 'number' }))
  const question = 'Are pulse and activity linked?'
  const { plan } = localPlan(question, fields)
  assert.deepEqual(
    clarificationChoices(fields, plan, question).map((f) => f.label),
    labels.slice(-2),
  )
})
