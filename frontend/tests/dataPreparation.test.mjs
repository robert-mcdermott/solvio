import assert from 'node:assert/strict'
import test from 'node:test'
import { libraryIntent } from '../src/libraryDiscovery.ts'
import { editModel } from '../src/storedRevision.ts'
import { availableRules, preparationInputs, comparePreparation } from '../src/dataPreparation.ts'

const plan = { method: 'investigation', family: 'logistic' }
const pin = { name: 'x.csv', id: 'first', number: 1, sha256: 'a'.repeat(64) }
const source = { inspection: pin, storedPlan: plan, storedFit: { investigation: {} } }

test('a named source is distinct from a follow-up comparison or a request to discard records', () => {
  assert.deepEqual(libraryIntent('Can you clean @me/x.csv#v1?'), {
    kind: 'prepare',
    target: '@me/x.csv#v1',
  })
  for (const q of [
    'Clean the data and compare results',
    'Prepare a cleaned copy and compare the results',
    'Propose corrections',
    'Clean up these files',
  ])
    assert.equal(editModel(source, q).kind, 'prepare')
  for (const q of [
    'Do not clean the data',
    'Clean the data by removing all extreme values',
    'Delete the data',
  ])
    assert.notEqual(editModel(source, q)?.kind, 'prepare')
  assert.equal(
    editModel({ ...source, storedPlan: { ...plan, unit: 'updated' } }, 'Clean the data').kind,
    'error',
  )
})

test('uses the exact pinned version even after an update and rejects changes in scope', () => {
  const data = {
    write: true,
    files: [{ name: pin.name, project: null, versions: [{ ...pin, id: 'new', number: 2 }, pin] }],
  }
  assert.equal(preparationInputs(data, source)[0].versions[0].id, 'first')
  assert.throws(() => preparationInputs(data, source, 'other-project'))
  assert.throws(() => preparationInputs({ ...data, write: false }, source))
  assert.throws(() =>
    preparationInputs(data, { ...source, inspection: { ...pin, sha256: 'b'.repeat(64) } }),
  )
})

test('protects mapped study keys, visit clocks and unit fields without shifting review indices', () => {
  const review = {
    columns: ['subject', 'codebook', 'assay', 't0'],
    rules: [0, 1, 2, 3].map((column) => ({ column, kind: 'missing', count: 1 })),
  }
  const mapped = {
    key: 'patient_id',
    visit: 't0',
    bindings: [
      { source: 0, column: 'subject', field: 'patient_id' },
      { source: 0, column: 'assay', field: 'exposure', unitColumn: 'codebook' },
    ],
  }
  assert.deepEqual(
    availableRules(review, 0, mapped).map((x) => x.i),
    [2],
  )
  assert.deepEqual(
    availableRules(review, 1, mapped).map((x) => x.i),
    [0, 1, 2],
  )
})

test('distinguishes direction and uncertainty on additive and ratio scales', () => {
  const fit = (value, low, high, coding = []) => ({
    used: 40,
    terms: [{ label: 'dose', value, low, high }],
    investigation: { coding },
  })
  const before = fit(0.95, 0.81, 1.1),
    after = fit(1.5, 1.2, 2)
  assert.match(
    comparePreparation(before, after, plan),
    /reverses direction. Only the original interval includes 1/,
  )
  assert.match(comparePreparation(before, after, { family: 'cox' }), /hazard ratio/)
  assert.match(comparePreparation(before, after, {}), /same direction. Both intervals exclude 0/)
  assert.match(comparePreparation(before, before, plan), /unchanged/)
  assert.throws(
    () => comparePreparation(before, fit(1.5, 1.2, 2, [{ reference: 'different' }]), plan),
    /coding changed/,
  )
})

test('routes dictionary, validation, audit and pinned recipe requests in chat', () => {
  for (const q of [
    'Clean @me/wave.csv using @me/guide.csv#v2',
    'Check @me/wave.csv against the dictionary @me/guide.csv#v2',
  ])
    assert.deepEqual(libraryIntent(q), {
      kind: 'prepare',
      target: '@me/wave.csv',
      dictionary: '@me/guide.csv#v2',
    })
  assert.deepEqual(libraryIntent('Apply recipe from @me/prior.csv#v1 to @me/new.tsv'), {
    kind: 'prepare',
    target: '@me/new.tsv',
    recipe: '@me/prior.csv#v1',
  })
  assert.deepEqual(libraryIntent('Reuse that recipe on @me/new.tsv'), {
    kind: 'prepare',
    target: '@me/new.tsv',
    reuse: true,
  })
  assert.deepEqual(libraryIntent('Show the audit trail for @me/prior.csv#v1'), {
    kind: 'audit',
    target: '@me/prior.csv#v1',
  })
  assert.notEqual(libraryIntent('Do not clean @me/wave.csv using @me/guide.csv')?.kind, 'prepare')
})

import { studyInputs, studyUpdateRequest } from '../src/studyCheck.ts'

import { followupSchedule, scheduleText } from '../src/visitSchedule.ts'

