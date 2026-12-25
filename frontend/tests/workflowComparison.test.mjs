import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { readDataset } from '../src/dataset.ts'
import {
  applyTemplate,
  compareFollowup,
  comparisonGoal,
  compareLibraryInputs,
  compareLibraryResults,
  runLibrarySteps,
} from '../src/libraryWorkflow.ts'
import {
  asksToCompareWorkflows,
  compareWorkflows,
  workflowDifferences,
} from '../src/workflowComparison.ts'
import {
  comparisonPython,
  matchesWorkflow,
  verifyComparison,
  workflowEstimates,
} from '../src/workflowPython.ts'
import { makeTemplate } from '../src/workflowTemplate.ts'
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
test('one grouped question separates common support from a reversal under pooled weights', async () => {
  const q = comparisonGoal(
    'Can you compare score by arm between this table and this table? Verify with Python.',
  )
  assert.deepEqual(q, { goal: 'Summarize score, compare score by arm', python: true })
  assert.equal(
    comparisonGoal('Compare score by arm across this table and this table without saving'),
    undefined,
  )
  assert.equal(
    comparisonGoal('Compare score by arm across this table and this table. Use Docker.'),
    undefined,
  )
  const a = await readDataset(
    new File(['arm,score\nX,0\nX,0\nX,0\nY,10\nX,NA\nNA,99\nZ,40'], 'a.csv'),
  )
  const pins = [
    { id: 'first', number: 1, format: 'csv' },
    { id: 'second', number: 2, format: 'csv' },
  ]
  async function compare(text) {
    const b = await readDataset(new File(['arm,score\n' + text], 'b.csv'))
    const saved = await compareLibraryInputs(a, b, q.goal, pins)
    const { report } = await reproduce(a, saved, b)
    return [saved.text, report.composition[1]]
  }
  // Group order is reversed. X and Y are lower in B despite a higher raw mean on shared rows.
  const small = { leftMean: 2e-16, rightMean: 1e-16, b_minus_a: -1e-16 }
  assert.equal(matchesWorkflow(small, { ...small, b_minus_a: 1e-16 }), false)
  const same = { leftMean: 1e4, rightMean: 1e4, b_minus_a: 0 }
  assert.equal(matchesWorkflow(same, { ...same, b_minus_a: 1e-12 }), true)
  const [text, check] = await compare('Y,9\nY,9\nY,9\nX,-1\nZ,NA\nNA,200')
  assert.deepEqual(check.weights, [
    { label: 'X', nA: 3, nB: 1 },
    { label: 'Y', nA: 1, nB: 3 },
  ])
  assert.equal(check.excludedA, 2)
  assert.equal(check.excludedB, 1)
  assert.deepEqual(check.observed, { leftMean: 2.5, rightMean: 6.5, b_minus_a: 4 })
  assert.deepEqual(check.pooled, { leftMean: 5, rightMean: 4, b_minus_a: -1 })
  assert.match(text, /reverses direction/)
  assert.match(text, /fewer than five/)
  const [one, single] = await compare('Y,2\nX,NA\nV,3\nNA,9')
  assert.match(one, /Only one named group/)
  assert.equal(single.pooled, null)
  const [none, disjoint] = await compare('U,2\nV,3\nNA,2')
  assert.match(none, /No named group/)
  assert.equal(disjoint.observed, null)
  assert.equal(disjoint.pooled, null)
  const [, unequal] = await compare('Y,9\nX,-1\nX,-1')
  assert.deepEqual(unequal.pooled, {
    leftMean: 20 / 7,
    rightMean: 13 / 7,
    b_minus_a: 13 / 7 - 20 / 7,
  })
})

test('older comparisons reproduce without adding new findings or changing their result fingerprint', async () => {
  const { a, b, saved } = await fixture()
  const settings = structuredClone(saved.run.settings)
  delete settings.plan.standardize
  const { snapshot, report } = compareWorkflows(a, settings.plan, b)
  assert.equal(Object.hasOwn(report, 'composition'), false)
  assert.doesNotMatch(snapshot.text, /pooled observed/)
  const run = await makeRecord({ input: a.sha256, settings, report })
  run.files = saved.run.files
  assert.notEqual(run.output, saved.run.output)
  await reproduce(a, { ...snapshot, run }, b)
  assert.doesNotMatch(workflowScript(run), /compare_mix/)
})

