import test from 'node:test'
import assert from 'node:assert/strict'
import { applyIntent, applyMappings, requestModel } from '../src/mappingRun.ts'
import { jsonFingerprint } from '../src/chatReplay.ts'
import { reviewDictionaries } from '../src/dictionaryReview.ts'
import { readDataset, parseTable } from '../src/dataset.ts'

const model = { outcome: 'score', factors: ['height', 'arm'] }
async function study({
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
    let seed = 789 + i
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
