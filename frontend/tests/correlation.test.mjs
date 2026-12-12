import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, parseTable, sampleTable } from '../src/dataset.ts'
import { correlate, correlationCsv } from '../src/correlation.ts'
import { scatterPlot, nearestPoint } from '../src/scatter.ts'
import { readReplay, analysisJson, checkInput, checkReport } from '../src/replay.ts'

const table = await readDataset(new File([sampleTable], 'sample.csv'))
const sample = correlate(table, 1, 2, 'common', '', 'points')
function pairs(rows, rule = 'blank') {
  const data = {
    ...parseTable('x,y\n' + rows, ','),
    name: 'test.csv',
    sha256: null,
    delimiter: ',',
  }
  return correlate(data, 0, 1, rule, '', '')
}
function close(value, expected) {
  assert.ok(Number.isFinite(value) && Math.abs(value - expected) < 1e-13, value + ' vs ' + expected)
}

test('both coefficients use the same complete pairs and agree with independent reference results', () => {
  const { report, excluded, points } = sample
  assert.equal(report.observed, 13)
  assert.equal(report.missing, 3)
  assert.deepEqual(excluded, { missingXOnly: [4], missingYOnly: [5, 14], missingBoth: [] })
  assert.deepEqual(
    [...points.map((p) => p.row), ...Object.values(excluded).flat()].sort((a, b) => a - b),
    Array.from({ length: 16 }, (_, i) => i + 1),
  )
  close(report.pearson, 0.5000309790334903)
  close(report.spearman, 0.3972417571861556)
  const swapped = correlate(table, 2, 1, 'common', '', '')
  close(swapped.report.pearson, report.pearson)
  assert.equal(swapped.report.missingXOnly, 2)
})

test('Spearman midranks are assigned after exclusions even with ties on both axes', () => {
  const { report, excluded } = pairs('1,5\n2,2\n2,3\n3,1\n5,1\nNA,4\n4,n/a\n,null', 'common')
  close(report.pearson, -0.8078131663950782)
  close(report.spearman, -0.9473684210526315)
  assert.deepEqual(excluded, { missingXOnly: [6], missingYOnly: [7], missingBoth: [8] })
  const nonlinear = pairs('1,1\n2,4\n3,9\n4,16').report
  close(nonlinear.pearson, 0.9843740386976972)
  close(nonlinear.spearman, 1)
})

test('undefined coefficients retain the reason and all exclusions', () => {
  for (const rows of [',2\n3,\n,', '1,2\n3,', '1,1\n1,2', '2,1\n3,1']) {
    const { report } = pairs(rows)
    assert.equal(report.pearson, null)
    assert.equal(report.spearman, null)
    assert.ok(report.reason)
    assert.equal(report.observed + report.missing, report.input.rows)
  }
  assert.throws(() => scatterPlot(pairs(',2\n1,'), 85), /complete pair/)
  const two = pairs('42,15\n85,0').report
  assert.equal(two.pearson, -1)
  assert.equal(two.spearman, -1)
  assert.throws(() => pairs('NA,\n3,2'), /row 1/)
  assert.throws(() => pairs('1,2\n,<5'), /row 2/)
  assert.throws(() => correlate(table, 2, 2, 'common', '', ''), /different/)
})

test('finite scaled correlations and usable plots across numeric limits and dense tables', () => {
  const high = pairs('100000000000001,1\n100000000000002,2\n100000000000003,3')
  const varied = pairs('-1e100,1e-100\n0,0\n1e100,-1e-100')
  close(high.report.pearson, 1)
  close(varied.report.pearson, -1)
  const dense = pairs(Array.from({ length: 10000 }, (_, i) => i + ',' + (10000 - i)).join('\n'))
  close(dense.report.pearson, -1)
  close(dense.report.spearman, -1)
  for (const data of [high, varied, dense, pairs('1,2\n1,2'), sample]) {
    for (const width of [85, 175]) {
      const fig = scatterPlot(data, width)
      assert.equal(fig.marks.length, data.report.observed)
      for (const { cx, cy } of fig.marks)
        assert.ok(cx >= fig.left && cx <= fig.right && cy >= fig.top && cy <= fig.bottom)
      assert.equal(new Set(fig.xTicks.map((t) => t.label)).size, fig.xTicks.length)
      const first = fig.marks[0]
      assert.equal(nearestPoint(fig.marks, first.cx, first.cy, 1), 0)
      assert.equal(nearestPoint(fig.marks, 0, 0, 1), -1)
    }
  }
})

test('correlation exports omit observations and replay restores settings and catches changes', async () => {
  const figure = { width: 85, palette: 'mono' }
  const json = analysisJson(sample, figure)
  const csv = correlationCsv(sample.report)
  assert.doesNotMatch(json + csv, /sample\.csv|"points"\s*:|"excluded"\s*:|Visit,|Group/)
  const rows = parseTable(csv, ',')
  assert.equal(rows.rows.length, 1)
  close(Number(rows.rows[0][rows.columns.indexOf('pearson_r')]), sample.report.pearson)
  const replay = await readReplay(new File([json], 'plot.json'))
  checkInput(table, replay)
  assert.deepEqual(replay.figure, figure)
  const fresh = correlate(
    table,
    replay.column.position - 1,
    replay.yColumn.position - 1,
    replay.rule,
    replay.unit,
    replay.yColumn.unit,
  )
  assert.deepEqual(sample, fresh)
  assert.ok(checkReport(fresh, replay).matched)
  replay.saved.spearman = 0
  assert.equal(checkReport(fresh, replay).field, 'spearman')
  assert.throws(
    () => checkInput(table, { ...replay, yColumn: { ...replay.yColumn, name: 'other' } }),
    /columns/,
  )
  const invalid = { ...sample.report, yColumn: sample.report.column }
  await assert.rejects(
    readReplay(new File([JSON.stringify(invalid)], 'bad.json')),
    /Invalid correlation/,
  )
  const untrusted = {
    ...sample.report,
    column: { ...sample.report.column, name: '=1+2' },
    yColumn: { ...sample.report.yColumn, unit: '@ref' },
  }
  assert.match(correlationCsv(untrusted), /"'=1\+2".*"'@ref"/)
})
