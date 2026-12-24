import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { reproduce } from '../src/chatReplay.ts'
import { readDataset } from '../src/dataset.ts'
import {
  compareFollowup,
  comparisonGoal,
  compareLibraryResults,
  runLibrarySteps,
} from '../src/libraryWorkflow.ts'
import { asksToCompareWorkflows, workflowDifferences } from '../src/workflowComparison.ts'
import { comparisonPython, verifyComparison, workflowEstimates } from '../src/workflowPython.ts'
import { workflowScript } from '../src/workflowScript.ts'

const first = 'arm,score,age\nA,1,20\nA,2,NA\nB,3,40\nB,4,50\nC,5,60\nNA,6,70'
const second = 'age\tscore\tarm\n20\t8\tB\n30\t7\tA\n40\t6\tB\n50\t5\tD\n60\t4\tA\n70\t3\tD'
const question =
  'Count arm, summarize score, compare score by arm, then correlate score with age across this table and this table'

async function fixture() {
  const a = await readDataset(new File([first], 'a.csv'))
  const b = await readDataset(new File([second], 'b.tsv'))
  const left = await runLibrarySteps(a, comparisonGoal(question).goal)
  left.run.files = [{ id: 'first', format: 'csv', number: 2 }]
  const right = await runLibrarySteps(b, 'Repeat this workflow on this table', {
    table: a,
    saved: left,
  })
  right.run.files = [{ id: 'other', format: 'tsv', number: 1 }]
  const saved = await compareLibraryResults(a, left, b, right)
  return { a, b, left, right, saved }
}
test('direct and follow-up comparison requests keep the entire research objective', () => {
  assert.ok(comparisonGoal(question))
  assert.equal(comparisonGoal(question).python, false)
  for (const verified of [
    'Using Python, ' + question,
    question + ' in Python',
    question + '. Verify the differences with Python.',
  ]) {
    assert.deepEqual(comparisonGoal(verified), { ...comparisonGoal(question), python: true })
  }
  assert.equal(comparisonGoal(question + ' without using Python'), undefined)
  assert.equal(comparisonGoal('Use Docker to ' + question), undefined)
  assert.deepEqual(compareFollowup('Compare both workflows and verify with Python.', false), {
    action: 'compare',
    python: true,
  })
  assert.deepEqual(compareFollowup('Can you verify this comparison using Python?', true), {
    action: 'verify',
    python: true,
  })
  assert.equal(compareFollowup('Verify with Python but skip missing groups', true), undefined)
  assert.equal(compareFollowup('Do not verify with Python', true), undefined)
  assert.equal(comparisonGoal(question + ' for women only'), undefined)
  assert.equal(comparisonGoal(question.replace('correlate', 'plot')), undefined)
  assert.ok(asksToCompareWorkflows('Compare these two workflows.'))
  assert.ok(asksToCompareWorkflows('How do these results compare?'))
  assert.equal(asksToCompareWorkflows('Compare these results with published studies.'), false)
})
test('workflow comparisons align categories by value, retain absent groups and distinguish percentages', async () => {
  const { a, b, saved, left, right } = await fixture()
  assert.match(saved.text, /A 4\/6 · B 6\/6/)
  assert.match(saved.text, /Mean 3.5 → 5.5 \(Δ 2\)/)
  assert.match(saved.text, /"B" \(n = 2 → 2\) · 3.5 → 7 \(Δ 3.5\)/)
  assert.match(saved.text, /"C" \(n = 1 → –\) · 5 → absent/)
  assert.match(saved.text, /"D" \(n = – → 2\) · absent → 4/)
  assert.match(saved.text, /Missing label .*6 → absent/)
  assert.match(saved.text, /percentage points/)
  assert.match(saved.text, /group mix differs/)
  assert.match(saved.text, /Pearson r 1 → -1 \(Δ -2\) · opposite signs/)
  assert.equal(saved.chart.rows.length, 8)
  assert.equal(saved.chart.rows[0].value, 500 / 6)
  await reproduce(a, saved, b)
  await assert.rejects(reproduce(a, saved, a), /fingerprints/)
  await assert.rejects(
    reproduce(a, saved, { ...b, columns: ['age', 'log_score', 'arm'] }),
    /same steps/,
  )
  await assert.rejects(
    compareLibraryResults(a, left, b, { ...right, text: 'different result' }),
    /differs/,
  )
  const other = await runLibrarySteps(b, 'Summarize age, then count arm in this table')
  other.run.files = right.run.files
  await assert.rejects(compareLibraryResults(a, left, b, other), /same steps/)
})
test('verification requires an exact replay, both worker sources, both row sets and matched differences', async () => {
  const { saved, a, b } = await fixture()
  const files = [new File([first], 'a.csv'), new File([second], 'b.tsv')]
  const { first: left, second: right } = await reproduce(a, saved, b)
  const actual = {
    a: await workflowEstimates(a, left),
    b: await workflowEstimates(b, right),
    changes: workflowDifferences(left, right),
  }
  const runtime = { digest: 'a'.repeat(64), version: 'test', python: '3.14.0' }
  let stops = 0
  const sent = []
  function check({
    snapshot = saved,
    inputs = files,
    driver = 'driver',
    output = actual,
    cancel = false,
  } = {}) {
    const controller = new AbortController()
    return verifyComparison(
      snapshot,
      inputs,
      'source',
      'driver',
      runtime,
      controller.signal,
      (url) => {
        assert.match(url, /workflow-worker\.mjs\?compare=1$/)
        const worker = {
          postMessage({ bytes, second, plan }) {
            sent.push({ bytes, second, plan: JSON.parse(plan) })
            if (cancel) controller.abort()
            else
              queueMicrotask(() => worker.onmessage({ data: { output: JSON.stringify(output) } }))
          },
          terminate() {
            stops++
          },
        }
        queueMicrotask(() => worker.onmessage({ data: { ...runtime, source: 'source', driver } }))
        return worker
      },
    )
  }
  await assert.rejects(check({ inputs: [files[0], files[0]] }), /fingerprint/)
  await assert.rejects(check({ snapshot: { ...saved, text: 'tampered' } }), /differs/)
  assert.equal(stops, 0)
  await assert.rejects(check({ driver: 'changed' }), /could not verify both/)
  assert.equal(sent.length, 0)
  assert.deepEqual(await check(), actual)
  assert.deepEqual(
    sent[0].plan.map((p) => p.sha256),
    [a.sha256, b.sha256],
  )
  assert.equal(new TextDecoder().decode(sent[0].bytes), first)
  assert.equal(new TextDecoder().decode(sent[0].second), second)
  const errors = [
    (data) => {
      data.a.steps[0].mask = 'x'
    },
    (data) => {
      data.b.steps[1].statistics.mean += 1
    },
    (data) => {
      delete data.b.sensitivity
    },
    (data) => {
      data.changes[0][0].metric_or_label = 'Z'
    },
    (data) => {
      data.changes[2].find((row) => row.metric_or_label === 'C').b_minus_a = 0
    },
    (data) => {
      data.changes[3][0].b_minus_a *= -1
    },
  ]
  for (const corrupt of errors) {
    const output = structuredClone(actual)
    corrupt(output)
    await assert.rejects(check({ output }), /disagrees/)
  }
  await assert.rejects(check({ cancel: true }), { name: 'AbortError' })
  assert.equal(stops, errors.length + 3)
})

