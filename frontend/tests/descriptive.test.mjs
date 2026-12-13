import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { parseTable, readDataset, sampleTable } from '../src/dataset.ts'
import { analyze, profile, statistics, summaryCsv } from '../src/descriptive.ts'

const table = (text) => ({
  ...parseTable(text, ','),
  name: 'private.csv',
  delimiter: ',',
  sha256: null,
})
const numeric = (text, rule = 'blank') => analyze(table(text), 0, 'numeric', rule, '')

test('reads UTF-8, quoted cells, embedded newlines, doubled quotes and final blanks', async () => {
  const text = '\ufeffgroup\tlabel\tscore\r\n" A "\t"β\t""test""\r\nnext"\t3\r\nB\tok\t'
  const parsed = await readDataset(new File([text], 'example.TSV'))
  assert.deepEqual(parseTable('"Time, months"\n1', '\t').columns, ['Time, months'])
  assert.equal(parsed.sha256, createHash('sha256').update(text).digest('hex'))
  assert.deepEqual(parsed.columns, ['group', 'label', 'score'])
  assert.deepEqual(parsed.rows, [
    ['A', 'β\t"test"\nnext', '3'],
    ['B', 'ok', ''],
  ])
  assert.deepEqual(table('title,value\n"a,b",10\n').rows, [['a,b', '10']])
  assert.deepEqual(table('x\n\n42\n').rows, [[''], ['42']])
})

test('malformed, oversized and ambiguous inputs fail without silent truncation', async () => {
  for (const text of [
    '',
    'x',
    ',x\n1,2',
    'x, x\n1,2',
    'x,y\n1',
    'x\n"bad',
    'x\na"b',
    'x\n"a"b',
    'x\0\n1',
    'x\ty\n1\t2',
    'x\n' + 'a'.repeat(10001),
    'x\n' + '1\n'.repeat(10001),
    Array.from({ length: 101 }, (_, i) => String(i)).join(',') + '\n1',
  ]) {
    assert.throws(() => table(text))
  }
  await assert.rejects(readDataset(new File([new Uint8Array([0xff, 0xfe])], 'input.csv')), /UTF-8/)
  await assert.rejects(readDataset(new File(['x\n1'], 'input.xlsx')), /CSV or TSV/)
  await assert.rejects(readDataset(new File(['x'.repeat(1048577)], 'big.csv')), /1 MiB/)
})

test('missing markers are opt-in and malformed numeric values never drop from the denominator', () => {
  const data = table('value\n1.2e2\nNA\nn/a\n null \n\n-.5')
  assert.deepEqual(profile(data, 'blank')[0].invalidRows, [2, 3, 4])
  assert.throws(() => analyze(data, 0, 'numeric', 'blank', ''), /data row 2/)
  const { report, groups } = analyze(data, 0, 'numeric', 'common', ' months ')
  assert.equal(report.observed, 2)
  assert.equal(report.missing, 4)
  assert.equal(report.column.unit, 'months')
  assert.equal(report.statistics.mean, 59.75)
  assert.deepEqual(groups.at(-1).rows, [2, 3, 4, 5])
  for (const value of [
    '+',
    'Infinity',
    'NaN',
    '9999999999999999',
    '0xff',
    '1e-500',
    '1e400',
    '"1,000"',
    '<5',
    '5 mg',
    '2%',
    '=42',
  ]) {
    assert.throws(() => numeric('x\n1\n' + value), /row 2/)
  }
  assert.throws(() => numeric('x\n' + '0'.repeat(65)), /row 1/)
  assert.throws(() => numeric('x\nNA\n', 'common'), /observed/)
})

test('linear quartiles, sample SD, cancellation, singleton and constant observations', () => {
  assert.deepEqual(statistics([5, 1, 3, 2, 4]), {
    min: 1,
    q1: 2,
    median: 3,
    q3: 4,
    max: 5,
    mean: 3,
    sampleSD: Math.sqrt(2.5),
  })
  assert.equal(statistics([1, 2, 3, 4]).q1, 1.75)
  assert.equal(statistics([-1e20, 1, 1e20]).mean, 1 / 3)
  assert.equal(statistics([42]).sampleSD, null)
  assert.equal(statistics([0.1, 0.1, 0.1]).sampleSD, 0)
  assert.deepEqual(numeric('x\n3\n3').groups, [
    { kind: 'interval', lower: 3, upper: 3, inclusive: true, rows: [1, 2] },
  ])
})

test('every observation occupies exactly one interval, including edges and the maximum', () => {
  const { groups } = numeric('x\n0\n1\n2\n3')
  assert.deepEqual(
    groups.map((g) => g.rows),
    [[1], [2], [3, 4]],
  )
  const rows = Array.from({ length: 10000 }, (_, i) => i - 5000)
  const analysis = numeric('x\n' + rows.join('\n'))
  assert.equal(analysis.groups.length, 12)
  assert.deepEqual(
    analysis.groups.flatMap((g) => g.rows),
    rows.map((_, i) => i + 1),
  )
  for (const group of analysis.groups)
    for (const n of group.rows) {
      assert.ok(
        rows[n - 1] >= group.lower &&
          (rows[n - 1] < group.upper || (group.inclusive && rows[n - 1] === group.upper)),
      )
    }
})

test('categories preserve case, zero padding and literal text and remain bounded', () => {
  const data = table('code\n001\nB\nb\nB\n__proto__\nNA\n\n')
  assert.equal(profile(data, 'blank')[0].leadingZero, true)
  const { report, groups } = analyze(data, 0, 'categorical', 'common', 'discard')
  assert.deepEqual(
    groups.map((g) => g.rows),
    [[2, 4], [1], [3], [5], [6, 7]],
  )
  assert.equal(report.column.unit, '')
  assert.equal(report.statistics, null)
  const many = table('x\n' + Array.from({ length: 31 }, (_, i) => i).join('\n'))
  assert.throws(() => analyze(many, 0, 'categorical', 'blank', ''), /30/)
})

test('deterministic exports omit row lists, unselected columns and file names', async () => {
  const data = await readDataset(new File([sampleTable], 'private.csv'))
  const analysis = analyze(data, 2, 'numeric', 'common', 'points')
  assert.equal(analysis.report.statistics.median, 43)
  assert.equal(analysis.report.statistics.q1, 38)
  assert.equal(analysis.report.statistics.q3, 54.25)
  assert.equal(analysis.report.statistics.sampleSD, 14.732038794171261)
  assert.deepEqual(analysis.report, analyze(data, 2, 'numeric', 'common', 'points').report)
  const csv = summaryCsv(analysis)
  assert.doesNotMatch(
    csv + JSON.stringify(analysis.report),
    /private\.csv|Baseline fatigue|"rows":\[/,
  )
  const parsed = table(csv)
  assert.equal(parsed.rows.length, 6)
  assert.equal(
    parsed.rows.reduce((n, r) => n + Number(r[parsed.columns.indexOf('count')]), 0),
    16,
  )
  assert.ok(csv.includes(data.sha256))
  const labels = table('=title\n"=SUM(1,2)"\n@name')
  const quoted = summaryCsv(analyze(labels, 0, 'categorical', 'blank', ''))
  assert.match(quoted, /"'=title"/)
  assert.match(quoted, /"'=SUM\(1,2\)"/)
  assert.match(quoted, /"'@name"/)
  assert.match(summaryCsv(numeric('x\n-5\n-1')), /"-5"/)
})
