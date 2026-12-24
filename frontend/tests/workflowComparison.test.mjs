import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { reproduce } from '../src/chatReplay.ts'
import { readDataset } from '../src/dataset.ts'
import { comparisonGoal, compareLibraryResults, runLibrarySteps } from '../src/libraryWorkflow.ts'
import { asksToCompareWorkflows } from '../src/workflowComparison.ts'
import { comparisonPython } from '../src/workflowPython.ts'
import { workflowScript } from '../src/workflowScript.ts'

const first = 'arm,score,age\nA,1,20\nA,2,NA\nB,3,40\nB,4,50\nC,5,60\nNA,6,70'
const second = 'age\tscore\tarm\n20\t8\tB\n30\t7\tA\n40\t6\tB\n50\t5\tD\n60\t4\tA\n70\t3\tD'
const question =
  'Count arm, summarize score, compare score by arm, then correlate score with age across this table and this table'

async function fixture() {
  const a = await readDataset(new File([first], 'a.csv'))
  const b = await readDataset(new File([second], 'b.tsv'))
  const left = await runLibrarySteps(a, comparisonGoal(question))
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
  assert.equal(comparisonGoal(question + ' in Python'), undefined)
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