test('downloaded scripts recompute both ordered files and reject changed inputs', async (t) => {
  const { saved } = await fixture()
  const dir = mkdtempSync(join(tmpdir(), 'solvio-compare-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const read = (name) => readFileSync(new URL('../browser-python/' + name, import.meta.url), 'utf8')
  const py = comparisonPython(saved.run, read('workflow.py'), read('workflow_compare.py'))
  const r = workflowScript(saved.run)
  assert.doesNotMatch(py + r, /\barm\b/)
  for (const [name, text] of [
    ['a.csv', first],
    ['b.tsv', second],
    ['study.R', r],
    ['comparison.py', py],
  ])
    writeFileSync(join(dir, name), text)
  const run = (cmd, ...args) =>
    spawnSync(cmd, [...args, join(dir, 'a.csv'), join(dir, 'b.tsv')], { encoding: 'utf8' })
  const python = () => run('uv', 'run', '--offline', '--no-project', join(dir, 'comparison.py'))
  const baseR = () => run('Rscript', '--vanilla', join(dir, 'study.R'))
  const x = python()
  assert.equal(x.status, 0, x.stderr)
  const { a, b, changes } = JSON.parse(x.stdout)
  assert.equal(a.shared, 4)
  assert.equal(b.shared, 6)
  assert.equal(changes[2].find((c) => c.metric_or_label === 'B').b_minus_a, 3.5)
  assert.equal(changes[2].find((c) => c.metric_or_label === 'C').b_minus_a, null)
  assert.ok(Math.abs(changes[3][0].b_minus_a + 2) < 1e-12)
  const y = baseR()
  if (y.error?.code === 'ENOENT' || /Use R with tools::sha256sum/.test(y.stderr))
    return t.skip('R with SHA-256 support unavailable')
  assert.equal(y.status, 0, y.stderr)
  assert.match(
    y.stdout,
    /File A[\s\S]*4 shared across all steps[\s\S]*File B[\s\S]*6 shared across all steps/,
  )
  writeFileSync(join(dir, 'b.tsv'), second + '\n')
  assert.match(python().stderr, /fingerprint/)
  assert.match(baseR().stderr, /fingerprint/)
})
