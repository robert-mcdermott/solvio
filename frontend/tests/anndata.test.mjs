import test from 'node:test'
import assert from 'node:assert/strict'
import {
  coverageIssue,
  verifyCoverage,
  fileIssue,
  isAnnData,
  suggestions,
  mappingIssue,
  verifyInspection,
} from '../src/anndata.ts'
import {
  localIntent,
  exampleQuestion,
  pairedQuestion,
  validateIntent,
  scopeMapping,
  planIssue,
  missingness,
  workflow,
  intentFor,
} from '../src/anndataPlan.ts'
import { readWorkflow, saveWorkflow } from '../src/anndataWorkflow.ts'
import {
  compareRuns,
  confirmInventory,
  manualPlan,
  received,
  resumePaired,
  saveRequest,
  summaryCheckpoint,
} from '../src/anndataHistory.ts'
import { hash } from '../src/visits.ts'

const fields = {
  donor_id: { distinct: 3 },
  subject: { distinct: 2 },
  sample_id: { distinct: 5 },
  visit: { distinct: 0 },
}
const report = {
  schema: 'solvio.anndata.inventory.v1',
  inventory: { sha256: 'abc', fields },
  candidates: {
    donor: ['donor_id', 'subject'],
    sample: ['sample_id'],
    condition: [],
    visit: ['visit'],
  },
}

test('AnnData requires a local pilot and a nonempty bounded file', () => {
  const file = { name: 'sample.H5AD', size: 32 * 1024 ** 2 }
  assert.equal(isAnnData(file), true)
  assert.equal(isAnnData({ name: 'sample.h5ad.csv' }), false)
  assert.ok(fileIssue(file, false))
  assert.equal(fileIssue(file, true), undefined)
  assert.ok(fileIssue({ ...file, size: file.size + 1 }, true))
  assert.ok(fileIssue({ ...file, size: 0 }, true))
})

test('ambiguous, absent and all-missing roles stay unmapped', () => {
  const selected = suggestions(report)
  assert.deepEqual(selected, { donor: '', sample: 'sample_id', condition: '', visit: '' })
  assert.equal(mappingIssue(report, selected), undefined)
  for (const donor of ['sample_id', 'visit', '__proto__', 'unknown'])
    assert.ok(mappingIssue(report, { ...selected, donor }))
  assert.ok(mappingIssue(report, { ...selected, sample: '' }))
})

test('bind results to original file bytes and inventory version', async () => {
  assert.equal(await hash(new TextEncoder().encode('abc').buffer), await hash('abc'))
  assert.equal(verifyInspection(report, 'abc'), report)
  assert.throws(() => verifyInspection(report, 'def'))
  assert.throws(() => verifyInspection({ ...report, schema: 'other' }, 'abc'))
})

test('coverage needs a reviewed donor and a bounded dimension', () => {
  const selected = { donor: 'donor_id', condition: '', sample: 'sample_id', visit: '' }
  assert.ok(coverageIssue(report, selected))
  assert.ok(coverageIssue(report, { ...selected, donor: '', visit: 'subject' }))
  assert.equal(coverageIssue(report, { ...selected, visit: 'subject' }), undefined)
  const large = { inventory: { fields: { ...fields, time: { distinct: 9 } } } }
  assert.ok(coverageIssue(large, { ...selected, visit: 'time' }))
})

test('match coverage to image, input, mapping, counts and missing annotations', () => {
  const mapping = { donor: 'id', condition: '', sample: '', visit: 'week' }
  const donor = { distinct: 3, missing: 2 }
  const inventory = {
    sha256: 'checked',
    observations: 5,
    fields: { id: donor, week: { distinct: 1, missing: 1 } },
  }
  const plan = { operation: 'anndata.coverage.v1', sha256: 'checked', image: 'abc', mapping }
  const coverage = {
    plan,
    counts: { donor, sample: null, observations: 5 },
    groups: [
      {
        condition: null,
        counts: { observations: 5 },
        visits: [
          { visit: '1', counts: { observations: 4 } },
          { visit: null, counts: { observations: 1 } },
        ],
      },
    ],
  }
  const review = { inventory, image: 'abc' }
  assert.equal(verifyCoverage(coverage, review, mapping), coverage)
  assert.throws(() => verifyCoverage(coverage, { ...review, image: 'changed' }, mapping))
  assert.throws(() => verifyCoverage(coverage, review, { ...mapping, visit: '' }))
  inventory.fields.week.missing = 0
  assert.throws(() => verifyCoverage(coverage, review, mapping))
})

