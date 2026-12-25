import assert from 'node:assert/strict'
import test from 'node:test'
import {
  editModel,
  storedRevision,
  refitStored,
  requestedStoredReport,
} from '../src/storedRevision.ts'
import { suggestions } from '../src/storedDiscovery.ts'
import { comparisons, investigationSections } from '../src/storedInvestigation.ts'

const source = {
  inspection: { name: 'Outcomes.xlsx', id: 'a', number: 2 },
  joinedSource: { name: 'Visits.xlsx', id: 'b', number: 3 },
  storedPlan: {
    method: 'investigation',
    format: 'xlsx',
    key: 'id',
    field: 'days',
    sheet: 'Outcome',
    other: { sheet: 'Visits', size: 235 },
    family: 'cox',
    event: 'relapse',
    predictors: ['dose', 'Age'],
    categorical: [],
    subgroup: null,
  },
  storedFit: { missing: 3, investigation: {} },
}
const parent = {
  id: 'a1',
  plan: { savedAnalysis: true },
  attachment: source,
  status: 'complete',
  project_origin: 'project',
}
const ask = (q) => editModel(source, q)

test('single edits preserve the exposure and separate the preceding model from the new specification', () => {
  const add = ask('What if we also adjust for smoking?')
  assert.deepEqual(add.request.predictors, ['dose', 'Age', 'smoking'])
  assert.deepEqual(add.request.previous.predictors, ['dose', 'Age'])
  assert.match(add.label, /Outcomes.xlsx v2 .* Visits.xlsx v3/)
  assert.deepEqual(ask('Can you adjust for BMI instead of age?').request.predictors, [
    'dose',
    'BMI',
  ])
  assert.deepEqual(ask('Drop age and compare with the previous model.').request.predictors, [
    'dose',
  ])
  assert.deepEqual(ask('Run an unadjusted model').request.predictors, ['dose'])
  assert.equal(ask('Compare the two models').kind, 'show')
  assert.match(ask('Exclude incomplete visits').label, /3 excluded/)
  for (const q of [
    'Add days',
    'Drop dose',
    'Add relapse',
    'Add id',
    'Replace age with Age',
    'Add a, b, c and d',
  ]) {
    assert.equal(ask(q).kind, 'error', q)
  }
  assert.equal(editModel({ ...source, storedPlan: undefined }, 'Drop age').kind, 'error')
  assert.equal(ask('Add references to the report'), undefined)
})

test('only a current or selected result in this project can trigger a refit', () => {
  const query = (turns, project = 'project', selected, text = 'Add smoking') =>
    storedRevision(turns, project, selected, text)
  assert.equal(query([parent]).id, 'a1')
  const other = { ...parent, id: 'a2', plan: {} }
  assert.equal(query([parent, other]), undefined)
  assert.equal(query([parent, other], 'project', 'a1').id, 'a1')
  assert.equal(query([parent, { ...other, plan: { analysisRef: 'a1' } }]).id, 'a1')
  assert.equal(query([parent], 'other', 'a1'), undefined)
  assert.equal(query([{ ...parent, status: 'failed' }]), undefined)
  for (const text of [
    'Explain the odds ratio',
    'Add smoking from @me/other.csv',
    'Do not add smoking',
    'Add age in browser only',
  ]) {
    assert.equal(query([parent], 'project', undefined, text), undefined)
  }
})

