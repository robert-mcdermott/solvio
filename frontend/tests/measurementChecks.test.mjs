import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parseTable } from '../src/dataset.ts'
import { schema } from '../src/dataPlans.ts'
import { studies } from '../src/measurementExamples.ts'
import { measurementIntent, measurementPlan } from '../src/measurementPlan.ts'
import { methodsRecord, methodsText } from '../src/methodsRecord.ts'

const paired = { operation: 'paired', participant: 'c1', first: 'c2', second: 'c3' }
const visits = { ...paired, operation: 'visits' }
const plan = (table, question, proposal, fields = schema(table)) =>
  measurementPlan(proposal, fields, table, question)
const read = (study) =>
  parseTable(
    readFileSync(new URL('../../docs/examples/' + study.file, import.meta.url), 'utf8'),
    ',',
  )

test('the three public examples use the intended visits, endpoints and denominators', () => {
  const expected = [
    [10, 12, undefined],
    [8, 10, undefined],
    [7, 10, 1],
  ]
  studies.forEach((study, i) => {
    const table = read(study)
    const operation = study.schedule ? 'visits' : 'paired'
    assert.equal(measurementIntent(study.question), operation)
    const role = (label) => 'c' + (table.columns.indexOf(label) + 1)
    const mapping = plan(table, study.question, {
      operation,
      participant: role(study.participant),
      first: role(study.first),
      second: role(study.second),
    })
    const { included, total, outside } = mapping.coverage
    assert.deepEqual([included, total, outside], expected[i])
    if (study.schedule)
      assert.deepEqual({ ...mapping.schedule, endpoint: mapping.second }, study.schedule)
  })
})

test('reject an internally consistent mapping to the wrong endpoint and an incorrect baseline', () => {
  assert.throws(
    () => plan(read(studies[0]), studies[0].question, { ...paired, first: 'c3', second: 'c4' }),
    /later visit/,
  )
  assert.throws(
    () => plan(read(studies[1]), studies[1].question, { ...paired, first: 'c3', second: 'c5' }),
    /different column/,
  )
  assert.throws(
    () => plan(read(studies[2]), studies[2].question, { ...visits, second: 'c4' }),
    /different column/,
  )
})

const visitQuestion = 'Track score on days 0, 10, 20 (±1 day). Compare day 20 with baseline.'
const longRows = 'A,0,5\nA,20,4\nB,0,3\nB,21,6'
const wideRows = 'A,5,4\nB,3,6'
for (const [name, header, rows, question, proposal, error] of [
  [
    'mixed units',
    'Subject,Baseline mass (kg),Week 4 mass (lb)',
    wideRows,
    'Estimate paired mass change',
    paired,
    /different units/,
  ],
  [
    'different variables',
    'Subject,Baseline systolic,Week 4 diastolic',
    wideRows,
    'Estimate paired change',
    paired,
    /different endpoints/,
  ],
  [
    'reversed time',
    'Subject,Day 30 area,Day 14 area',
    wideRows,
    'Estimate paired change at day 14',
    paired,
    /out of order/,
  ],
  [
    'numeric identifier',
    'Site,Subject ID,Week 2 score',
    wideRows,
    'Estimate paired change',
    paired,
    /identifier/,
  ],
  [
    'duplicated participant',
    'Person,Before,After',
    wideRows + '\nA,3,2',
    'Estimate paired change',
    paired,
    /Repeated participant/,
  ],
  [
    'missing participant',
    'Subject,Before,After',
    wideRows + '\nNA,3,2',
    'Estimate paired change',
    paired,
    /Missing participant/,
  ],
  [
    'insufficient pairs',
    'Person,Before,After',
    'A,1,2\nB,2,NA',
    'Estimate paired change',
    paired,
    /two complete pairs/,
  ],
  [
    'wrong method',
    'Person,Before,After',
    wideRows,
    'Calculate paired percent change',
    paired,
    /requested method/,
  ],
  ['wrong time scale', 'Patient,Week,Score', longRows, visitQuestion, visits, /elapsed study days/],
  [
    'swapped time and score',
    'Patient,Day,Score',
    longRows,
    visitQuestion,
    { ...visits, first: 'c3', second: 'c2' },
    /elapsed study days/,
  ],
  ['missing day', 'Patient,Day,Score', longRows + '\nA,NA,2', visitQuestion, visits, /non-integer/],
  [
    'duplicate in window',
    'Patient,Day,Score',
    longRows + '\nB,19,4',
    visitQuestion,
    visits,
    /repeats/,
  ],
  [
    'too few retained',
    'Patient,Day,Score',
    longRows.replace('21', '22'),
    visitQuestion,
    visits,
    /two complete pairs/,
  ],
]) {
  test('decline model proposal · ' + name, () => {
    const table = parseTable(header + '\n' + rows, ',')
    // A harmless alias must not suppress a warning about the actual headers.
    const aliases = schema(table).map((f) => ({ ...f, label: 'alias ' + f.id }))
    assert.throws(() => plan(table, question, proposal, aliases), error)
  })
}