test('local questions select bounded steps without implicitly enabling sample access', () => {
  const both = localIntent(exampleQuestion)
  assert.deepEqual(both, {
    groupBy: 'both',
    steps: ['missingness', 'coverage', 'complete_visits', 'donor_plot'],
  })
  assert.deepEqual(localIntent('Plot observations by cohort'), {
    groupBy: 'condition',
    steps: ['missingness', 'coverage', 'observation_plot'],
  })
  assert.deepEqual(localIntent('Check sample IDs by time point'), {
    groupBy: 'visit',
    steps: ['missingness', 'coverage', 'sample_ids'],
  })
  assert.deepEqual(localIntent('Which fields have missing values?'), {
    groupBy: 'none',
    steps: ['missingness'],
  })
  for (const q of [
    'Compare differential expression by cohort',
    'Run Python to count donors by visit',
    'Which donors attended every visit?',
    'Count donors at week 4 only',
    'Summarize this',
    'plot a violin chart',
    '',
  ])
    assert.equal(localIntent(q), null)
})

test('reject unsupported steps, invalid dependencies, repeated actions and extra fields', () => {
  const valid = localIntent(exampleQuestion)
  for (const invalid of [
    null,
    {},
    [],
    { ...valid, code: 'run' },
    { ...valid, groupBy: 'condition' },
    { ...valid, groupBy: 'none' },
    ...[
      [],
      ['missingness', 'coverage', 'exec'],
      ['coverage'],
      ['missingness', 'coverage', 'sample_ids', 'sample_ids'],
      ['missingness', 'coverage', 'donor_plot', 'sample_ids'],
      ['missingness', 'coverage', 'observation_plot', 'donor_plot'],
    ].map((steps) => ({ ...valid, steps })),
  ]) {
    assert.throws(() => validateIntent(invalid))
  }
  for (const axis of ['none', 'condition', 'visit', 'both']) {
    for (const figure of ['none', 'observation_plot', 'donor_plot']) {
      const plan = intentFor(axis, true, true, figure)
      assert.deepEqual(validateIntent(plan), plan)
    }
  }
})

test('grouping choices restrict fields and require an explicit decision on missing roles', () => {
  const data = {
    inventory: {
      fields: { d: { distinct: 3 }, v: { distinct: 2 }, c: { distinct: 2 }, s: { distinct: 8 } },
    },
  }
  const selection = { donor: 'd', sample: 's', condition: 'c', visit: 'v' }
  const intent = localIntent('Count donors at every visit')
  assert.deepEqual(scopeMapping(selection, intent), {
    donor: 'd',
    sample: '',
    condition: '',
    visit: 'v',
  })
  assert.equal(planIssue(data, selection, intent), undefined)
  assert.match(planIssue(data, { ...selection, visit: '' }, intent), /visit/)
  assert.match(planIssue(data, { ...selection, visit: 'd' }, intent), /different/)
  data.inventory.fields.v.distinct = 1
  assert.match(planIssue(data, selection, intent), /two recorded/)
  assert.equal(planIssue(data, selection, intentFor('visit', false, false, 'none')), undefined)
  assert.match(
    planIssue(data, { ...selection, sample: '' }, intentFor('visit', false, true, 'none')),
    /sample/,
  )
})

test('annotation audit uses existing counts and export excludes the draft and model request', () => {
  const rows = missingness({
    inventory: {
      observations: 5,
      fields: { score: { missing: 1 }, visit: { missing: 3 }, subject: { missing: 0 } },
    },
  })
  assert.deepEqual(
    rows.map((row) => [row.field, row.recorded]),
    [
      ['visit', 2],
      ['score', 4],
      ['subject', 5],
    ],
  )
  const intent = localIntent(exampleQuestion)
  assert.deepEqual(
    workflow({
      intent,
      source: 'Browser rules',
      edited: true,
      question: 'private draft',
      usage: 'hidden',
    }),
    { version: 1, source: 'Browser rules', edited: true, ...intent },
  )
})

const inspection = {
  image: 'a'.repeat(64),
  environment: { script: 'b'.repeat(64), lock: 'c'.repeat(64) },
  inventory: {
    sha256: 'd'.repeat(64),
    observations: 40,
    fields: {
      donor_id: { units: null, distinct: 10 },
      specimen: { units: null, distinct: 20 },
      arm: { units: null, distinct: 2 },
      visit: { units: 'week', distinct: 3 },
    },
  },
}
const selected = { donor: 'donor_id', sample: 'specimen', condition: 'arm', visit: 'visit' }
const savedIntent = localIntent(exampleQuestion)
const savedContent = saveWorkflow(inspection, savedIntent, selected)
const asFile = (obj) => new Blob([JSON.stringify(obj)])