test('pinned worksheets resolve case and coding, retaining the join and event indicator', () => {
  const column = (name, kind = 'numeric') => ({ name, kind, missing: 0 })
  const primary = {
    source: 0,
    sheet: 'Outcome',
    rows: 36,
    columns: [column('days'), column('dose'), column('relapse', 'binary_numeric')],
  }
  const secondary = {
    source: 1,
    sheet: 'Visits',
    rows: 36,
    columns: [column('Age'), column('Arm', 'binary')],
  }
  const data = {
    tables: [primary, { ...secondary, sheet: 'Other' }, secondary],
    links: [1, 2].map((right) => ({ left: 0, right, key: 'id', matched: 35 })),
  }
  const { request } = ask('Check subgroup differences by arm.')
  const plan = suggestions(data, request).automatic.plan
  assert.deepEqual(plan.categorical, ['Arm'])
  assert.equal(plan.subgroup, 'Arm')
  assert.equal(plan.otherSheet, 'Visits')
  assert.equal(plan.event, 'relapse')
  assert.equal(plan.key, 'id')
  assert.equal(suggestions(data, { ...request, sheet: 'unavailable' }).options.length, 0)
  const unadjusted = suggestions(data, ask('Drop age').request).automatic.plan
  assert.deepEqual(unadjusted.predictors, ['dose'])
  assert.equal(unadjusted.otherSheet, 'Visits')
  const updated = { ...source, storedPlan: plan }
  assert.deepEqual(editModel(updated, 'Include BMI').request.predictors, [
    'dose',
    'Age',
    'BMI',
    'Arm',
  ])
  assert.deepEqual(editModel(updated, 'Remove the interaction').request.predictors, [
    'dose',
    'Age',
    'Arm',
  ])
  assert.equal(editModel(updated, 'Remove the interaction').request.subgroup, undefined)
})

test('abandoning the chat during discovery stops a second storage request', async () => {
  let calls = 0
  const result = await refitStored(
    source,
    ask('Adjust for weight').request,
    async (pin, partner, _, discover) => {
      calls++
      assert.equal(discover, true)
      assert.equal(pin.id, 'a')
      assert.equal(partner.source.id, 'b')
    },
    () => false,
  )
  assert.equal(calls, 1)
  assert.equal(result, undefined)
})

test('comparison text distinguishes ratio and additive scales, withholds unstable fits and labels shared rows', () => {
  const estimate = { label: 'dose', value: 1.5, low: 1.1, high: 2 }
  const revised = { label: 'dose', value: 1.2, low: 0.9, high: 1.6 }
  const comparison = {
    previous: { predictors: ['dose', 'age'] },
    used: 42,
    estimate,
    shared: 35,
    before: estimate,
    after: revised,
  }
  const investigation = {
    comparison,
    diagnostics: { family: 'logistic', events: 20, brier: 0.2 },
    available: 42,
    common: estimate,
    pair: estimate,
    coding: [],
    omitted: [],
    scenarios: [],
    missing: [0, 0],
  }
  const fit = { terms: [revised], used: 35, missing: 7, investigation }
  const text = () => investigationSections(fit)[0].lines.join(' ')
  assert.match(text(), /now includes the null.*null is one/)
  assert.match(text(), /same 35 rows/)
  assert.equal(comparisons(fit).length, 4)
  investigation.diagnostics = null
  assert.match(text(), /remain above the null.*null is zero/)
  comparison.before = comparison.after = null
  comparison.shared = 8
  assert.match(text(), /cannot be isolated/)
  assert.doesNotMatch(text(), /remain above/)
  assert.equal(comparisons(fit).length, 2)
})

test('with and without a named adjustment fits the other specification', () => {
  assert.deepEqual(ask('Compare models with and without smoking.').request.predictors, [
    'dose',
    'Age',
    'smoking',
  ])
  assert.deepEqual(
    ask('Compare the estimates with and without adjusting for age.').request.predictors,
    ['dose'],
  )
  assert.equal(ask('Compare models with and without age and smoking').kind, 'error')
  assert.equal(ask('Compare with the previous model.').kind, 'show')
})

