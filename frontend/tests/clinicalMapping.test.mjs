import assert from 'node:assert/strict'
import test from 'node:test'
import { clinicalBooks, mappedClinical } from '../src/clinicalMapping.ts'
import { clinicalPlan, studyAlternatives } from '../src/clinicalDiscovery.ts'
import { currentStudy } from '../src/libraryStudy.ts'
import { libraryIntent } from '../src/libraryDiscovery.ts'
import { verifyStorage } from '../src/storageSummary.ts'

function file(id, ...columns) {
  return {
    id,
    name: id + '.csv',
    mention: '@me/' + id + '.csv',
    project: null,
    columns,
    versions: [{ id, number: 3, sha256: 'b'.repeat(64), size: 100 }],
  }
}
const x = file('labs', 'rid', 'ht', 'val', 'scale')
const y = file('visits', 'pid', 'when', 'y')
const people = file('people', 'subject_id', 'age')
const records = [x, y, people]
const rows = [
  ['labs', 'rid', 'Participant identifier', '', '', ''],
  ['labs', 'ht', 'Draw time', 'hours', '', 'baseline'],
  ['labs', 'val', 'Albumin', 'g/dL', 'scale', ''],
  ['visits', 'when', 'Visit day', 'days', '', 'baseline'],
  ['visits', 'y', 'Bilirubin', 'mg/L', '', ''],
]
function book(values = rows) {
  const columns = ['table', 'variable', 'label', 'unit', 'unit_column', 'timing']
  return {
    file: file('dictionary', ...columns),
    table: { columns, rows: values, sha256: 'b'.repeat(64) },
  }
}
const prompt =
  'Using my data and dictionary, does time-varying albumin in g/dL predict bilirubin in mg/dL after adjusting for age and day? Use the latest lab within one week.'
const goal = libraryIntent(prompt).goal

test('links coded fields by table and records scale conversions and a week of lookback', () => {
  const dict = book()
  const found = mappedClinical(goal, records, [dict])
  assert.equal(found.choices.length, 1)
  const option = found.choices[0]
  const plan = clinicalPlan(option, prompt)
  assert.deepEqual(plan.storage.window, { days: 7, exposure: 'albumin' })
  assert.deepEqual(plan.inputs, records)
  assert.ok(plan.question.includes('@me/dictionary.csv#v3'))
  assert.equal(option.key, 'participant_id')
  assert.deepEqual(option.fields, ['albumin', 'bilirubin', 'age', 'day'])
  const bindings = plan.storage.bindings
  assert.ok(
    bindings.some(
      (b) => b.source === 0 && b.column === 'ht' && b.target === 'days' && b.unit === 'hours',
    ),
  )
  assert.ok(
    bindings.some(
      (b) =>
        b.source === 0 && b.column === 'val' && b.unitColumn === 'scale' && b.target === 'g/dL',
    ),
  )
  assert.ok(
    bindings.some(
      (b) => b.source === 1 && b.column === 'y' && b.unit === 'mg/L' && b.target === 'mg/dL',
    ),
  )
  assert.ok(currentStudy(option, [...records, dict.file]))
  assert.ok(!currentStudy(option, records))
  assert.equal(studyAlternatives([option], [{ files: records, fields: ['val', 'y'] }]).length, 1)
  assert.deepEqual(x.columns, ['rid', 'ht', 'val', 'scale'])
})

test('rejects stale, competing, mislabeled and incompatible dictionary entries', () => {
  assert.throws(() => mappedClinical(goal, records, []), /Add a dictionary/)
  const stale = book()
  stale.table.sha256 = 'a'.repeat(64)
  assert.throws(() => mappedClinical(goal, records, [stale]), /version/)
  assert.throws(() => mappedClinical(goal, records, [book(), book()]), /Multiple definitions/)
  for (const [i, j, value, reason] of [
    [4, 3, 'mmol/L', /Cannot convert/],
    [4, 3, '', /unknown units/],
    [3, 3, 'hours', /time units/],
    [3, 5, 'surgery', /origins/],
    [2, 4, 'no_such_unit', /unit field/],
    [2, 0, 'people', /no matching/],
  ]) {
    const modified = structuredClone(rows)
    modified[i][j] = value
    assert.throws(() => mappedClinical(goal, records, [book(modified)]), reason)
  }
  const other = { ...book().file, project: 'other' }
  const data = file('outcome_dictionary', 'day', 'score')
  assert.deepEqual(
    clinicalBooks([
      ...records,
      other,
      file('extra_dictionary'),
      data,
      file('outcome', 'score'),
      book().file,
    ]),
    [book().file],
  )
})

test('recognizes common clock and identifier aliases without dictionary or value sampling', () => {
  const files = [
    file('specimens', 'patient_id', 'draw_hours', 'albumin_g_L'),
    file('reviews', 'subject_id', 'visit_day', 'bilirubin_mg_L'),
    people,
  ]
  const automatic = libraryIntent(prompt.replace(' and dictionary', '')).goal
  const option = mappedClinical(automatic, files, []).choices[0]
  assert.equal(option.clinical.visit, 'day')
  assert.ok(option.clinical.bindings.some((b) => b.column === 'albumin_g_L' && b.target === 'g/dL'))
  assert.ok(option.clinical.bindings.some((b) => b.column === 'draw_hours' && b.unit === 'hours'))
  const duplicate = file('duplicated', 'pid', 'visit_day', 'bilirubin_mg_L', 'bilirubin_mg_dL')
  assert.throws(() => mappedClinical(automatic, [files[0], duplicate, people], []), /More than one/)
})

test('keeps native units and unchanged daily plans when no mapping is needed', () => {
  const ask = libraryIntent(
    'Using my data, how does bilirubin change over time after adjusting for age?',
  )
  const tables = [
    file('labs', 'participant_id', 'day', 'bilirubin'),
    file('ages', 'participant_id', 'age'),
  ]
  const option = mappedClinical(ask.goal, tables, []).choices[0]
  assert.equal(option.clinical.bindings, undefined)
  assert.deepEqual(option.fields, ['day', 'bilirubin', 'age'])
})

test('does not accept a runner response that silently changed the requested units', () => {
  const { storage } = clinicalPlan(mappedClinical(goal, records, [book()]).choices[0], prompt)
  const source = { sha256: x.versions[0].sha256 }
  const target = { bindings: storage.bindings, format: 'csv', field: null }
  const report = {
    image: source.sha256,
    environment: { script: source.sha256, lock: source.sha256 },
    result: {
      plan: { ...target, ...source, size: 100, discover: true },
      stats: null,
      fields: [],
      discovery: {},
    },
  }
  verifyStorage(report, source, 100, target, undefined, true)
  report.result.plan.bindings = target.bindings.map((b) => ({ ...b, target: 'mg/L' }))
  assert.throws(() => verifyStorage(report, source, 100, target, undefined, true), /did not match/)
})