test('inline visit checks and monitoring respect times, window units and eligibility columns', () => {
  const files = '@me/people.csv and @me/visits.csv#v2'
  for (const prompt of [
    'Check visits on days 0, 7, and 14 ± 1 day from first_day through last_day in ' + files,
    'Were any visits missed on days 0, 7 and 14 ± 1 day from first_day through last_day in ' +
      files,
    'Check ' +
      files +
      ' for missing visits on days 0, 7 and 14 ± 1 day from first_day through last_day',
    'Were any visits missed in ' +
      files +
      '? Visits are due on days 0, 7 and 14 within 1 day, from first_day through last_day.',
    'Check my study across ' +
      files +
      '. Expect visits at days 0|7|14 +/- 1 from first_day until last_day',
  ]) {
    const command = libraryIntent(prompt)
    assert.equal(command.kind, 'studyCheck')
    assert.deepEqual(command.names, ['@me/people.csv', '@me/visits.csv#v2'])
    assert.deepEqual(command.schedule, {
      unit: 'day',
      times: ['0', '7', '14'],
      window: '1',
      start: 'first_day',
      end: 'last_day',
    })
  }
  const action = studyUpdateRequest(
    'Monitor study releases with visits at months 0, 24, 48 and 72 within 1 month through final_month, alert me on a change of at least 0.00001',
  )
  assert.equal(action.background, true)
  assert.equal(action.threshold, 0.00001)
  assert.equal(scheduleText(action.schedule), 'Months 0, 24, 48, 72 ± 1 · Through final_month')
  assert.equal(
    studyUpdateRequest('Analyze the new data. Expect visits on weeks 1 and 2').schedule.window,
    '0',
  )
  assert.equal(
    followupSchedule('Expect visits on 2024-02-29 and 2024-03-05 within 1 day.').schedule.unit,
    'date',
  )
  assert.equal(followupSchedule('Explain why we need visits on days 7 and 14'), undefined)
  assert.equal(followupSchedule('Days 0, 7 and 14 within 1 day').schedule.window, '1')
})

test('never start monitoring by dropping a conflicting or unreadable schedule', () => {
  for (const clause of [
    'days 0 and 7 within 2 weeks',
    'weeks 0, 2 and 4 except on holidays',
    'months 1 and 3 through last day',
    'years 1 and 2',
    '1, 2, 3',
    'days 7 and 14, do not run anything',
  ]) {
    assert.equal(
      studyUpdateRequest('Monitor study releases with visits at ' + clause)?.kind,
      'error',
    )
  }
  assert.equal(
    studyUpdateRequest('Monitor releases using @me/rules.csv with visits on days 1 and 2').kind,
    'error',
  )
  assert.equal(studyUpdateRequest('Do not monitor releases with visits on days 1 and 2'), undefined)
})

test('questions about missed visits keep the roster, visits and schedule together', () => {
  for (const ask of [
    'Were any visits missed in',
    'Did we miss any scheduled visits across',
    'Which visits are missing for',
    'Check visit windows in',
  ]) {
    assert.deepEqual(
      libraryIntent(ask + ' @me/roster.csv and @me/visits.csv using the schedule @me/plan.tsv?'),
      {
        kind: 'studyCheck',
        names: ['@me/roster.csv', '@me/visits.csv'],
        protocol: '@me/plan.tsv',
      },
    )
  }
})

test('distinguishes checks, scoped automatic updates and one-time refits', () => {
  assert.deepEqual(
    libraryIntent(
      'Can you validate my study across @me/p.csv, @me/v.csv and @me/l.csv using @me/protocol.csv#v1?',
    ),
    {
      kind: 'studyCheck',
      names: ['@me/p.csv', '@me/v.csv', '@me/l.csv'],
      protocol: '@me/protocol.csv#v1',
    },
  )
  assert.equal(libraryIntent('Check @me/data.csv against @me/codebook.csv').kind, 'prepare')
  assert.equal(
    studyUpdateRequest('Automatically analyze new versions using @me/study.csv').protocol,
    '@me/study.csv',
  )
  assert.equal(studyUpdateRequest('Rerun this analysis when I upload new data').automatic, true)
  assert.equal(studyUpdateRequest('Rerun the analysis with the latest data').automatic, false)
  for (const text of [
    'Do not automatically analyze new data',
    'Rerun this model',
    'Analyze new data without checking it',
    'Automatically analyze new data using @me/no.csv excluding patients',
  ])
    assert.equal(studyUpdateRequest(text), undefined)
})

test('updates bind to the same file identities and distinguish identical version contents', () => {
  const partner = { ...pin, id: 'second', name: 'labs.csv' }
  const table = { ...source, joinedSource: partner }
  const data = {
    write: true,
    files: [pin, partner].map((p) => ({
      project: null,
      name: p.name,
      id: p.id + 'file',
      versions: [{ ...p, id: p.id + 'latest', number: 2 }, p],
    })),
  }
  assert.equal(studyInputs(data, table).changed, false)
  data.files[1].versions[0].sha256 = '2'.repeat(64)
  const update = studyInputs(data, table)
  assert.equal(update.changed, true)
  assert.equal(update.original[1].versions[0].number, 1)
  assert.equal(update.latest[1].versions[0].number, 2)
  assert.throws(() => studyInputs({ ...data, files: data.files.slice(1) }, table))
  assert.throws(() => studyInputs(data, table, 'different-project'))
})

test('background release monitoring requires a clear request and a positive threshold', () => {
  const request = studyUpdateRequest(
    'Monitor study releases in the background using @me/checks.csv, alert me on a change of at least 0.5',
  )
  assert.equal(request.background, true)
  assert.equal(request.protocol, '@me/checks.csv')
  assert.equal(request.threshold, 0.5)
  assert.equal(studyUpdateRequest('Rerun the analysis for each new release').background, true)
  assert.equal(studyUpdateRequest('Do not monitor study releases'), undefined)
  assert.equal(studyUpdateRequest('Monitor study releases, alert me on a change of 0'), undefined)
  assert.equal(studyUpdateRequest('Monitor study releases, alert me on a change of 2%'), undefined)
  assert.equal(studyUpdateRequest('Analyze the new data').background, undefined)
})