test('compares a specific stored fit with public evidence without searching for IDs or duration', () => {
  for (const q of [
    'Compare this result with published studies.',
    'Compare with the literature.',
    'Which studies disagree with this finding?',
    'Is our result consistent with prior research?',
    'Does the literature support these findings?',
    'Investigate conflicting studies.',
    'How does this compare with PubMed?',
    'Do other studies agree with my estimate?',
  ]) {
    const request = storedRevision([parent], 'project', undefined, q)
    assert.equal(request.id, parent.id)
    assert.equal(request.action.kind, 'literature')
    assert.deepEqual(request.action.terms, ['dose', 'relapse'])
  }
  assert.deepEqual(
    ask('Compare this model with published studies on radiation dose and recurrence').terms,
    ['radiation dose', 'recurrence'],
  )
  assert.equal(
    ask('Compare this result with published studies on PMID 1234567 and relapse').kind,
    'error',
  )
  assert.equal(ask('Compare published studies of malaria and influenza.'), undefined)
  assert.equal(ask('Compare this to the literature without searching.'), undefined)
  assert.equal(
    storedRevision([parent], 'other', undefined, 'Compare this result with published studies.'),
    undefined,
  )
})

test('only explicit report requests open an integrated report on completion', () => {
  const q =
    'Compare this with published studies on dose and relapse and prepare an integrated report.'
  assert.deepEqual(ask(q).terms, ['dose', 'relapse'])
  assert.ok(requestedStoredReport(q))
  assert.ok(!requestedStoredReport('Do published studies report this?'))
  assert.ok(!requestedStoredReport('Do not write a report.'))
})

test('site sensitivity follows the saved model and keeps the grouping field for later revisions', () => {
  for (const q of [
    'Do leave-one-site-out checks',
    'How consistent is this across institutions?',
    'Does this hold up across hospitals?',
    'Compare across sites using hospital_id',
  ]) {
    const action = editModel(source, q)
    assert.equal(action?.kind, 'edit', q)
    assert.ok(action.request.compareSites)
    assert.deepEqual(action.request.predictors, source.storedPlan.predictors)
    assert.equal(action.request.event, 'relapse')
  }
  const previous = { ...source, storedPlan: { ...source.storedPlan, site: 'hospital_id' } }
  assert.equal(editModel(previous, 'Compare across sites').kind, 'show')
  assert.equal(editModel(previous, 'Adjust for weight too').request.site, 'hospital_id')
  assert.equal(editModel(previous, 'Compare across sites using ward').kind, 'error')
})

test('a natural site question uses only the saved comparison or requests the missing checks', () => {
  const saved = {
    ...source,
    storedPlan: { ...source.storedPlan, site: 'hospital_id' },
    storedFit: { investigation: { sites: { profiles: [{}, {}] } } },
  }
  for (const q of [
    'Why do the hospitals disagree?',
    'What explains the differences between institutions?',
    'Why do the results vary across sites?',
    'Which hospital drives the result?',
    'Are the measurements comparable across sites?',
    'Could case mix or missing data explain the differences?',
  ])
    assert.equal(editModel(saved, q)?.kind, 'siteReview', q)
  assert.equal(ask('Why do the sites disagree?').request.compareSites, true)
  const legacy = { ...source, storedPlan: saved.storedPlan }
  assert.equal(editModel(legacy, 'Why do sites disagree?').request.site, 'hospital_id')
  assert.equal(editModel(saved, 'Why do the hospitals disagree about nutrition?'), undefined)
  assert.equal(editModel(saved, 'Why do sites disagree for participants over 50?'), undefined)
  assert.equal(editModel(saved, 'Compare across sites').kind, 'show')
  const turns = [
    { ...parent, attachment: saved },
    { ...parent, id: 'b', plan: { analysisRef: parent.id, siteReview: true } },
  ]
  assert.equal(storedRevision(turns, 'project', undefined, 'Drop Age').action.kind, 'edit')
  assert.equal(storedRevision(turns, 'other', undefined, 'Why do sites disagree?'), undefined)
})

test('recheck the original design in chat and keep requests about new files separate', () => {
  const action = ask('Investigate competing explanations and revise the conclusion.')
  assert.equal(action.kind, 'edit')
  assert.equal(action.request.family, 'cox')
  assert.deepEqual(action.request.predictors, action.request.previous.predictors)
  assert.equal(action.request.event, 'relapse')
  assert.equal(ask('Run alternative models using a new cohort'), undefined)
  assert.equal(ask('Do not run alternative models'), undefined)
})