test('workflow exports use only required fields, versioned steps and runner pins', async () => {
  const saved = JSON.parse(savedContent)
  assert.deepEqual(saved, {
    schema: 'solvio.anndata.workflow.v1',
    intent: savedIntent,
    fields: {
      donor: { name: 'donor_id', units: null },
      condition: { name: 'arm', units: null },
      visit: { name: 'visit', units: 'week' },
    },
    runner: { image: inspection.image, ...inspection.environment },
  })
  const other = structuredClone(inspection)
  other.inventory.sha256 = 'e'.repeat(64)
  const { mapping, proposal } = await readWorkflow(new Blob([savedContent]), other)
  assert.deepEqual(mapping, { ...selected, sample: '' })
  assert.deepEqual(workflow(proposal), {
    version: 1,
    ...savedIntent,
    edited: false,
    source: 'Saved workflow',
    reusedWorkflowSha256: await hash(savedContent),
  })
  assert.equal(saveWorkflow(other, proposal.intent, mapping), savedContent)
  assert.throws(() => saveWorkflow(inspection, savedIntent, { ...selected, donor: '' }), /donor/)
})

test('annotation-only reuse carries no mapping and sample checks require their own field', async () => {
  for (const axis of ['none', 'condition', 'visit', 'both']) {
    const intent = intentFor(axis, true, true, 'observation_plot')
    const file = new Blob([saveWorkflow(inspection, intent, selected)])
    const { fields, mapping, proposal } = await readWorkflow(file, inspection)
    assert.deepEqual(proposal.intent, intent)
    assert.deepEqual(mapping, scopeMapping(selected, intent))
    assert.equal(fields.length, axis === 'none' ? 0 : axis === 'both' ? 4 : 3)
  }
})

test('reuse never guesses a replacement for renamed, empty or changed-unit fields', async () => {
  const other = structuredClone(inspection)
  const fields = other.inventory.fields
  fields.subject = fields.donor_id
  delete fields.donor_id
  fields.arm.distinct = 0
  fields.visit.units = 'day'
  const review = await readWorkflow(new Blob([savedContent]), other)
  assert.deepEqual(review.mapping, { donor: '', sample: '', condition: '', visit: '' })
  assert.deepEqual(
    review.fields.map((f) => f.issue),
    ['Field absent', 'No recorded values', 'Units changed to day'],
  )
  assert.match(planIssue(other, review.mapping, review.proposal.intent), /donor/)
  fields.arm.distinct = 2
  fields.visit.distinct = 1
  assert.match(
    planIssue(other, { ...selected, donor: 'subject' }, review.proposal.intent),
    /two recorded/,
  )
  fields.visit.distinct = 10
  assert.match(planIssue(other, { ...selected, donor: 'subject' }, review.proposal.intent), /eight/)
})

test('workflow import refuses mismatched runtimes, unexpected properties and unsupported operations', async () => {
  for (const key of ['lock', 'script', 'image']) {
    const data = JSON.parse(savedContent)
    data.runner[key] = 'e'.repeat(64)
    await assert.rejects(readWorkflow(asFile(data), inspection), /environment/)
  }
  const data = JSON.parse(savedContent)
  for (const bad of [
    null,
    [],
    { ...data, schema: 'solvio.anndata.workflow.v2' },
    { ...data, approved: true },
    { ...data, runner: { ...data.runner, command: 'extra' } },
    { ...data, intent: { ...savedIntent, steps: ['missingness', 'coverage', 'run_code'] } },
    { ...data, fields: { ...data.fields, sample: data.fields.donor } },
    { ...data, fields: { ...data.fields, donor: data.fields.visit } },
    { ...data, fields: { ...data.fields, donor: { name: '../other', units: null } } },
    { ...data, fields: { ...data.fields, donor: { name: 'subject', units: [] } } },
    {
      ...data,
      fields: { ...data.fields, visit: { name: 'timepoint', units: 'week', values: [1] } },
    },
  ])
    await assert.rejects(readWorkflow(asFile(bad), inspection), /workflow/)
  for (const raw of ['', 'x'.repeat(16385), '{', 'null', new Uint8Array([255])])
    await assert.rejects(readWorkflow(new Blob([raw]), inspection), /workflow/)
})

