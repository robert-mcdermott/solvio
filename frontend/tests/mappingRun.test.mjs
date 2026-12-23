import test from 'node:test'
import assert from 'node:assert/strict'
import { applyIntent, applyMappings, requestModel } from '../src/mappingRun.ts'
import { jsonFingerprint } from '../src/chatReplay.ts'
import { reviewDictionaries } from '../src/dictionaryReview.ts'
import { readDataset, parseTable } from '../src/dataset.ts'

import {
  evaluateMapping,
  lockMapping,
  testIntent,
  testVerdict,
  threshold,
} from '../src/mappingTest.ts'
import { factorScript } from '../src/factorScript.ts'

const model = { outcome: 'score', factors: ['height', 'arm'] }
async function study({
  seedOffset = 0,
  overlap = false,
  endpoint = false,
  conflict = false,
  unaltered = false,
  unsafe = false,
} = {}) {
  const header = 'variable,concept,type,unit,visit,method,coding,missing'
  const books = [0, 1].map((i) =>
    [
      header,
      'score,S,numeric,' + (i && endpoint ? 'cm' : 'm') + ',baseline,record,,NA',
      (i ? 'stature' : 'height') +
        ',H,numeric,' +
        (i && !unaltered ? 'cm' : 'm') +
        ',' +
        (i && conflict ? 'later' : 'baseline') +
        ',record,,NA',
      'arm,A,binary,,baseline,record,' +
        (i && !unaltered ? '1=left|0=right' : '0=left|1=right') +
        ',NA',
    ].join('\n'),
  )
  const tables = [0, 1].map((i) => {
    let seed = 789 + i + seedOffset
    function draw() {
      seed = (seed * 16807) % 2147483647
      return seed / 2147483647
    }
    return [
      'participant_id,score,' + (i ? 'stature' : 'height') + ',arm,unrelated',
      ...Array.from({ length: 120 }, (_, j) => {
        const x = 1 + draw(),
          z = +(draw() > 0.5),
          y = 2 * x + 0.7 * z + draw() * 0.4
        const key = (unsafe ? '=' : '') + (i && !overlap ? 'B' : 'A') + j
        return [
          key,
          (y * (i && endpoint ? 100 : 1)).toFixed(7),
          j === 6 ? 'NA' : (x * (i && !unaltered ? 100 : 1)).toFixed(7),
          i && !unaltered ? 1 - z : z,
          'do not export',
        ].join(',')
      }),
    ].join('\n')
  })
  const inputs = await Promise.all(
    [...books, ...tables].map(async (text, i) => {
      const table = await readDataset(new File([text], i + '.csv'))
      return { table, pin: { name: table.name, id: String(i), number: 1, sha256: table.sha256 } }
    }),
  )
  const review = reviewDictionaries(inputs).dictionaryReview
  const expected = await jsonFingerprint(review)
  return { inputs, review, expected, run: () => applyMappings(inputs, 'review', expected, model) }
}

