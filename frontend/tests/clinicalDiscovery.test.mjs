import test from 'node:test'
import assert from 'node:assert/strict'
import { libraryIntent } from '../src/libraryDiscovery.ts'
import { currentStudy, chooseStudy } from '../src/libraryStudy.ts'
import {
  clinicalPlan,
  discoverClinical,
  studyAlternatives,
  verifyClinicalFit,
  verifyClinicalProfile,
} from '../src/clinicalDiscovery.ts'

function file(id, ...columns) {
  return {
    id,
    name: id + '.csv',
    mention: '@me/' + id + '.csv',
    project: null,
    columns: ['participant_id', ...columns],
    versions: [{ id, number: 2, sha256: 'a'.repeat(64), size: 200 }],
  }
}
const labs = file('labs', 'day', 'bilirubin')
const people = file('people', 'age')
const visits = file('visits', 'day', 'albumin')
const outcome = file('outcome', 'follow_up_days', 'death')
const inventory = [people, visits, outcome, labs]
const question =
  'Link my participant records, lab measurements, visits and clinical outcomes to test whether baseline bilirubin predicts time to death after adjusting for age and albumin.'
const goal = libraryIntent(question).goal

test('finds four required tables by measurement, ignoring inventory order and unrelated files', () => {
  const found = discoverClinical(goal, [
    file('extra', 'unrelated'),
    ...inventory,
    file('labs_dictionary', 'day', 'bilirubin'),
  ])
  assert.equal(found.choices.length, 1)
  const choice = found.choices[0]
  const plan = clinicalPlan(choice, question)
  assert.deepEqual(plan.inputs, [labs, outcome, people, visits])
  assert.deepEqual(plan.storage.clinicalLink.many, [0, 3])
  assert.equal(
    plan.storage.objective,
    'Determine whether baseline bilirubin predicts time to death, adjusting for age and albumin',
  )
  assert.equal(plan.storage.clinicalLink.duration, 'follow_up_days')
  assert.equal(plan.storage.clinicalLink.unit, 'baseline')
  assert.ok(plan.question.startsWith(question))
  for (const f of inventory) assert.ok(plan.question.includes(f.mention + '#v2'))
  assert.ok(currentStudy(choice, inventory))
  assert.ok(
    !currentStudy(choice, [
      people,
      visits,
      outcome,
      { ...labs, versions: [{ ...labs.versions[0], id: 'new' }] },
    ]),
  )
  assert.ok(!currentStudy(choice, [people, outcome, labs]))
})

test('rejects incompatible clocks, keys, folders, shared secondary keys and ambiguous follow-up', () => {
  for (const fs of [
    [people, labs, outcome, file('v', 'month', 'albumin')],
    [people, labs, outcome, { ...visits, columns: ['subject_id', 'day', 'albumin'] }],
    [people, labs, outcome, { ...visits, project: 'another' }],
    [people, labs, outcome, file('v', 'day', 'visit_id', 'albumin')],
    [
      people,
      file('a', 'site_id', 'day', 'bilirubin'),
      file('b', 'site_id', 'day', 'albumin'),
      outcome,
    ],
    [people, labs, visits, file('o', 'time', 'follow_up_days', 'death')],
    [people, labs, visits, file('o', 'death')],
    [people, labs, visits, file('o', 'time', 'event')],
  ])
    assert.equal(discoverClinical(goal, fs).choices.length, 0)
  assert.match(discoverClinical(goal, [people, labs, outcome]).gap, /albumin/)
})

test('presents alternatives across independent candidate files and bounds discovery', () => {
  const other = file('other', 'day', 'bilirubin')
  const { choices } = discoverClinical(goal, [...inventory, other])
  assert.equal(choices.length, 2)
  assert.throws(() => chooseStudy(choices, ''), /number/)
  assert.ok(chooseStudy(choices, 'other.csv').files.includes(other))
  const same = { files: choices[0].files.slice().reverse(), fields: choices[0].fields }
  const distinct = {
    files: [file('combined', 'bilirubin', 'age', 'albumin', 'death')],
    fields: choices[0].fields,
  }
  assert.deepEqual(studyAlternatives(choices, [same, distinct]), [...choices, distinct])
  const many = discoverClinical(goal, [
    ...inventory,
    ...Array.from({ length: 30 }, (_, i) => file('lab' + i, 'day', 'bilirubin')),
  ])
  assert.ok(many.limited)
  assert.equal(many.choices.length, 20)
})