function historyRun() {
  const report = structuredClone(inspection)
  const coverage = {
    counts: { donor: { distinct: 10, missing: 0 }, sample: { distinct: 20 } },
    conflicting_samples: 0,
    plan: { mapping: { ...selected } },
    groups: [
      {
        condition: 'A',
        at_all_visits: 4,
        visits: [{ visit: '0' }, { visit: '4' }, { visit: '8' }, { visit: null }],
      },
    ],
  }
  return { report, coverage, metric: 'Observations', proposal: manualPlan(coverage) }
}

test('project requests require both receipts and strip prompts, model identifiers and usage', () => {
  const data = historyRun()
  assert.deepEqual(data.proposal.intent, intentFor('both', true, true, 'donor_plot'))
  Object.assign(data.proposal, { source: 'test endpoint', question: 'secret', usage: 'private' })
  const ack = new Response(null, { headers: { 'X-Solvio-Inspection': 'receipt' } })
  assert.throws(() => saveRequest('Run', data), /signed in/)
  received(data.report, ack)
  assert.throws(() => saveRequest('Run', data), /signed in/)
  received(data.coverage, ack)
  const request = saveRequest(' Run ', data)
  assert.equal(request.title, 'Run')
  assert.equal(request.inspectionReceipt, 'receipt')
  assert.equal(request.coverageReceipt, 'receipt')
  assert.equal(request.snapshot.metric, 'Observations')
  assert.equal(request.snapshot.proposal.source, 'Model proposal')
  assert.doesNotMatch(JSON.stringify(request.snapshot), /receipt|secret|private|endpoint/)
  assert.doesNotMatch(JSON.stringify(data), /receipt/)
})

test('saved comparisons flag new units and keep zeros distinct from omitted checks', () => {
  const left = historyRun(),
    right = historyRun()
  right.report.inventory.fields.visit.units = 'day'
  right.report.inventory.sha256 = 'e'.repeat(64)
  const result = compareRuns(left, right)
  assert.equal(result.sameInput, false)
  assert.equal(result.sameSteps, true)
  assert.equal(result.sameMapping, false)
  assert.deepEqual(
    result.rows.filter((r) => r.mappingChanged).map((r) => r.right),
    ['visit (day)'],
  )
  assert.equal(result.rows.find((r) => r.label === 'Recorded visits').left, '0, 4, 8')
  assert.equal(result.rows.find((r) => r.label === 'Donors at every visit').left, 'A · 4')
  right.coverage = null
  right.proposal.intent = intentFor('none', false, false, '')
  const comparison = compareRuns(left, right)
  assert.equal(comparison.sameSteps, false)
  const row = comparison.rows.find((r) => r.label === 'Missing donor IDs')
  assert.equal(row.left, 0)
  assert.equal(row.right, '—')
})

test('donor summaries require a distinct recorded numeric field and explicit summary step', () => {
  const intent = localIntent('Plot donor medians of fluorescence by cohort and visit.')
  assert.deepEqual(validateIntent(intent), {
    groupBy: 'both',
    steps: ['missingness', 'coverage', 'donor_summary', 'summary_plot'],
  })
  assert.throws(() =>
    validateIntent({ ...intent, steps: ['missingness', 'coverage', 'summary_plot'] }),
  )
  assert.equal(localIntent('Plot mean signal per donor by cohort'), null)
  const data = {
    inventory: {
      fields: {
        arm: { distinct: 2 },
        week: { numeric: true, distinct: 2 },
        donor: { distinct: 3 },
        value: { numeric: true, distinct: 5 },
        tag: { distinct: 2 },
      },
    },
  }
  const choice = { condition: 'arm', donor: 'donor', visit: 'week', sample: '' }
  assert.match(planIssue(data, choice, intent), /measurement/)
  for (const measurement of ['tag', 'week'])
    assert.ok(planIssue(data, { ...choice, measurement }, intent))
  const mapping = { ...choice, measurement: 'value' }
  assert.equal(planIssue(data, mapping, intent), undefined)
  assert.deepEqual(scopeMapping(mapping, localIntent(exampleQuestion)), choice)
  data.inventory.fields.value.distinct = 0
  assert.match(planIssue(data, mapping, intent), /numeric/)
})

