import assert from 'node:assert/strict'
import { test } from 'node:test'
import { strFromU8, unzipSync } from 'fflate'
import { methods, reviewBundle, reviewNotes } from '../src/anndataBundle.ts'
import { readWorkflow } from '../src/anndataWorkflow.ts'
import { intentFor } from '../src/anndataPlan.ts'
import { hash } from '../src/visits.ts'

const assets = {
  script: 'approved inspector',
  lock: 'pinned dependencies',
  license: 'Apache-2.0',
  version: 'test',
}
const image = 'a'.repeat(64),
  sha256 = 'b'.repeat(64)
const environment = {
  script: await hash(assets.script),
  lock: await hash(assets.lock),
  python: '3.12',
  h5py: '3.16',
  numpy: '2.5',
}
const render = async (data) => ({
  html: '<main>Review</main>',
  svg: data.metric ? '<svg>' + data.metric + '</svg>' : undefined,
})

function fixture() {
  const mapping = { donor: 'subject', condition: '', visit: 'visit', sample: '' }
  const counts = { observations: 2, donor: { distinct: 1, missing: 1 }, sample: null }
  const fields = {
    subject: { ...counts.donor, units: null },
    visit: { distinct: 2, missing: 0, units: 'day' },
  }
  const report = {
    schema: 'solvio.anndata.inventory.v1',
    image,
    environment: { ...environment },
    inventory: { sha256, observations: 2, variables: 1, fields },
  }
  const coverage = {
    counts,
    plan: { image, sha256, mapping, operation: 'anndata.coverage.v1' },
    groups: [
      {
        condition: null,
        counts,
        at_all_visits: 0,
        visits: ['0', '7'].map((visit, i) => ({
          visit,
          counts: { observations: 1, donor: { distinct: 1 - i, missing: i }, sample: null },
        })),
      },
    ],
    shared_donors: 0,
    conflicting_samples: 0,
  }
  const proposal = {
    source: 'private-endpoint',
    usage: 'hidden',
    question: 'private question',
    intent: intentFor('visit', true, false, 'donor_plot'),
  }
  return { report, coverage, proposal, metric: 'Observations' }
}

async function unpack(data) {
  const { blob } = await reviewBundle(data, assets, render)
  assert.equal(blob.type, 'application/zip')
  const bytes = new Uint8Array(await blob.arrayBuffer())
  const files = Object.fromEntries(
    Object.entries(unzipSync(bytes)).map(([key, value]) => [key, strFromU8(value)]),
  )
  return { files, bytes }
}

test('bundle reproduces the chosen view with verifiable files and a reloadable workflow', async () => {
  const data = fixture()
  const { files, bytes } = await unpack(data)
  const manifest = JSON.parse(files['manifest.json'])
  assert.equal(manifest.sourceIncluded, true)
  assert.equal(manifest.summarySha256, await hash(files['summary.json']))
  assert.equal(files['runner/h5ad.py'], assets.script)
  assert.equal(files['runner/uv.lock'], assets.lock)
  assert.equal(files['figure.svg'], '<svg>Observations</svg>')
  assert.match(files['methods.txt'], /observation counts by “visit” \(day\)/)
  assert.doesNotMatch(JSON.stringify(files), /private|hidden/)
  const plan = await readWorkflow(new Blob([files['workflow.json']]), data.report)
  assert.deepEqual(plan.mapping, data.coverage.plan.mapping)
  const expected = await Promise.all(
    Object.keys(files)
      .filter((name) => name !== 'SHA256SUMS')
      .sort()
      .map(async (name) => (await hash(files[name])) + '  ' + name),
  )
  assert.equal(files.SHA256SUMS, expected.join('\n') + '\n')
  data.report.inventory.fields = Object.fromEntries(
    Object.entries(data.report.inventory.fields).reverse(),
  )
  assert.deepEqual((await unpack(data)).bytes, bytes)
})

test('old archives omit mismatched source and table-only reviews never invent a figure', async () => {
  const data = fixture()
  data.metric = null
  data.proposal.intent = intentFor('visit', false, false, 'none')
  data.report.environment.script = 'f'.repeat(64)
  const { files } = await unpack(data)
  assert.equal(JSON.parse(files['manifest.json']).sourceIncluded, false)
  assert.ok(!Object.keys(files).some((k) => k.startsWith('runner/') || k === 'figure.svg'))
  assert.doesNotMatch(files['methods.txt'], /figure|every nonmissing/)
  data.coverage = null
  data.proposal.intent = intentFor('none', false, false, 'none')
  const annotations = (await unpack(data)).files
  assert.deepEqual(JSON.parse(annotations['workflow.json']).fields, {})
  assert.doesNotMatch(annotations['methods.txt'], /donor|sample ID/)
})