test('apply units and simultaneous category changes on copies, preserving missing rows and masking unrelated values', async () => {
  const { run, inputs } = await study()
  const original = JSON.stringify(inputs)
  const result = await run()
  assert.equal(JSON.stringify(inputs), original)
  const { snapshot, training, validation } = result
  const saved = snapshot.mappingRun
  assert.equal(saved.metric, 'RMSE')
  assert.deepEqual(saved.complete, [119, 119])
  assert.ok(saved.before.score > saved.after.score)
  assert.ok(saved.paired[1] > 0)
  assert.ok(saved.after.supported && !saved.before.supported)
  assert.match(snapshot.text, /changed the validation conclusion/)
  assert.doesNotMatch(JSON.stringify(snapshot), /do not export|B109/)
  const copy = parseTable(validation, ',')
  assert.deepEqual(copy.columns, ['id', 'score', 'height', 'arm'])
  assert.equal(copy.rows.length, 120)
  assert.equal(copy.rows[6][2], '')
  for (const [i, row] of copy.rows.entries()) {
    assert.equal(+row[3], 1 - Number(inputs[3].table.rows[i][3]))
    if (i !== 6) assert.ok(Math.abs(+row[2] - Number(inputs[3].table.rows[i][2]) / 100) < 1e-10)
  }
  assert.doesNotMatch(validation + training, /unrelated|do not export/)
  assert.deepEqual((await run()).snapshot, snapshot)
})
test('unchanged coding does not manufacture a gain', async () => {
  const { run } = await study({ unaltered: true })
  const result = await run()
  assert.deepEqual(result.snapshot.mappingRun.paired, [0, 0, 0])
  assert.match(result.snapshot.text, /Mean squared error was unchanged/)
  assert.doesNotMatch(result.snapshot.text, /[1-9]\d* values changed in B/)
})
test('outcome unit differences prevent an uncorrected score comparison', async () => {
  const { run } = await study({ endpoint: true })
  const result = await run()
  assert.equal(result.snapshot.mappingRun.before, undefined)
  assert.equal(result.rawCsv, undefined)
  assert.match(result.snapshot.text, /No valid paired comparison/)
})
test('conflicting timing, overlapping IDs, unsafe cells and changed fingerprints stop application', async () => {
  for (const [option, pattern] of [
    ['conflict', /timing/],
    ['overlap', /disjoint/],
    ['unsafe', /spreadsheet-safe/],
  ]) {
    const { run } = await study({ [option]: true })
    await assert.rejects(run, pattern)
  }
  const { run, inputs } = await study()
  await assert.rejects(() => applyMappings(inputs, 'review', '0'.repeat(64), model), /reproduced/)
  inputs[3].pin.sha256 = '0'.repeat(64)
  await assert.rejects(run, /versions/)
})
test('use a prior matched factor specification or require an outcome, never silently discard restrictions', async () => {
  const { review, inputs } = await study()
  const table = inputs[2].table
  const prior = {
    status: 'complete',
    attachment: {
      run: {
        input: table.sha256,
        settings: {
          kind: 'factors',
          plan: { outcome: 1, predictors: [3, 2], external: inputs[3].table.sha256 },
        },
      },
    },
  }
  assert.ok(applyIntent('Please apply these mappings and rerun validation.'))
  assert.throws(() => requestModel('Apply the mappings', review, [], table), /Which outcome/)
  assert.deepEqual(requestModel('Apply the mappings', review, [prior], table).factors, [
    'arm',
    'height',
  ])
  assert.deepEqual(
    requestModel(
      'Apply the mappings and predict score using height and arm',
      review,
      [prior],
      table,
    ),
    model,
  )
  assert.throws(
    () => requestModel('Apply the mappings only to a subgroup', review, [prior], table),
    /Specify/,
  )
  assert.throws(
    () => requestModel('Apply the mappings using height and arm', review, [prior], table),
    /Name one outcome/,
  )
  assert.equal(applyIntent('What do these mappings mean?'), false)
})

