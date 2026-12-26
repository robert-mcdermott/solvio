import { createHash } from 'node:crypto'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { spawnSync } from 'node:child_process'
import { workflowScript } from '../src/workflowScript.ts'

import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import {
  librarySteps,
  projectWorkflow,
  runLibrarySteps,
  workflowEdit,
  workflowDownloadIntent,
  reviseWorkflow,
} from '../src/libraryWorkflow.ts'
import { makeRecord, recalculate, replayCalculation } from '../src/chatReplay.ts'

test('explicit workflow exports stay local without swallowing conditions or sharing requests', () => {
  for (const command of [
    'Export this workflow as a ZIP.',
    'Could you please download the checked workflow zip?',
    'Download a reproducibility package',
    'Give me the reproducibility bundle please',
  ]) assert.equal(workflowDownloadIntent(command), 'zip')
  assert.equal(workflowDownloadIntent('Download the R script'), 'r')
  assert.equal(workflowDownloadIntent('Export Python code for this comparison'), 'python')
  for (const question of [
    'Do not download this workflow as a ZIP',
    'Download a ZIP without the group labels',
    'Email the R script',
    'Download the Python script and run it',
    'Explain the Python code',
    'Create a Python script to impute missing outcomes',
    'Download the report',
  ]) assert.equal(workflowDownloadIntent(question), undefined)
})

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
  assert.match(
    result.stdout,
    /Missing-data sensitivity on shared rows[\s\S]*percent\s+50\s+50[\s\S]*0\.4311306\s+0\.3162278/,
  )
  assert.match(text, /Missing-data sensitivity · 4 shared rows/)
  assert.match(text, /Pearson 0.36657 → 0.43113, Spearman 0.2052 → 0.31623/)
  assert.match(text, /\(missing label\) \(n = 1 → 0\) 2 → unavailable/)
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

test('reports sign changes on common observations without replacing the original figure', async () => {
  const data = {
    ...parseTable('site,score,age\nA,3,10\nB,2,20\nA,1,30\nNA,50,70\nNA,60,80', ','),
    sha256: table.sha256,
  }
  const result = await runLibrarySteps(data, 'Count site and plot score versus age in this table')
  assert.equal(result.figure.pairs.length, 5)
  assert.match(result.text, /Missing-data sensitivity · 3 shared rows/)
  assert.match(result.text, /Sign reversal for Pearson and Spearman/)
  await replayCalculation(data, result)
})

test('common observations can be empty or have insufficient variation', async () => {
  for (const [csv, note] of [
    ['A,NA,NA\nB,NA,NA\nNA,5,30\nNA,3,11', /No row contributed/],
    ['A,2,20\nB,NA,NA\nNA,5,30\nNA,3,11', /1 shared row\n.*\n.*\n.*too few pairs/],
    ['A,2,20\nB,3,20\nNA,5,30\nNA,3,11', /Pearson .* → unavailable/],
  ]) {
    const data = { ...parseTable('site,score,age\n' + csv, ','), sha256: table.sha256 }
    const result = await runLibrarySteps(data, 'Count site and plot score versus age in this table')
    assert.match(result.text, note)
    await replayCalculation(data, result)
  }
})

test('earlier saved workflows reproduce without silently adding a new sensitivity result', async () => {
  const { run } = await runLibrarySteps(table, query)
  const settings = structuredClone(run.settings)
  delete settings.sharedRows
  const { snapshot, figure, report } = recalculate(table, settings, true)
  const previous = await makeRecord({ input: table.sha256, settings, report })
  assert.doesNotMatch(snapshot.text, /Missing-data sensitivity/)
  await replayCalculation(table, { ...snapshot, figure, run: previous })
  assert.notEqual(run.output, previous.output)
  await assert.rejects(replayCalculation(table, { ...snapshot, figure, run }), /differs/)
})

test('chat edits keep the original rows, preserve the saved result and recalculate coverage', async () => {
  const original = await runLibrarySteps(table, 'Count arm and compare CRP by arm in this table')
  original.run.files = [pin]
  original.run.pythonCheck = { output: original.run.output }
  const before = structuredClone(original)
  const edit = async (saved, request) => {
    const action = workflowEdit(request)
    assert.ok(action?.change, request)
    const revised = await reviseWorkflow(table, saved, action.change)
    assert.deepEqual(revised.run.files, [pin])
    await replayCalculation(table, revised)
    return revised
  }
  const added = await edit(original, 'Can you add a plot of CRP versus age?')
  assert.equal(added.run.settings.plan.focus, 2)
  assert.equal(added.figure.pairs.length, 5)
  assert.match(added.text, /5 shared across all steps/)
  assert.ok(!added.run.pythonCheck)
  const replaced = await edit(added, 'Change step 3 to a summary of CRP')
  assert.equal(replaced.run.settings.plan.steps[2].operation, 'summary')
  assert.match(replaced.text, /6 shared across all steps/)
  const removed = await edit(replaced, 'Drop step 1')
  assert.equal(removed.run.settings.plan.focus, 1)
  const focused = await edit(removed, 'Show the chart for step 1')
  assert.equal(focused.figure.kind, 'grouped')
  const verified = await edit(original, 'Verify this workflow with Python')
  assert.equal(verified.run.output, original.run.output)
  assert.notEqual(verified.run, original.run)
  assert.deepEqual(before, original)
})

