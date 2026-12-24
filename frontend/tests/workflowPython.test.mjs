import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { reproduce } from '../src/chatReplay.ts'
import { readDataset } from '../src/dataset.ts'
import { runLibrarySteps } from '../src/libraryWorkflow.ts'
import {
  matchesWorkflow,
  pythonExport,
  verifyWorkflow,
  workflowEstimates,
} from '../src/workflowPython.ts'

const source = readFileSync(new URL('../browser-python/workflow.py', import.meta.url), 'utf8')
const question =
  'Count site, summarize score, compare score by site, then plot score versus age in this table'
const data =
  '\ufeffsite,score,age\r\n"East, 1",7,40\r\nB,8,23\r\n"East, 1",7,NA\r\nB,2,31\r\nNULL,4,23\r\nC,NULL,NA\r\nB,N/A,34'
const runtime = { version: 'test', python: '3.13.0', digest: 'a'.repeat(64) }
async function fixture(contents = data, format = 'csv') {
  const file = new File([contents], 'input.' + format)
  const table = await readDataset(file)
  const snapshot = await runLibrarySteps(table, question)
  snapshot.run.files = [{ format, id: 'test', number: 1 }]
  const expected = await workflowEstimates(table, (await reproduce(table, snapshot)).results)
  return { file, snapshot, expected }
}

for (const format of ['csv', 'tsv'])
  test(
    'standalone Python matches counts, tied ranks, missing labels and empty groups in ' + format,
    async (t) => {
      const input =
        format === 'csv' ? data : data.replaceAll('"East, 1"', 'East').replaceAll(',', '\t')
      const { snapshot, expected } = await fixture(input, format)
      const script = pythonExport(snapshot, source)
      assert.ok(script && !script.includes('East'))
      const dir = mkdtempSync(join(tmpdir(), 'solvio-workflow-python-'))
      t.after(() => rmSync(dir, { recursive: true, force: true }))
      const path = join(dir, 'workflow.py')
      const file = join(dir, 'input.' + format)
      writeFileSync(path, script)
      const execute = (contents) => {
        writeFileSync(file, contents)
        return spawnSync('uv', ['run', '--offline', '--no-project', path, file], {
          encoding: 'utf8',
        })
      }
      const run = execute(input)
      if (run.error?.code === 'ENOENT') return t.skip('uv unavailable')
      assert.equal(run.status, 0, run.stderr)
      const actual = JSON.parse(run.stdout)
      assert.equal(actual.shared, 3)
      assert.deepEqual(actual.steps[2].groups[2], ['C', 1, 0, null])
      assert.equal(actual.steps[3].missingBoth, 1)
      assert.ok(matchesWorkflow(expected, actual))
      const changed = execute(input.replace('40', '41'))
      assert.notEqual(changed.status, 0)
      assert.match(changed.stderr, /fingerprint differs/)
    },
  )

test('equal counts with different contributing rows are detected, including altered estimates', async () => {
  const { expected } = await fixture(data.replace('B,2,31', 'NA,2,31'))
  assert.equal(expected.steps[0].observed, 5)
  assert.notEqual(expected.steps[0].mask, expected.steps[1].mask)
  assert.equal(expected.steps[1].observed, 5)
  for (const change of [
    (x) => (x.steps[0].mask = x.steps[1].mask),
    (x) => (x.steps[0].counts[0][0] = 'other'),
    (x) => (x.steps[1].statistics.q1 += 0.01),
    (x) => (x.steps[2].groups[2][3] = { mean: 0 }),
    (x) => (x.steps[3].spearman = NaN),
    (x) => (x.steps[3].pearson *= -1),
    (x) => (x.shared += 1e-12),
    (x) => delete x.steps[3].missingXOnly,
  ]) {
    const wrong = structuredClone(expected)
    change(wrong)
    assert.equal(matchesWorkflow(expected, wrong), false)
  }
})

test('browser verifies the saved values and runtime before sharing any input with its worker', async () => {
  const { file, snapshot, expected } = await fixture()
  let sent = 0,
    terminated = 0,
    created = 0
  function verify(record, impl = source, output = expected, controller = new AbortController()) {
    return verifyWorkflow(record, file, source, runtime, controller.signal, (url) => {
      assert.equal(url, '/assets/python-' + runtime.digest + '/workflow-worker.mjs')
      created++
      const worker = {
        postMessage({ bytes, plan }) {
          assert.equal(bytes.byteLength, file.size)
          assert.equal(JSON.parse(plan).sha256, snapshot.run.input)
          sent++
          if (output === null) controller.abort()
          else queueMicrotask(() => worker.onmessage({ data: { output: JSON.stringify(output) } }))
        },
        terminate() {
          terminated++
        },
      }
      queueMicrotask(() => worker.onmessage({ data: { ...runtime, source: impl } }))
      return worker
    })
  }
  await assert.rejects(verify({ ...snapshot, text: snapshot.text + ' altered' }), /differs/)
  assert.equal(created, 0)
  await assert.rejects(verify(snapshot, 'invalid program'), /could not verify/)
  assert.equal(sent, 0)
  await assert.rejects(verify(snapshot, source, { ...expected, rows: 999 }), /disagrees/)
  await assert.rejects(verify(snapshot, source, null), { name: 'AbortError' })
  assert.deepEqual(await verify(snapshot), expected)
  assert.equal(terminated, 4)
})