test('verification requires an exact replay, both worker sources, both row sets and matched differences', async () => {
  const { saved, a, b } = await fixture()
  const files = [new File([first], 'a.csv'), new File([second], 'b.tsv')]
  const { first: left, second: right, report } = await reproduce(a, saved, b)
  const actual = {
    composition: report.composition,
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
      data.composition[2].weights[0].nA++
    },
    (data) => {
      data.composition[2].pooled.rightMean += 0.1
    },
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
  const { a, b, changes, composition } = JSON.parse(x.stdout)
  assert.deepEqual(composition[2].pooled, { leftMean: 2.5, rightMean: 6.25, b_minus_a: 3.75 })
  assert.equal(composition[2].excludedA, 2)
  assert.equal(composition[2].excludedB, 2)
  assert.equal(a.shared, 4)
  assert.equal(b.shared, 6)
  assert.equal(changes[2].find((c) => c.metric_or_label === 'B').b_minus_a, 3.5)
  assert.equal(changes[2].find((c) => c.metric_or_label === 'C').b_minus_a, null)
  assert.ok(Math.abs(changes[3][0].b_minus_a + 2) < 1e-12)
  const y = baseR()
  if (y.error?.code === 'ENOENT' || /Use R with tools::sha256sum/.test(y.stderr))
    return t.skip('R with SHA-256 support unavailable')
  assert.equal(y.status, 0, y.stderr)
  assert.match(y.stdout, /Pooled mix A B B-A 2\.5 6\.25 3\.75/)
  assert.match(
    y.stdout,
    /File A[\s\S]*4 shared across all steps[\s\S]*File B[\s\S]*6 shared across all steps/,
  )
  writeFileSync(join(dir, 'b.tsv'), second + '\n')
  assert.match(python().stderr, /fingerprint/)
  assert.match(baseR().stderr, /fingerprint/)
})

test('downloaded scripts retain raw column positions and Python refuses an unreviewed rename', async (t) => {
  const { left, right, a } = await fixture()
  const spec = await makeTemplate(left, new File([first], 'a.csv'))
  const raw = second.replace('score', 'renamed_score')
  const b = await readDataset(new File([raw], 'b.tsv'))
  const pair = await applyTemplate(
    spec,
    [a, b],
    [left.run.files[0], right.run.files[0]],
    [{ file: 'B', template: 'score', header: 'renamed_score', column: 'c2' }],
  )
  const dir = mkdtempSync(join(tmpdir(), 'solvio-reviewed-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const read = (name) => readFileSync(new URL('../browser-python/' + name, import.meta.url), 'utf8')
  const script = () => comparisonPython(pair.run, read('workflow.py'), read('workflow_compare.py'))
  const r = workflowScript(pair.run)
  assert.doesNotMatch(script() + r, /renamed_score/)
  const paths = ['a.csv', 'b.tsv'].map((name) => join(dir, name))
  writeFileSync(paths[0], first)
  writeFileSync(paths[1], raw)
  const run = (cmd, args, input) =>
    spawnSync(cmd, [...args, '-', ...paths], { input, encoding: 'utf8' })
  const python = () => run('uv', ['run', '--offline', '--no-project', 'python'], script())
  const out = python()
  assert.equal(out.status, 0, out.stderr)
  assert.equal(JSON.parse(out.stdout).composition[2].pooled.b_minus_a, 3.75)
  delete pair.run.settings.aliases
  assert.match(python().stderr, /without a reviewed mapping/)
  const independent = run('Rscript', ['--vanilla'], r)
  if (
    independent.error?.code === 'ENOENT' ||
    /Use R with tools::sha256sum/.test(independent.stderr)
  )
    return t.skip('R with SHA-256 support unavailable')
  assert.equal(independent.status, 0, independent.stderr)
  assert.match(independent.stdout, /Pooled mix A B B-A 2\.5 6\.25 3\.75/)
})