test('workflow edits never silently apply subsets, use a newer input or save stale verification', async () => {
  for (const request of [
    'Show step 3 without saving',
    'Add a plot of CRP vs age in Docker',
    'Replace step 2 with a summary of CRP in R',
    'Remove step 3 and apply a filter',
    'Add a summary of CRP only for age > 30',
  ])
    assert.ok(workflowEdit(request)?.error, request)
  for (const request of [
    'Repeat on @me/file.csv',
    'Explain step 2',
    'Also compare with published studies',
    'Count arm and summarize CRP',
  ])
    assert.equal(workflowEdit(request), undefined)
  const saved = await runLibrarySteps(table, query)
  saved.run.files = [pin]
  const edit = (q) => workflowEdit(q).change
  assert.equal(workflowEdit('Add a summary of age. Check it with Python.').python, true)
  await assert.rejects(reviseWorkflow(next, saved, edit('Show step 1')), /original file/)
  await assert.rejects(
    reviseWorkflow(table, { ...saved, text: 'changed' }, edit('Show step 1')),
    /differs/,
  )
  await assert.rejects(reviseWorkflow(table, saved, edit('Show step 4')), /1 to 3/)
  await assert.rejects(
    reviseWorkflow(table, saved, edit('Replace step 2 with a summary of CRP')),
    /already step/,
  )
  const grouped = await reviseWorkflow(table, saved, edit('Now plot CRP by arm'))
  assert.equal(grouped.run.settings.plan.focus, 1)
  assert.equal(grouped.run.settings.plan.steps.length, 3)
  await assert.rejects(reviseWorkflow(table, saved, edit('Add a summary of Height')), /match/)
  const four = await reviseWorkflow(table, saved, edit('Also count arm'))
  await assert.rejects(reviseWorkflow(table, four, edit('Add a summary of age')), /four steps/)
  const two = await reviseWorkflow(table, saved, edit('Remove step 3'))
  await assert.rejects(reviseWorkflow(table, two, edit('Remove step 2')), /two workflow steps/)
})

test('one request can specify a project verification destination or stay in the browser', async () => {
  for (const [request, execution] of [
    [query + ' Verify in R and Python.', 'auto'],
    [query + ' Verify in R and Python on a remote agent.', 'remote'],
    [
      'Run an R and Python pipeline on this table: summarize CRP, compare CRP by arm, then plot CRP versus age',
      'auto',
    ],
    [
      'Use Python to summarize CRP, compare CRP by arm, then plot CRP versus age in this table then verify in R.',
      'auto',
    ],
    ['Compare CRP by arm in this table in a local container', 'local'],
  ]) {
    const instruction = projectWorkflow(request)
    assert.equal(instruction?.execution, execution, request)
    assert.equal(instruction.verify, true)
    const result = await runLibrarySteps(table, instruction.steps.goal)
    assert.equal(result.run.settings.plan.steps[0].operation, 'summary')
    assert.equal(result.run.settings.plan.steps[1].operation, 'groups')
  }
  assert.equal(projectWorkflow(query).verify, false)
  assert.equal(projectWorkflow(query + ' Run in the browser only.').browserOnly, true)
  assert.throws(() => projectWorkflow(query + ' Verify in R in the browser.'), /project runner/)
  assert.equal(projectWorkflow(query + ' Avoid sending data to a remote worker.'), undefined)
  assert.equal(projectWorkflow(query + ' Verify in Python.'), undefined)
  await assert.rejects(
    runLibrarySteps(table, projectWorkflow(query + ' Exclude women. Verify in R.').steps.goal),
    /every step/,
  )
})

test('large workflow display bins do not replace individual observations in either verification step', async () => {
  const { planPipeline } = await import('../src/workflowPipeline.ts')
  const rows = Array.from({ length: 10001 }, (_, i) => [
    i % 2 ? 'A' : 'B',
    String(1 + (i % 17)),
    i === 1 ? 'NA' : String((i % 70) + 20),
  ])
  const large = { ...table, rows }
  const saved = await runLibrarySteps(large, query)
  saved.run.files = [pin]
  assert.equal(saved.figure.pairs.length, 40)
  assert.match(saved.text, /40 equal-width/)
  const { stages } = await planPipeline(large, saved)
  assert.deepEqual(
    stages.map((s) => s.rows),
    [10001, 10000],
  )
})