test('allow unrelated endpoints, missing intermediate visits and inclusive days', () => {
  const table = parseTable('Patient,Day,Score\n' + longRows, ',')
  assert.deepEqual(plan(table, visitQuestion, visits).coverage, {
    included: 2,
    total: 2,
    outside: 0,
  })
  const wide = parseTable('Patient,Baseline weight (kg),Week 2 weight (kg)\n' + wideRows, ',')
  assert.equal(plan(wide, 'Estimate paired weight change at week 2', paired).coverage.included, 2)
})

const spec = {
  title: 'Synthetic',
  version: 2,
  unit: 'mm',
  column: 'Day 20 − day 0',
  input: 'hash',
  method: 'version',
  included: 2,
  excluded: 2,
  project: 'do-not-share',
  artifact: 'do-not-share',
  paired: {
    baseline: 'Day 0',
    followup: 'Day 20',
    digest: 'paired',
    missingBaseline: 1,
    missingFollowup: 1,
    missingBoth: 0,
    longitudinal: {
      schedule: { days: [0, 10, 20], tolerance: 1, target: 20, endpoint: 'Diameter' },
      outside: 1,
      complete: 1,
      visits: [{ mean: 'do-not-share' }],
    },
  },
}
const output = {
  included: 2,
  excluded: 2,
  estimate: -1.5,
  interval95: [-3, 0],
  histogram: 'do-not-share',
}
test('methods distinguish plans, browser and verified results without leaking rows or session context', () => {
  const record = methodsRecord(spec)
  assert.equal(record.result, null)
  assert.match(methodsText(record), /Analysis plan/)
  assert.match(methodsText(record), /Day 20 minus Day 0/)
  assert.match(methodsText(record), /±1 day/)
  const local = methodsRecord(spec, {
    output,
    profile: {
      engine: 'pyodide',
      version: 'a',
      python: '3.13',
      bootstrap: 'sha',
      profile: 'digest',
    },
  })
  assert.match(methodsText(local), /Browser preview/)
  const verified = methodsRecord(spec, {
    action: 'runMean',
    runner: { image: 'image' },
    result: { ...output, session: 'session', sha256: 'fig' },
  })
  assert.match(methodsText(verified), /Verified Nextflow/)
  assert.match(methodsText(verified), /seed 42/)
  assert.equal(verified.runtime.image, 'image')
  assert.deepEqual(verified.result.interval95, [-3, 0])
  for (const r of [record, local, verified]) assert.doesNotMatch(JSON.stringify(r), /do-not-share/)
  assert.throws(
    () =>
      methodsRecord(spec, { output: { ...output, included: 3 }, profile: { engine: 'pyodide' } }),
    /counts/,
  )
})
test('a degenerate cohort interval is explicitly unavailable', () => {
  const r = methodsRecord(
    { ...spec, paired: undefined, column: 'Size' },
    { action: 'runMean', result: { ...output, interval95: null }, runner: { image: 'image' } },
  )
  assert.match(methodsText(r), /Arithmetic mean/)
  assert.match(methodsText(r), /unavailable/)
  assert.doesNotMatch(methodsText(r), /participant/)
})

test('do not silently reduce a visit series or guess between two complete endpoint sets', () => {
  const table = read(studies[1])
  assert.throws(
    () => plan(table, 'Estimate paired change at month 3.', { ...paired, second: 'c4' }),
    /More than one outcome/,
  )
  assert.throws(
    () => plan(table, studies[2].question, { ...paired, second: 'c4' }),
    /multiple visit days/,
  )
  assert.throws(
    () => plan(read(studies[2]), studies[2].question.replace('±2', '±8'), visits),
    /non-overlapping windows/,
  )
})

test('elapsed hours and ages cannot substitute for days even for integer-valued columns', () => {
  for (const header of ['Elapsed hours', 'Age', 'Time (min)', 'Elapsed years']) {
    const table = parseTable('Subject ID,' + header + ',Score\nA,0,1\nA,2,4\nB,0,3\nB,2,4', ',')
    assert.throws(
      () =>
        plan(table, 'Track score on days 0, 1, 2 (±0 days). Compare day 2 with baseline.', visits),
      /elapsed study days/,
    )
  }
})