async function registeredStudy({ overlap = false, copy = false, invalid = false } = {}) {
  const { inputs, run } = await study()
  const original = (await run()).snapshot.mappingRun
  const tableB = copy ? inputs[3].table : (await study({ seedOffset: 4567 })).inputs[3].table
  const source = tableB.rows.map(([id, y, x, z, other], i) =>
    [overlap ? id : 'C' + i, y, x, invalid && i === 0 ? 2 : z, other].join(','),
  )
  const table = await readDataset(
    new File([[tableB.columns.join(','), ...source.reverse()].join('\n')], 'new.csv'),
  )
  const pin = { name: table.name, id: '5', number: 1, sha256: table.sha256 }
  const test = lockMapping('run', original, pin, 0.5).mappingTest
  const reads = []
  const load = async (pins) => {
    reads.push(pins.map((p) => p.id))
    return pins.map((p) => (p.id === pin.id ? { pin, table } : inputs[Number(p.id)]))
  }
  return { test, reads, load, original }
}
test('hold-out plan requires an explicit absolute margin in the right metric and a separate run', () => {
  assert.equal(
    threshold(
      'Lock these mappings for this table with a minimum Brier score improvement of 0.02',
      'Brier score',
    ),
    0.02,
  )
  assert.equal(
    threshold('Freeze the strategy on this table with a 0.5 RMSE reduction', 'RMSE'),
    0.5,
  )
  for (const tail of [
    'RMSE improvement of 0.2',
    'Brier reduction of 0',
    'Brier reduction of 1.1',
    'Brier reduction of 2%',
    'Brier reduction of .02 in women',
    'Brier reduction of .01 or .02',
  ]) {
    assert.throws(() =>
      threshold('Lock these mappings for this table with a minimum ' + tail, 'Brier score'),
    )
  }
  assert.ok(testIntent('Run the locked test.'))
  assert.ok(!testIntent('Run the locked test with a lower threshold.'))
  assert.ok(!testIntent('Run it.'))
  assert.ok(testIntent('Run it.', true))
})
test('reproduce frozen inputs before loading C, compare paired RMSE and keep rows out of the transcript', async () => {
  const { test, reads, load, original } = await registeredStudy()
  assert.deepEqual(reads, [])
  assert.throws(() => lockMapping('run', original, original.sources[3], 1), /new cohort/)
  await assert.rejects(
    evaluateMapping({ ...test, copies: ['x', test.copies[1]] }, 'lock', load),
    /No test data/,
  )
  assert.deepEqual(reads, [['0', '1', '2', '3']])
  const { snapshot, result } = await evaluateMapping(test, 'lock', load)
  assert.deepEqual(reads.slice(-2), [['0', '1', '2', '3'], ['5']])
  const evaluation = snapshot.mappingTest.evaluation
  assert.equal(evaluation.complete, 119)
  assert.ok(Math.abs(evaluation.change[0] - (evaluation.before - evaluation.after)) < 1e-9)
  assert.ok(evaluation.change[1] > 0.5)
  assert.match(snapshot.text, /met the locked threshold/)
  assert.equal(evaluation.exploration, undefined)
  assert.doesNotMatch(JSON.stringify(snapshot), /C109|do not export/)
  assert.deepEqual((await evaluateMapping(snapshot.mappingTest, 'lock', load)).snapshot, snapshot)
  assert.match(factorScript(result.plan, true, test.minimum), /minimum <- 0.5/)
  assert.equal(test.evaluation, undefined)
})
test('reject repeated participants, copied rows, incompatible codes and changed test versions', async () => {
  for (const [opt, err] of [
    ['overlap', /disjoint/],
    ['copy', /same analysis rows/],
    ['invalid', /locked mapping/],
  ]) {
    const { test, load } = await registeredStudy({ [opt]: true })
    await assert.rejects(evaluateMapping(test, 'lock', load), err)
  }
  const { test, load } = await registeredStudy()
  test.sources[4] = { ...test.sources[4], sha256: '1'.repeat(64) }
  await assert.rejects(evaluateMapping(test, 'lock', load), /registered version/)
})
test('a modest or uncertain benefit does not pass the margin even with strong baseline support', () => {
  const verdict = (change) =>
    testVerdict({
      minimum: 0.02,
      metric: 'Brier score',
      evaluation: { change, after: 0.1, baseline: 0.3, wins: 500, retained: [] },
    })
  assert.match(verdict([0.03, 0.01, 0.05])[0], /inconclusive/)
  assert.match(verdict([0.01, -0.001, 0.019])[0], /fell short/)
  assert.match(verdict([-0.03, -0.05, -0.01])[0], /increased/)
  assert.match(verdict([0.03, 0.02, 0.05])[0], /met the locked/)
  assert.match(verdict([0.03, 0.01, 0.05])[2], /beat the training mean/)
})

