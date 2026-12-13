import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { analyze } from '../src/descriptive.ts'
import { compare } from '../src/comparison.ts'
import { readReplay, checkReport, checkInput, analysisJson } from '../src/replay.ts'

const read = (text, name = 'input.csv') => readDataset(new File([text], name))
const parse = (value) => readReplay(new File([JSON.stringify(value)], 'saved.json'))
const table = await read(sampleTable)
const scores = analyze(table, 2, 'numeric', 'common', 'points')
const groups = compare(table, 2, 3, 'common', 'points')
const figure = { width: 85, palette: 'mono' }

test('new and legacy group exports restore the column, grouping, units and missing rule', async () => {
  for (const text of [JSON.stringify(groups.report), analysisJson(groups, figure)]) {
    const replay = await readReplay(new File([text], 'GROUP.JSON'))
    checkInput(table, replay)
    const fresh = compare(
      table,
      replay.column.position - 1,
      replay.groupBy.position - 1,
      replay.rule,
      replay.unit,
    )
    assert.deepEqual(fresh, groups)
    assert.ok(checkReport(fresh, replay).matched)
    assert.deepEqual(replay.figure, JSON.parse(text).figure)
    assert.doesNotMatch(text, /input\.csv|"rows":\s*\[/)
  }
})

test('summary exports restore numeric and categorical settings, including TSV labels', async () => {
  const tsv = await read('code\tlabel\r\n001\tα\r\n002\tNA\r\n', 'a.tsv')
  for (const [data, result] of [
    [tsv, analyze(tsv, 0, 'categorical', 'blank', '')],
    [table, scores],
  ]) {
    const replay = await parse(JSON.parse(analysisJson(result, figure)))
    checkInput(data, replay)
    const fresh = analyze(data, replay.column.position - 1, replay.method, replay.rule, replay.unit)
    assert.deepEqual(fresh, result)
    assert.equal(replay.figure, undefined)
    assert.ok(checkReport(fresh, replay).matched)
  }
})

test('verify exact bytes independent of filename and reject changed metadata or missing crypto', async () => {
  const saved = await parse(groups.report)
  checkInput(await read(sampleTable, 'renamed.CSV'), saved)
  for (const text of [
    sampleTable.replace('62', '63'),
    sampleTable.replaceAll('\n', '\r\n'),
    '\ufeff' + sampleTable,
  ]) {
    const modified = await read(text)
    assert.throws(() => checkInput(modified, saved), /fingerprint differs/)
  }
  assert.throws(() => checkInput({ ...table, sha256: null }, saved), /unavailable/)
  for (const patch of [
    { input: { ...groups.report.input, rows: 14 } },
    { input: { ...groups.report.input, delimiter: '\t' } },
    { column: { ...groups.report.column, name: 'renamed' } },
    { groupBy: { ...groups.report.groupBy, position: 1 } },
  ]) {
    const replay = await parse({ ...groups.report, ...patch })
    assert.throws(() => checkInput(table, replay), /columns or format/)
  }
})

test('reject unrecognized versions, invalid settings and incomplete or oversized reports', async () => {
  const r = scores.report
  for (const patch of [
    { version: 'future' },
    { input: { ...r.input, sha256: null } },
    { input: { ...r.input, sha256: 'x'.repeat(64) } },
    { method: 'other' },
    { missingRule: 'infer' },
    { column: { ...r.column, unit: 'x'.repeat(41) } },
    { column: { ...r.column, position: 1.5 } },
    { distribution: [] },
    { figure },
  ]) {
    await assert.rejects(parse({ ...r, ...patch }))
  }
  for (const patch of [
    { groupBy: groups.report.column },
    { figure: { width: 999, palette: 'teal' } },
    { figure: { width: 85, palette: 'other' } },
  ])
    await assert.rejects(parse({ ...groups.report, ...patch }))
  await assert.rejects(readReplay(new File(['{}'], 'saved.txt')), /JSON file/)
  await assert.rejects(readReplay(new File(['{'], 'saved.json')), /UTF-8 JSON/)
  await assert.rejects(readReplay(new File([new Uint8Array([255])], 'saved.json')), /UTF-8 JSON/)
  await assert.rejects(
    readReplay(new File(['x'.repeat(2 * 1024 * 1024 + 1)], 'saved.json')),
    /2 MiB/,
  )
})

test('compare only freshly calculated reports, ignoring key order but detecting disagreement', async () => {
  const reversed = Object.fromEntries(Object.entries(scores.report).reverse())
  assert.ok(checkReport(scores, await parse(reversed)).matched)
  for (const change of [
    (r) => r.statistics.mean++,
    (r) => r.distribution[0].count++,
    (r) => r.distribution.reverse(),
    (r) => delete r.statistics,
    (r) => (r.statistics.median = '80.5'),
    (r) => (r.extra = 'unexpected'),
  ]) {
    const report = structuredClone(scores.report)
    change(report)
    assert.equal(checkReport(scores, await parse(report)).matched, false)
  }
  const altered = structuredClone(groups.report)
  altered.groups[0].statistics.q3 = 0
  assert.equal(checkReport(groups, await parse(altered)).field, 'groups[0].statistics.q3')
  assert.equal(groups.report.groups[0].statistics.q3, 58)
})
