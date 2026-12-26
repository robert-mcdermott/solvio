import { test } from 'node:test'
import assert from 'node:assert/strict'
import { replayFiles, checkedInputs, replayPlan } from '../src/releaseReplay.ts'
import { historyRequest } from '../src/releaseHistory.ts'
import { createHash } from 'node:crypto'

const data = new TextEncoder().encode('id,age\n01,59\n')
const sha256 = createHash('sha256').update(data).digest('hex')
function plan() {
  const term = { label: 'age', value: 1, low: 0.8, high: 1.2 }
  const sources = [
    { id: crypto.randomUUID(), name: '../bad.csv', sha256 },
    { id: crypto.randomUUID(), name: 'a.tsv', sha256 },
  ]
  const group = {
    reference: { sources, term, used: 24 },
    entries: [{ turn: 't', term }],
    coding: [],
  }
  const attempt = {
    turn: 't',
    status: 'complete',
    validation: 'ok',
    sources,
    settings: { method: 'investigation', field: 'weight', key: 'id', predictors: ['age'] },
  }
  return { attempt, group, build: () => replayPlan({ attempts: [attempt] }, group) }
}
test('selects compatible two-table model replays and avoids interpreting unsupported histories', () => {
  for (const q of [
    'Did visit timing affect the shift?',
    'Could changes in visit timing explain our results across study releases?',
    'Compare recorded vs. scheduled visit times',
    'Reproduce our release results in R',
    'Give me R code to reproduce our study release results',
    'Download study release history',
    'Verify the study release estimates with R',
  ])
    assert.equal(historyRequest(q), true)
  assert.ok(plan().build())
  for (const change of [
    { family: 'repeated' },
    { bindings: [{}] },
    { unit: 'visit' },
    { family: 'cox' },
    { predictors: ['wrong'] },
    { site: 'site' },
  ]) {
    const { attempt, build } = plan()
    Object.assign(attempt.settings, change)
    assert.equal(build(), undefined)
  }
  const { attempt, group, build } = plan()
  Object.assign(attempt.settings, { family: 'cox', event: 'event' })
  assert.ok(build())
  group.entries[0].sharedDelta = 0.3
  assert.equal(build(), undefined)
})
test('uses fixed archive names, exact versions and matching bytes, aborting on lost access or mismatches', async () => {
  const { build } = plan()
  const spec = build()
  const paths = ['inputs/0-1.csv', 'inputs/0-2.tsv', 'inputs/1-1.csv', 'inputs/1-2.tsv']
  assert.deepEqual(
    replayFiles(spec).map((f) => f.path),
    paths,
  )
  const reads = []
  const payload = await checkedInputs(spec, async (pin) => {
    reads.push(pin.id)
    return data.buffer
  })
  assert.deepEqual(Object.keys(payload), paths)
  assert.deepEqual(
    reads,
    replayFiles(spec).map((f) => f.source.id),
  )
  await assert.rejects(
    checkedInputs(spec, async () => new ArrayBuffer(1)),
    /checksum/,
  )
  await assert.rejects(
    checkedInputs(spec, async () => {
      throw Error('access ended')
    }),
    /access ended/,
  )
  await assert.rejects(
    checkedInputs(spec, async () => ({ byteLength: 64 * 1024 ** 2 + 1 })),
    /64 MiB/,
  )
})

test('replays repeated visits only with both cluster audits and consistent table roles', () => {
  const { attempt, group, build } = plan()
  Object.assign(attempt.settings, {
    family: 'repeated',
    unit: 'visit',
    visit: 'week',
    participant: 'id',
  })
  const repeated = {
    participants: 12,
    largest: 2,
    singletons: 0,
    panel: { key: 'id', visit: 'week', many: [1], origins: [1, 0] },
  }
  group.entries[0].repeated = repeated
  assert.equal(build(), undefined)
  group.reference.repeated = structuredClone(repeated)
  assert.equal(build().version, 2)
  assert.equal(build().original.repeated.participants, 12)
  for (const patch of [
    { many: [0, 1] },
    { many: [0], origins: [0, 1] },
    { visit: 'day' },
    { key: 'changed' },
    { timing: {} },
  ]) {
    group.reference.repeated.panel = { ...repeated.panel, ...patch }
    assert.equal(build(), undefined)
  }
})