test('a failed RMSE margin triggers checks once and keeps the locked evaluation unchanged', async () => {
  const { test, load } = await registeredStudy()
  const strict = { ...test, minimum: 500 }
  const { snapshot, extra } = await evaluateMapping(strict, 'lock', load)
  const saved = snapshot.mappingTest
  const { exploration, ...fixed } = saved.evaluation
  assert.equal(exploration.siteStatus, 'absent')
  assert.equal(exploration.test.n, 119)
  assert.equal(exploration.fields[0].standardized, undefined)
  assert.ok(Number.isFinite(exploration.fields[1].standardized))
  assert.ok(extra.earlier && extra.diagnostic)
  assert.match(snapshot.text, /Exploratory checks/)
  assert.deepEqual((await evaluateMapping(saved, 'lock', load)).snapshot, snapshot)
  const legacy = { ...strict, evaluation: fixed }
  const replay = await evaluateMapping(legacy, 'lock', load)
  assert.deepEqual(replay.snapshot.mappingTest, legacy)
  assert.deepEqual(testVerdict(legacy), testVerdict(saved))
  assert.deepEqual(snapshot.chart, replay.snapshot.chart)
  assert.doesNotMatch(replay.snapshot.text, /Exploratory checks/)
})

import {
  register,
  evaluateExplanations,
  registerExplanations,
  runExplanations,
} from '../src/explanationTest.ts'

test('fresh explanation plan verifies the entire earlier investigation before requesting D', async () => {
  assert.ok(registerExplanations('Register these explanations for this table.'))
  assert.ok(registerExplanations('Preregister the hypotheses on this table'))
  assert.ok(!registerExplanations('Register these explanations for this table but change the cut'))
  assert.ok(runExplanations('Test these explanations.'))
  assert.ok(!runExplanations('Test these explanations on a subgroup.'))
  const { test, load, reads } = await registeredStudy()
  const parent = (await evaluateMapping({ ...test, minimum: 500 }, 'lock', load)).snapshot
    .mappingTest
  const b = (await study({ seedOffset: 3942 })).inputs[3].table
  const rows = b.rows.map(([, ...rest], i) => ['D' + i, ...rest].join(','))
  const table = await readDataset(new File([[b.columns.join(','), ...rows].join('\n')], 'D.csv'))
  const pin = { id: '6', number: 1, sha256: table.sha256, name: table.name }
  const fetch = async (pins) => (pins[0].id === '6' ? [{ table, pin }] : load(pins))
  reads.length = 0
  const saved = register(parent, 'original', pin)
  assert.equal(reads.length, 0)
  assert.throws(() => register(parent, 'original', parent.sources[4]), /new independent/)
  const plan = saved.mappingTest
  const tampered = structuredClone(plan)
  tampered.followup.tests[0].sign *= -1
  await assert.rejects(evaluateExplanations(tampered, 'plan', fetch), /predictions changed/)
  assert.equal(reads.length, 0)
  const altered = structuredClone(plan)
  altered.evaluation.change[2] += 1
  await assert.rejects(evaluateExplanations(altered, 'plan', load), /No fresh data/)
  assert.deepEqual(reads, [['0', '1', '2', '3', '5']])
  const { snapshot } = await evaluateExplanations(plan, 'plan', fetch)
  const checks = snapshot.mappingTest.followup.result.checks
  assert.equal(checks.length, plan.followup.tests.length)
  assert.deepEqual(snapshot.mappingTest.evaluation, parent.evaluation)
  assert.match(snapshot.text, /Original C conclusion unchanged/)
  assert.doesNotMatch(JSON.stringify(snapshot), /D101|do not export/)
  assert.deepEqual(
    (await evaluateExplanations(snapshot.mappingTest, 'plan', fetch)).snapshot,
    snapshot,
  )
  assert.equal(plan.followup.result, undefined)
  const original = (await load([parent.sources[4]]))[0].table
  for (const relabel of [false, true]) {
    const copy = original.rows.map(([id, ...rest], i) =>
      [relabel ? 'other' + i : id, ...rest].join(','),
    )
    const changed = await readDataset(
      new File([[original.columns.join(','), ...copy.reverse()].join('\n')], 'copy.csv'),
    )
    const version = { ...pin, sha256: changed.sha256 }
    const repeated = register(parent, 'original', version).mappingTest
    await assert.rejects(
      evaluateExplanations(repeated, 'plan', async (pins) =>
        pins[0].id === '6' ? [{ table: changed, pin: version }] : load(pins),
      ),
      relabel ? /repeats/ : /disjoint/,
    )
  }
})
