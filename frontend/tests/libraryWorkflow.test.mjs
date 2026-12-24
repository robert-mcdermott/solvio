import { createHash } from 'node:crypto'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { spawnSync } from 'node:child_process'
import { workflowScript } from '../src/workflowScript.ts'

import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { librarySteps, runLibrarySteps } from '../src/libraryWorkflow.ts'
import { replayCalculation } from '../src/chatReplay.ts'

const csv = 'arm,CRP,age\nA,1,21\nA,3,34\nA,2,35\nB,4,NA\nB,5,31\nB,3,44'
const table = { ...parseTable(csv, ','), sha256: 'a'.repeat(64) }
const next = {
  ...parseTable('age,arm,CRP\n12,A,1\n13,A,2\n18,A,3\n25,B,1\n27,B,3\n31,B,7', ','),
  sha256: 'b'.repeat(64),
}
const query = 'Summarize CRP, compare CRP by arm, then plot CRP versus age in this table.'
const repeat = 'Repeat this workflow on this table.'
const pin = { id: 'original', format: 'csv', number: 1 }
test('composed chat results report shared denominators and reproduce against reordered files', async () => {
  const saved = await runLibrarySteps(table, query)
  saved.run.files = [pin]
  assert.equal(saved.figure.kind, 'scatter')
  assert.equal(saved.figure.pairs.length, 5)
  assert.match(saved.text, /5 shared across all steps/)
  assert.match(saved.text, /Steps use different rows/)
  await replayCalculation(table, saved)
  const result = await runLibrarySteps(next, repeat, { table, saved })
  assert.equal(result.figure.pairs.length, 6)
  assert.equal(result.run.input, next.sha256)
  assert.deepEqual(
    result.run.settings.plan.steps.map((s) => s.x),
    ['c3', 'c3', 'c1'],
  )
  assert.match(result.text, /All steps use the same observed rows/)
  await replayCalculation(next, result)
  const changed = { ...next, columns: ['age', 'arm', 'other'] }
  await assert.rejects(runLibrarySteps(changed, repeat, { table, saved }), /header/)
  await assert.rejects(
    runLibrarySteps(next, repeat, { table, saved: { ...saved, text: 'changed' } }),
    /differs/,
  )
})
test('unmatched steps, filters, identifiers and ambiguous inputs stop the entire workflow', async () => {
  for (const bad of [
    'compare CRP by sex',
    'plot CRP versus age for women',
    'summarize age where age > 30',
    'count patient ID',
    'plot age versus CRP and plot CRP versus age',
    'summarize CRP',
  ]) {
    await assert.rejects(runLibrarySteps(table, 'Summarize CRP, then ' + bad + ' in this table'))
  }
  await assert.rejects(runLibrarySteps(table, repeat))
  const grouped = await runLibrarySteps(table, 'Using this table, count arm and compare CRP by arm')
  assert.equal(grouped.figure.kind, 'grouped')
})

test('R export reproduces four steps, including missing labels and pairwise deletion', async (t) => {
  const data = csv.replace('A,2,35', 'NULL,2,35').replaceAll(',', '\t')
  const input = {
    ...parseTable(data, '\t'),
    sha256: createHash('sha256').update(data).digest('hex'),
  }
  const { run, text } = await runLibrarySteps(input, 'Count arm, ' + query)
  run.files = [{ ...pin, format: 'tsv' }]
  const script = workflowScript(run)
  assert.ok(script && !script.includes('CRP') && !script.includes('NULL,2'))
  const dir = mkdtempSync(join(tmpdir(), 'solvio-reproduce-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  writeFileSync(join(dir, 'study.R'), script)
  const execute = (contents) => {
    writeFileSync(join(dir, 'data.tsv'), contents)
    return spawnSync('Rscript', ['--vanilla', 'study.R', 'data.tsv'], {
      cwd: dir,
      encoding: 'utf8',
    })
  }
  const result = execute(data)
  if (result.error?.code === 'ENOENT' || /Use R with tools::sha256sum/.test(result.stderr))
    return t.skip('R with SHA-256 support unavailable')
  assert.equal(result.status, 0, result.stderr)
  assert.match(result.stdout, /<NA>/)
  assert.match(result.stdout, /Step 2[\s\S]*6\.0+\s+0\.0+\s+3\.0+\s+1\.414/)
  assert.match(result.stdout, /Step 3[\s\S]*Observed 6 of 6/)
  assert.match(result.stdout, /Step 4[\s\S]*Observed 5 of 6[\s\S]*pearson\s+spearman/)
  assert.match(result.stdout, /0\.366569\d*\s+0\.205195/)
  assert.match(text, /4 shared across all steps/)
  assert.match(result.stdout, /4 shared across all steps/)
  const changed = execute(data + '\n')
  assert.notEqual(changed.status, 0)
  assert.match(changed.stderr, /fingerprint differs/)
})
test('R export refuses altered workflow operations, positions and fingerprints', async () => {
  const { run } = await runLibrarySteps(table, query)
  assert.equal(workflowScript(run), undefined)
  run.files = [pin]
  assert.ok(workflowScript(run))
  assert.equal(workflowScript({ ...run, input: 'unverified' }), undefined)
  for (const bad of [
    { x: 'c1);message(1)' },
    { x: 'c101' },
    { operation: 'followup' },
    { missing: 'blank' },
  ]) {
    const modified = structuredClone(run)
    Object.assign(modified.settings.plan.steps[1], bad)
    assert.equal(workflowScript(modified), undefined)
  }
})

test('natural Python checks apply to every step while preserving tool and privacy restrictions', async () => {
  const base = 'Count arm and summarize CRP in this table'
  for (const prompt of [
    base + '. Check the estimates with Python.',
    base + ', then verify with browser Python',
    base + ' and double-check the numbers in Python.',
    'Using Python, ' + base,
    'Could you use Python to ' + base,
    base + ' in Python.',
  ])
    assert.deepEqual(librarySteps(prompt), { goal: base, action: 'compose', python: true }, prompt)
  assert.equal(librarySteps(base).python, false)
  assert.equal(
    librarySteps('Repeat this workflow on this table and verify with Python').action,
    'repeat',
  )
  for (const prompt of [
    'Run a regression in Python on this table',
    base + ' in Python on the server',
    base + ' in a Docker container. Verify with Python.',
    base + ' without saving, verify with Python',
    base + ' and do not verify in Python',
    base + '. Verify in Python only for women',
    base + ' on Slurm using Python',
  ])
    assert.equal(librarySteps(prompt), undefined, prompt)
  // A caller cannot silently save the browser-only result when Python was requested.
  await assert.rejects(runLibrarySteps(table, base + '. Verify with Python.'))
})