test('keeps a binary endpoint distinct from time to event and a time-updated model', () => {
  const intent = libraryIntent(
    'Using my data, does baseline bilirubin predict death after adjusting for age and albumin?',
  )
  assert.equal(intent.kind, 'study')
  const choice = discoverClinical(intent.clinical, inventory).choices[0]
  assert.equal(choice.clinical.duration, undefined)
  assert.equal(choice.clinical.unit, 'baseline')
  const updated = libraryIntent(
    'Using my data, does time-varying bilirubin predict time to death after adjusting for age?',
  )
  const next = discoverClinical(updated.goal, inventory).choices[0]
  assert.equal(next.clinical.unit, 'updated')
  assert.deepEqual(next.files, [labs, outcome, people])
  const ask = libraryIntent(
    'Using my data, does bilirubin predict time to death after adjusting for age and albumin?',
  )
  assert.equal(discoverClinical(ask.goal, inventory).choices[0].clinical.baseline, false)
})

test('stops if profiling or fitting changes the approved study design', () => {
  const link = discoverClinical(goal, inventory).choices[0].clinical
  const panel = { key: 'participant_id', visit: 'day', many: [0, 3] }
  const tables = [{ source: 0, columns: [{ name: 'extra', issue: 'mixed_type' }] }]
  verifyClinicalProfile(link, { panel, tables })
  for (const issue of ['mixed_type', 'mixed_codes', 'label_variants']) {
    const data = { panel, tables: [{ source: 0, columns: [{ name: 'death', issue }] }] }
    assert.throws(() => verifyClinicalProfile(link, data), /File 1 · death/)
  }
  for (const patch of [
    { key: 'site_id' },
    { visit: 'visit_id' },
    { many: [0, 2] },
    { timing: { days: 2 } },
  ])
    assert.throws(
      () => verifyClinicalProfile(link, { tables, panel: { ...panel, ...patch } }),
      /differ/,
    )
  const fit = {
    method: 'investigation',
    family: 'cox',
    event: 'death',
    field: 'follow_up_days',
    key: 'participant_id',
    visit: 'day',
    unit: 'baseline',
    predictors: ['bilirubin', 'age', 'albumin'],
  }
  verifyClinicalFit(link, fit)
  for (const patch of [
    { event: 'relapse' },
    { field: 'time' },
    { family: 'logistic' },
    { unit: 'visit' },
    { key: 'site_id' },
    { visit: 'month' },
    { predictors: ['albumin', 'age', 'bilirubin'] },
    { window: { days: 1 } },
  ])
    assert.throws(() => verifyClinicalFit(link, { ...fit, ...patch }), /changed/)
})

test('keeps the lab window tied to the requested repeated exposure', () => {
  const ask =
    'Using my data, does time-varying albumin predict bilirubin after adjusting for age and day? Use the latest lab within 7 days. Fit a mixed-effects model.'
  const { goal } = libraryIntent(ask)
  const { storage } = clinicalPlan(discoverClinical(goal, inventory).choices[0], ask)
  assert.deepEqual(storage.window, { days: 7, exposure: 'albumin' })
  assert.equal(storage.longitudinal, true)
  assert.equal(storage.clinicalLink.unit, 'visit')
  assert.equal(
    discoverClinical(goal, [people, file('same', 'day', 'albumin', 'bilirubin')]).choices.length,
    0,
  )
})

test('never infer clinical execution for general questions, exclusions or a changing adjustment', () => {
  for (const ask of [
    'How does bilirubin change over time after adjusting for age?',
    'Using my data, does bilirubin predict time to death after adjusting for time-varying albumin?',
    'Using my data, does bilirubin predict time to death excluding smokers?',
    'Using my data, does baseline bilirubin predict time to death? Do not run an analysis.',
    'Using my data, do we have enough data to test whether bilirubin predicts time to death?',
    'Using my data, how does bilirubin change over time? Browser only.',
  ])
    assert.notEqual(libraryIntent(ask)?.kind, 'clinicalStudy', ask)
})

test('a timing reply may update a single exposure only if the question left timing open', () => {
  const goal = libraryIntent(
    'Using my data, does bilirubin predict time to death after adjusting for age?',
  ).goal
  const link = discoverClinical(goal, inventory).choices[0].clinical
  const fit = {
    method: 'investigation',
    key: link.key,
    visit: link.visit,
    unit: 'updated',
    field: link.duration,
    family: 'cox',
    event: 'death',
    predictors: ['bilirubin', 'age'],
  }
  const reply = 'Use time-varying exposure'
  verifyClinicalFit(link, fit, reply)
  assert.throws(() => verifyClinicalFit(link, fit), /changed/)
  assert.throws(() => verifyClinicalFit(link, fit, 'Use day 0'), /changed/)
  assert.throws(() => verifyClinicalFit({ ...link, baseline: true }, fit, reply), /changed/)
  assert.throws(() => verifyClinicalFit({ ...link, many: [0, 1] }, fit, reply), /changed/)
})