test('quality flags cite their input paths and respect omitted checks', () => {
  const data = fixture()
  const notes = reviewNotes(data)
  for (const n of notes)
    assert.notEqual(
      n.evidence
        .split('/')
        .slice(1)
        .reduce((v, k) => v[k], data),
      undefined,
    )
  assert.ok(notes.some((n) => n.evidence.endsWith('at_all_visits')))
  assert.ok(notes.some((n) => n.evidence.endsWith('donor/distinct')))
  data.report.inventory.fields.visit.units = null
  data.proposal.intent = intentFor('visit', false, false, 'donor_plot')
  assert.ok(!reviewNotes(data).some((n) => n.evidence.endsWith('at_all_visits')))
  assert.ok(reviewNotes(data).some((n) => n.finding.includes('unit')))
  data.coverage.plan.mapping.sample = 'subject'
  assert.match(methods(data), /sample IDs/)
})

test('incompatible figures and changed counts block export', async () => {
  const data = fixture()
  await assert.rejects(
    reviewBundle(data, assets, async () => ({ html: 'test' })),
    /figure/,
  )
  await assert.rejects(unpack({ ...data, metric: null }), /steps/)
  data.coverage.counts.observations++
  await assert.rejects(unpack(data), /inventory/)
})

test('summary workflow retains field and units, rejects type drift and inconsistent results', async () => {
  const data = fixture()
  data.metric = 'Donor medians'
  data.proposal.intent = intentFor('visit', true, false, 'summary_plot', true)
  data.report.inventory.fields.signal = { numeric: true, missing: 1, distinct: 1, units: 'AU' }
  data.coverage.plan.operation = 'anndata.donor_summary.v1'
  data.coverage.plan.mapping.measurement = 'signal'
  const [a, b] = data.coverage.groups[0].visits
  a.summary = { donors: 1, used: 1, missing: 0, statistics: null }
  b.summary = { donors: 0, used: 0, missing: 1, statistics: null }
  const { files } = await unpack(data)
  const file = new Blob([files['workflow.json']])
  assert.match(files['methods.txt'], /median of “signal” \(AU\)/)
  assert.match(files['review.json'], /withheld/)
  assert.equal((await readWorkflow(file, data.report)).mapping.measurement, 'signal')
  const changed = structuredClone(data)
  changed.report.inventory.fields.signal.numeric = false
  const result = await readWorkflow(file, changed.report)
  assert.ok(!result.mapping.measurement)
  assert.match(result.fields.at(-1).issue, /Numeric/)
  a.summary.used = 0
  await assert.rejects(unpack(data))
  a.summary.used = 1
  a.summary.statistics = { mean: 1, sd: 0, q1: 1, median: 1, q3: 1 }
  await assert.rejects(unpack(data))
})

test('paired reviews export the approved direction, reject invalid pairs and require fresh labels for reuse', async () => {
  const data = fixture()
  const { coverage, report } = data
  const pair = { baseline: '7', followup: '0' }
  data.metric = 'Paired change'
  data.proposal.intent = intentFor('visit', false, false, 'change_plot', true, true)
  report.inventory.fields.signal = { numeric: true, missing: 0, distinct: 2, units: 'AU' }
  coverage.plan.mapping.measurement = 'signal'
  coverage.plan.operation = 'anndata.paired_change.v1'
  coverage.plan.pair = pair
  const group = coverage.groups[0]
  group.change = { both_visits: 0, donors: 0, statistics: null }
  for (const v of group.visits) {
    const n = v.counts.donor.distinct
    v.summary = { donors: n, used: n, missing: 0, statistics: null }
  }
  const { files } = await unpack(data)
  assert.match(files['methods.txt'], /baseline \(“7”\).*follow-up \(“0”\)/)
  assert.match(files['review.json'], /fewer than two usable pairs/)
  assert.deepEqual(JSON.parse(files['summary.json']).coverage.plan.pair, pair)
  assert.doesNotMatch(files['workflow.json'], /baseline|followup/)
  const workflow = await readWorkflow(new Blob([files['workflow.json']]), report)
  assert.deepEqual(workflow.proposal.intent, data.proposal.intent)
  pair.followup = '7'
  await assert.rejects(unpack(data))
  pair.followup = '0'
  group.change.both_visits = 1
  await assert.rejects(unpack(data))
})
