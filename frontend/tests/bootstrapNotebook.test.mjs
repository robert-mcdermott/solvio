import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { strFromU8, unzipSync } from 'fflate'
import { describe, verifyRun } from '../src/bootstrap.ts'
import { notebookBundle } from '../src/bootstrapNotebook.ts'
import { exportBootstrap } from '../src/bootstrapReplay.ts'
import { readDataset } from '../src/dataset.ts'
import { hash } from '../src/visits.ts'

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')
const template = read('../../deploy/analysis/bootstrap.py')
const helpers = read('../src/bootstrapNotebook.py')
const uv = ['run', '--offline', '--no-project', 'python', '-I', '-c']
const python = execFileSync('uv', [...uv, 'import platform; print(platform.python_version())'], {
  encoding: 'utf8',
}).trim()
const csv = 'private_header,baseline,followup\nsecret,1,3\nmasked,927,NA\nrow,2,6\n'
const table = await readDataset(new File([csv], 'sensitive.csv'))

async function example(operation = 'paired_change', engine = 'pyodide') {
  const paired = operation === 'paired_change'
  const plan = { operation, missing: 'common', x: 'c2', y: paired ? 'c3' : null }
  const spec = await describe(table, plan, 'private_unit <script>', 17, template)
  const run = {
    ...spec,
    key: 'c'.repeat(32),
    created: 123456,
    expires: null,
    state: 'completed',
    pairs: spec.selection.included,
    table: table.sha256,
    profile: {
      mode: 'bootstrap',
      engine,
      python,
      profile: 'b'.repeat(64),
      bootstrap: await hash(template),
      privatePath: '/sensitive/filename',
    },
    output: paired
      ? { included: 2, excluded: 1, estimate: 3, interval95: [2, 4] }
      : { included: 3, excluded: 0, estimate: 2, interval95: [1, 927] },
  }
  return verifyRun(table, run, template)
}

async function unpack(entry) {
  const zip = await notebookBundle(entry, template, helpers, '')
  assert.equal(zip.type, 'application/zip')
  const files = unzipSync(new Uint8Array(await zip.arrayBuffer()))
  return Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strFromU8(v)]))
}

test('Export pins the kernel and identifies the exact approved revision without its data or stored outputs', async () => {
  const entry = await example()
  const files = await unpack(entry)
  assert.deepEqual(Object.keys(files).sort(), [
    'README.md',
    'analysis.ipynb',
    'bootstrap.py',
    'pyproject.toml',
  ])
  assert.equal(files['bootstrap.py'], entry.source)
  assert.ok(files['pyproject.toml'].includes('requires-python = "==' + python + '"'))
  assert.match(files['pyproject.toml'], /ipykernel==/)
  const notebook = JSON.parse(files['analysis.ipynb'])
  assert.equal(notebook.nbformat, 4)
  assert.equal(notebook.metadata.language_info.version, python)
  const all = Object.values(files).join('\n')
  for (const value of [
    entry.data,
    'private_unit',
    'private_header',
    'sensitive',
    'secret',
    '"estimate": 3',
    '"interval95": [2,4]',
  ])
    assert.ok(!all.includes(value))
  for (const value of [
    entry.run.key,
    entry.run.sha256,
    entry.run.selection.script,
    await hash(exportBootstrap(entry, '')),
  ])
    assert.ok(all.includes(value))
  for (const cell of notebook.cells.filter((c) => c.cell_type === 'code')) {
    assert.equal(cell.execution_count, null)
    assert.deepEqual(cell.outputs, [])
    assert.doesNotMatch(cell.source, /\b(?:exec|eval|requests|subprocess)\b|__main__/)
  }
})

test('Reject changed code, data, run identifiers and environment strings', async () => {
  const entry = await example()
  const { run } = entry
  for (const patch of [
    { data: '[]' },
    { source: entry.source + 'print(0)' },
    { run: { ...run, key: '../../bad' } },
    { run: { ...run, profile: { ...run.profile, python: '3.12.1"\nprint(0)' } } },
  ]) {
    await assert.rejects(unpack({ ...entry, ...patch }), /Cannot export/)
  }
})

// Execute the downloaded cells with native Python. Capture the Jupyter display protocol
// without needing Jupyter or a network connection in CI.
async function execute(entry, data) {
  const files = await unpack(entry)
  const { cells } = JSON.parse(files['analysis.ipynb'])
  const dir = mkdtempSync(join(tmpdir(), 'solvio-notebook-'))
  try {
    if (data !== undefined) writeFileSync(join(dir, 'bootstrap-cccccccc-input.json'), data)
    const src = [
      'import os,sys',
      'os.chdir(sys.argv[1])',
      'def display(payload, raw): print(json.dumps(payload))',
      ...cells.filter((c) => c.cell_type === 'code').map((c) => c.source),
    ].join('\n\n')
    return spawnSync('uv', [...uv, src, dir], { encoding: 'utf8', timeout: 10000 })
  } finally {
    rmSync(dir, { force: true, recursive: true })
  }
}

test('Native execution regenerates paired changes, median and collapsed mean intervals', async () => {
  const paired = await example()
  const median = await example('bootstrap_median', 'docker')
  const constant = await readDataset(new File(['value\n7\n7\n'], 'constant.csv'))
  const spec = await describe(
    constant,
    { operation: 'bootstrap_mean', x: 'c1', y: null, missing: 'blank' },
    'points',
    42,
    template,
  )
  const mean = await verifyRun(
    constant,
    {
      ...paired.run,
      ...spec,
      table: constant.sha256,
      profile: { ...paired.run.profile, engine: 'podman' },
      output: { included: 2, excluded: 0, estimate: 7, interval95: null },
    },
    template,
  )
  for (const [entry, expected] of [
    [paired, '2.0 to 4.0'],
    [median, '1.0 to 927.0'],
    [mean, 'Collapsed'],
  ]) {
    const result = await execute(entry, entry.data)
    assert.equal(result.status, 0, result.stderr)
    const [message, table, figure] = result.stdout.split('\n')
    assert.match(message, /match the recorded checksums/)
    const html = JSON.parse(table)['text/html']
    assert.ok(html.includes(expected), html)
    const svg = JSON.parse(figure)['image/svg+xml']
    assert.equal(svg.match(/<circle/g).length, entry.run.pairs + 1)
    assert.ok(!svg.includes('private_unit'))
  }
})

test('Missing input, changed bytes and a one-bit endpoint difference stop before displaying results', async () => {
  const entry = await example()
  const { run } = entry
  const changed = {
    ...entry,
    run: { ...run, output: { ...run.output, interval95: [2, 4.000000000000001] } },
  }
  for (const [record, data, message] of [
    [entry, undefined, /separate Numeric input/],
    [entry, entry.data + '\n', /checksum differs/],
    [changed, entry.data, /Result differs/],
  ]) {
    const result = await execute(record, data)
    assert.notEqual(result.status, 0)
    assert.match(result.stderr, message)
    assert.equal(result.stdout, '')
  }
})
