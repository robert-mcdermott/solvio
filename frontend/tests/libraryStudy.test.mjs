import test from 'node:test'
import assert from 'node:assert/strict'
import { libraryIntent, matchesMetadata } from '../src/libraryDiscovery.ts'
import { currentStudy, studyChoice, discoverStudy, chooseStudy } from '../src/libraryStudy.ts'
import { assessStudy, fitStudy } from '../src/libraryAssessment.ts'
import { reproduce } from '../src/chatReplay.ts'

const file = (columns, name = 'cohort.csv', project = null) => ({
  id: name,
  name,
  mention: '@me/' + name,
  columns,
  project,
  versions: [{ id: 'version', number: 1, sha256: 'a'.repeat(64), size: 1000 }],
})
const cohort = file(['patient_id', 'baseline_crp_mg_L', 'baselineIL6', 'treatment_response', 'age'])
const plans = (q, files = [cohort]) => {
  const intent = libraryIntent(q)
  assert.equal(intent?.kind, 'study', q)
  return discoverStudy(intent.goal, files)
}
test('understands equivalences in search and distinguishes related constructs from measurements', () => {
  assert.ok(matchesMetadata(cohort, 'C-reactive protein and treatment response', true))
  assert.ok(matchesMetadata(cohort, 'inflammatory markers', true))
  assert.ok(matchesMetadata(file(['SBP']), 'blood pressure'))
  assert.ok(matchesMetadata(file(['body_mass_index']), 'BMI'))
  const question =
    'Do we have sufficient data to investigate whether baseline inflammation predicts treatment response, adjusting for age?'
  assert.ok(libraryIntent(question).goal.assess)
  const { choices } = plans(question)
  assert.equal(choices.length, 2)
  assert.ok(choices.every((o) => o.proxy))
  assert.throws(() => chooseStudy(choices, ''), /one plan/)
  assert.deepEqual(chooseStudy(choices, studyChoice('Use CRP').choice).fields, [
    'baseline_crp_mg_L',
    'treatment_response',
    'age',
  ])
  assert.equal(chooseStudy(choices, studyChoice('Run plan 2').choice).fields[0], 'baselineIL6')
  assert.equal(
    plans(
      'Using our saved data, does baseline C-reactive protein predict treatment response? Include a plot.',
    ).choices[0].proxy,
    false,
  )
  assert.ok(
    libraryIntent('Can our data tell us whether CRP predicts treatment response?').goal.assess,
  )
})
test('never treats a keyword, wrong timing, inconsistent unit, or missing adjustment as a usable measurement', () => {
  for (const x of ['CRP', 'CRP_week_6', 'post_treatment_crp', 'crp_change', 'baseline_crp_mg_dL']) {
    const result = plans('Using my data, does baseline CRP mg/L predict treatment response?', [
      { ...file([x, 'treatment_response']), description: 'Baseline CRP mg/L' },
    ])
    assert.equal(result.choices.length, 0, x)
    assert.match(result.gap, /lacks baseline CRP/)
  }
  assert.match(
    plans(
      'Is baseline CRP associated with treatment response, controlling for age and smoking in my data?',
    ).gap,
    /lacks smoking/,
  )
  assert.match(
    plans('Using my data, does baseline CRP predict treatment response?', [
      file(['baseline_CRP', 'response', 'responder']),
    ]).gap,
    /Specify the exact column/,
  )
})
test('requires local intent, respects explicit file routes, and rejects unrelated follow-ups', () => {
  for (const q of [
    'Does dose predict response? Include a report.',
    'Do published articles show that dose predicts outcome?',
    'Does dose predict response in @me/data.csv?',
    'Using my data, does dose predict response among men?',
    'Do not use my data to test whether dose predicts response.',
    'Using my data, does dose predict survival?',
  ]) {
    assert.notEqual(libraryIntent(q)?.kind, 'study', q)
  }
  assert.equal(studyChoice('Run plan 1 and delete the file'), undefined)
})
test('links only same-folder candidates and checks access, project, name, version and fingerprint before execution', () => {
  const left = file(['participant_id', 'dose', 'age'])
  const right = file(['participant_id', 'score'], 'outcomes.csv')
  const q = 'Using my data, does dose predict score after adjusting for age?'
  const option = plans(q, [left, right]).choices[0]
  assert.equal(option.key, 'participant_id')
  assert.ok(currentStudy(option, [right, left]))
  assert.equal(plans(q, [left, { ...right, project: 'other' }]).choices.length, 0)
  assert.equal(plans(q, [left, { ...right, columns: ['subject_id', 'score'] }]).choices.length, 0)
  assert.equal(currentStudy(option, [left]), false)
  for (const changes of [
    { mention: '@me/new.csv' },
    { project: 'other' },
    { versions: [{ ...left.versions[0], id: 'other' }] },
    { versions: [{ ...left.versions[0], sha256: '0'.repeat(64) }] },
  ])
    assert.equal(currentStudy(option, [{ ...left, ...changes }, right]), false)
})

const data = {
  name: 'study.csv',
  delimiter: ',',
  sha256: 'a'.repeat(64),
  columns: ['participant_id', 'score', 'arm', 'dose', 'response', 'age'],
  rows: Array.from({ length: 80 }, (_, i) =>
    [
      i,
      ((i % 11) * 1.4 + Math.sin(i * 1.8)).toFixed(6),
      i % 2 ? 'A' : 'B',
      i % 11,
      i % 7 > 3 ? 'yes' : 'no',
      i === 8 ? 'NA' : 20 + (i % 37),
    ].map(String),
  ),
}
function option(...fields) {
  return { files: [file(data.columns, data.name)], fields, proxy: false }
}
test('selects and reproduces continuous, group and adjusted models from the same verified version', async () => {
  for (const [predictor, outcome, adjust, method] of [
    ['dose', 'score', [], 'curve'],
    ['arm', 'score', [], 'groups'],
    ['dose', 'score', ['age'], 'regression'],
    ['dose', 'response', ['age'], 'regression'],
  ]) {
    const proposal = option(predictor, outcome, ...adjust)
    const checked = assessStudy(data, proposal)
    if (adjust.length) assert.match(checked.summary, /79 of 80 complete rows · age missing in 1/)
    const result = await fitStudy(data, proposal)
    assert.equal(result.run.settings.plan.method ?? result.run.settings.kind, method)
    assert.deepEqual(result.run.files, [{ number: 1, id: 'version', format: 'csv' }])
    await reproduce(data, result)
  }
})
test('withholds estimates for unverified files, dependent rows, sparse coverage and ambiguous events', () => {
  const check = (changes) => assessStudy({ ...data, ...changes }, option('dose', 'response', 'age'))
  assert.throws(() => check({ sha256: null }), /verified/)
  assert.throws(() => check({ rows: [...data.rows, data.rows[0]] }), /repeated identifiers/)
  assert.throws(
    () =>
      check({
        rows: data.rows.map((r) => r.map((v, i) => (i === 4 ? (v === 'yes' ? 'A' : 'B') : v))),
      }),
    /event/,
  )
  assert.throws(
    () =>
      check({
        rows: data.rows.map((r) => r.map((v, i) => (i === 5 && r[4] === 'yes' ? 'NA' : v))),
      }),
    /Insufficient variation/,
  )
  assert.throws(
    () => assessStudy({ ...data, rows: data.rows.slice(0, 9) }, option('dose', 'score')),
    /12 complete/,
  )
})