test('paired changes require a numeric summary with visits and explicit endpoints', () => {
  const plan = localIntent(
    'Plot paired changes in donor fluorescence between two visits by cohort.',
  )
  assert.deepEqual(validateIntent(plan), {
    groupBy: 'both',
    steps: ['missingness', 'coverage', 'donor_summary', 'paired_change', 'change_plot'],
  })
  assert.deepEqual(localIntent(pairedQuestion), plan)
  assert.equal(localIntent('Count donors at week 4'), null)
  assert.throws(() => validateIntent({ ...plan, groupBy: 'condition' }))
  for (const step of ['paired_change', 'donor_summary']) {
    assert.throws(() => validateIntent({ ...plan, steps: plan.steps.filter((x) => x !== step) }))
  }
  for (const q of [
    'Plot percent change per donor by visit',
    'Changes between cohorts by donor and visit',
    'Test changes in donor fluorescence between visits',
  ])
    assert.equal(localIntent(q), null)
  assert.deepEqual(
    localIntent('Describe within-donor changes across visits'),
    intentFor('visit', false, false, 'none', true, true),
  )
})

function checkpoint() {
  const counts = (observations) => ({
    observations,
    donor: { distinct: 1, missing: 0 },
    sample: null,
  })
  const field = (distinct) => ({ missing: 0, distinct, units: null })
  const report = {
    schema: 'solvio.anndata.inventory.v1',
    image: 'original',
    inventory: {
      observations: 2,
      sha256: 'file',
      fields: { subject: field(1), week: field(2), signal: { ...field(2), numeric: true } },
    },
  }
  const mapping = {
    donor: 'subject',
    sample: '',
    visit: 'week',
    condition: '',
    measurement: 'signal',
  }
  const coverage = {
    plan: { operation: 'anndata.donor_summary.v1', sha256: 'file', image: 'original', mapping },
    counts: counts(2),
    groups: [
      {
        condition: null,
        counts: counts(2),
        at_all_visits: 1,
        visits: ['0', '4'].map((visit) => ({
          visit,
          counts: counts(1),
          summary: { used: 1, donors: 1, missing: 0, statistics: null },
        })),
      },
    ],
  }
  return summaryCheckpoint(report, coverage, {
    source: 'Browser rules',
    intent: intentFor('visit', true, false, 'change_plot', true, true),
  })
}

test('checkpoint keeps only completed steps and resumes without choosing visit order', () => {
  const saved = checkpoint()
  const before = structuredClone(saved)
  assert.equal(saved.metric, 'Donor medians')
  assert.deepEqual(saved.proposal.intent, intentFor('visit', true, false, 'summary_plot', true))
  const restored = resumePaired(saved, 'file')
  assert.equal(restored.preview, saved.coverage)
  assert.equal(restored.mapping.measurement, 'signal')
  assert.deepEqual(
    restored.proposal.intent,
    intentFor('visit', true, false, 'change_plot', true, true),
  )
  assert.equal(restored.preview.plan.pair, undefined)
  assert.deepEqual(saved, before)
})

test('resume checks file, image, mapping, measurement, inventory and number of visits', () => {
  assert.throws(() => resumePaired(checkpoint(), 'other file'), /selected file/)
  for (const change of [
    (s) => (s.coverage = null),
    (s) => (s.coverage.plan.image = 'changed'),
    (s) => (s.coverage.plan.mapping.visit = ''),
    (s) => (s.report.inventory.fields.signal.numeric = false),
    (s) => (s.report.inventory.observations = 3),
    (s) => {
      s.report.inventory.fields.week.distinct = 1
      s.coverage.groups[0].visits.pop()
    },
  ]) {
    const saved = checkpoint()
    change(saved)
    assert.throws(() => resumePaired(saved, 'file'))
  }
})

test('project saves after recovery require separate inventory and result receipts', () => {
  const saved = checkpoint()
  const response = new Response(null, {
    headers: { 'X-Solvio-Inventory': 'inventory receipt', 'X-Solvio-Inspection': 'run receipt' },
  })
  received(saved.coverage, response)
  assert.throws(() => confirmInventory(saved.report, new Response()), /verified/)
  assert.throws(() => saveRequest('Checkpoint', saved), /signed in/)
  confirmInventory(saved.report, response)
  const request = saveRequest('Checkpoint', saved)
  assert.equal(request.inspectionReceipt, 'inventory receipt')
  assert.equal(request.coverageReceipt, 'run receipt')
  assert.doesNotMatch(JSON.stringify(request.snapshot), /receipt/)
})
