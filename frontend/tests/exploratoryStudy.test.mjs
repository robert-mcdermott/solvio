import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { schema } from '../src/dataPlans.ts'
import { exploratoryGoal, inquiryPlan } from '../src/exploratoryGoal.ts'
import { investigateTable } from '../src/exploratoryStudy.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { tableExecution } from '../src/execution.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { inquiryScript } from '../src/studyScript.ts'

const table = (csv) => ({ ...parseTable(csv, ','), sha256: 'a'.repeat(64) })
const data = table(
  'patient_id,age,CRP,arm\n' +
    Array.from({ length: 24 }, (_, i) =>
      ['secret' + i, i + 20, 10 + i + (i % 3), i % 2 ? 'A' : 'B'].join(','),
    ).join('\n'),
)
const fields = schema(data)
const ask =
  'Investigate whether CRP differs by arm in this CSV. Check for unexpected findings and run a sensitivity analysis.'
const plan = inquiryPlan(ask, fields)

test('chat dispatch and local column roles respect the objective', () => {
  for (const q of [
    ask,
    'Profile my dataset and investigate unusual findings',
    'Do a multi-step exploratory analysis of my CSV',
    'Investigate the relationship between CRP and age in my CSV',
  ]) {
    assert.equal(suggestTool(q, []).id, 'plan_browser')
    assert.equal(tableExecution(q, fields).kind, 'exploratory')
  }
  assert.deepEqual(plan, { outcome: 'c3', predictor: 'c4', method: 'groups' })
  assert.deepEqual(inquiryPlan('Does age predict CRP? Check robustness.', fields), {
    outcome: 'c3',
    predictor: 'c2',
    method: 'auto',
  })
  assert.equal(
    inquiryPlan('Explore my dataset and investigate unusual findings.', fields).outcome,
    '',
  )
  assert.equal(inquiryPlan('Compare CRP by age and arm.', fields).predictor, '')
  assert.equal(inquiryPlan('Investigate patient_id vs CRP.', fields).outcome, '')
  for (const q of [
    'Find papers on sensitivity analyses by age',
    'Compare CRP by arm where age > 40. Check sensitivity.',
    'Investigate CRP by arm in Podman. Include a report.',
    'Check robustness of the adjusted CRP analysis by arm.',
    'Investigate paired outcomes in my CSV and check robustness.',
    'Explain how to investigate unexpected findings in my data.',
    'What stands out in my dataset?',
    'Review the diagnostic accuracy studies and compare sensitivity by age.',
  ])
    assert.equal(exploratoryGoal(q, true), false, q)
})

test('missingness, within-group fences and sensitivity changes are kept separate', () => {
  const t = table('CRP,arm\n1,A\n2,A\n3,A\n4,A\n100,A\nNA,A\n5,B\n6,B\n7,B\n8,B\n9,B\n7,')
  const result = investigateTable(t, inquiryPlan(ask, schema(t)))
  const { investigation: c } = result.figure
  assert.equal(c.rule, 'fences')
  assert.equal(c.refit.n, 9)
  assert.equal(result.figure.n, 10)
  assert.equal(result.figure.series[0][1], 22)
  assert.equal(c.refit.series[0][1], 2.5)
  assert.match(result.snapshot.text, /Direction changes \(including zero\) · 1/)
  assert.match(result.snapshot.text, /missingness ranges from 0% to 16.667%/)
  assert.match(result.snapshot.text, /1 missing predictor · 1 missing outcome/)
  assert.equal(c.profile.n, 12)
})

test('a failed sensitivity fit never replaces the original estimate or drops a group', () => {
  const t = table('CRP,arm\n1,A\n9,A\n3,B\n5,B')
  const result = investigateTable(t, inquiryPlan(ask, schema(t)))
  assert.equal(result.figure.n, 4)
  assert.equal(result.figure.investigation.refit, undefined)
  assert.match(result.snapshot.text, /Sensitivity fit withheld.*variation/)
  const repeated = table('CRP,arm,subject_id\n1,A,P\n3,A,P\n4,B,Q\n5,B,R')
  assert.throws(
    () => investigateTable(repeated, inquiryPlan(ask, schema(repeated))),
    /repeated identifiers/,
  )
})

test('verify all figures before revising on the same table and selecting a different method', async () => {
  const study = investigateTable(data, plan)
  const settings = { kind: 'exploratory', plan }
  const run = await makeRecord({ input: data.sha256, settings, report: study.report })
  const saved = { ...study.snapshot, figure: study.figure, run }
  assert.equal(saved.figure.investigation.rule, 'influence')
  assert.equal(saved.figure.investigation.refit.n, 23)
  assert.doesNotMatch(JSON.stringify(saved), /secret|patient_id|matrix|cooks/)
  const edit = proposeRevision('Change the predictor to age', settings)
  const { snapshot } = await previewRevision(data, saved, edit)
  assert.equal(snapshot.figure.method, 'curve')
  assert.equal(snapshot.figure.investigation.rule, 'influence')
  assert.equal(snapshot.figure.investigation.refit.n, 23)
  assert.match(snapshot.text, /HC3 95% CI/)
  assert.doesNotMatch(
    inquiryScript(snapshot.run.settings.plan, snapshot.figure),
    /CRP|age|patient_id/,
  )
  await reproduce(data, snapshot)
  await assert.rejects(reproduce({ ...data, sha256: 'b'.repeat(64) }, saved), /original file/)
  const changed = structuredClone(saved)
  changed.figure.investigation.refit.series[0][1] += 1
  await assert.rejects(previewRevision(data, changed, edit), /differs/)
  await assert.rejects(
    previewRevision(data, saved, proposeRevision('Change outcome to patient_id', settings)),
    /unique measurement/,
  )
})
