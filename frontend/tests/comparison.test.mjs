import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable, sampleTable } from '../src/dataset.ts'
import { compare, comparisonCsv } from '../src/comparison.ts'
import { boxPlot } from '../src/boxPlot.ts'

const table = (text) => ({
  ...parseTable(text, ','),
  name: 'hidden.csv',
  delimiter: ',',
  sha256: 'digest',
})
const sample = compare(table(sampleTable), 2, 3, 'common', ' points ')
const mixed = compare(
  table('v,g\n1,A\nNA,B\n3,NA\n4,A\n,\n5,Missing label\n6,a'),
  0,
  1,
  'common',
  '',
)

test('sample denominators, units, order and group statistics reconcile', () => {
  const { report, series } = sample
  assert.equal(report.column.unit, 'points')
  assert.equal(report.observed, 14)
  assert.equal(report.missing, 2)
  assert.deepEqual(
    series.map((g) => [g.value, g.observed, g.missing]),
    [
      ['North', 8, 0],
      ['South', 6, 2],
    ],
  )
  assert.deepEqual(
    series.map((g) => g.statistics.median),
    [47.5, 34.5],
  )
  assert.deepEqual(
    series.flatMap((g) => g.rows).sort((a, b) => a - b),
    Array.from({ length: 16 }, (_, i) => i + 1),
  )
  assert.deepEqual(report.groupBy, { name: 'Site', position: 4 })
})
test('missing labels stay separate from literal labels and empty groups are retained', () => {
  const { series, report } = mixed
  assert.deepEqual(
    series.map((g) => g.value),
    ['A', 'B', 'Missing label', 'a', null],
  )
  assert.deepEqual(series.at(-1).rows, [3, 5])
  assert.equal(series[1].statistics, null)
  assert.equal(series[1].missing, 1)
  assert.equal(series.at(-1).statistics.sampleSD, null)
  assert.equal(
    report.groups.reduce((n, g) => n + g.count, 0),
    7,
  )
  assert.equal(
    report.groups.reduce((n, g) => n + g.observed, 0),
    5,
  )
  assert.equal(series[0].statistics.q1, 1.75)
  const blank = compare(table('v,g\n1,NA\n2,null\n3,'), 0, 1, 'blank', '')
  assert.deepEqual(
    blank.series.map((g) => g.value),
    ['NA', 'null', null],
  )
})
test('rejects invalid selection, excessive categories and nonnumeric observations even without a label', () => {
  const t = table('v,g\n1,A\n2,B\nND,')
  for (const i of [0, 2, -1, 0.5])
    assert.throws(() => compare(t, 0, i, 'common', ''), /different columns/)
  assert.throws(() => compare(t, 0, 1, 'common', ''), /row 3/)
  assert.throws(() => compare(table('v,g\n1,A\n2,NA'), 0, 1, 'common', ''), /2 to 12/)
  assert.throws(() => compare(table('v,g\n,A\n,B'), 0, 1, 'blank', ''), /observed/)
  const many = table('v,g\n' + Array.from({ length: 13 }, (_, i) => '1,' + i).join('\n'))
  assert.throws(() => compare(many, 0, 1, 'blank', ''), /2 to 12/)
})
test('group exports contain aggregate values, quoted CSV and no row lists or unrelated fields', () => {
  const { report } = compare(
    table('v,g,private\n-3,"=1,2",secret\n5,@B,x\n4,,y'),
    0,
    1,
    'blank',
    '  +unit',
  )
  const csv = comparisonCsv(report)
  assert.doesNotMatch(csv + JSON.stringify(report), /hidden.csv|secret|private|"rows":\[/)
  const parsed = parseTable(csv, ',')
  const records = parsed.rows.map((row) =>
    Object.fromEntries(parsed.columns.map((k, i) => [k, row[i]])),
  )
  assert.equal(records[0].unit, "'+unit")
  assert.equal(records[0].label, "'=1,2")
  assert.equal(records[1].label, "'@B")
  assert.equal(records[0].mean, '-3')
  assert.equal(records[0].sample_sd, '')
  assert.equal(records[0].input_sha256, 'digest')
  assert.equal(records[2].missing_label, 'true')
  assert.equal(records[2].label, '')
})
test('box plots share an axis and preserve empty groups and degenerate ranges at both widths', () => {
  for (const width of [85, 175]) {
    const fig = boxPlot(mixed.report, width)
    assert.equal(fig.rows[0].marks.min, fig.left)
    assert.equal(fig.rows[3].marks.max, fig.right)
    assert.equal(fig.rows[1].marks, null)
    assert.equal(fig.rows.at(-1).marks.median, fig.left + 0.4 * (fig.right - fig.left))
    const constant = boxPlot(compare(table('v,g\n0,a\n0,b'), 0, 1, 'blank', '').report, width)
    assert.equal(constant.ticks.length, 1)
    assert.equal(constant.rows[0].marks.q1, (constant.left + constant.right) / 2)
    const narrow = boxPlot(
      compare(table('v,g\n1.000000001,a\n1.000000002,b'), 0, 1, 'blank', '').report,
      width,
    )
    assert.deepEqual(
      narrow.ticks.map((t) => t.label),
      ['1.000000001', '1.000000002'],
    )
  }
})
