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
  validateIntent,
  scopeMapping,
  planIssue,
  missingness,
  workflow,
  intentFor,
} from '../src/anndataPlan.ts'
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
