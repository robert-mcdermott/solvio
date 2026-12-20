import test from 'node:test'
import assert from 'node:assert/strict'
import { axis, pathwayPanels } from '../src/publishedPathways.ts'

const sources = [
  { key: 'PMC77', pmid: '7' },
  { key: 'PMC88', pmid: '8' },
]
const row = {
  ref: 1,
  pmid: '7',
  pmcid: 'PMC77',
  geneSet: 'HALLMARK_DNA_REPAIR',
  table: 'Table 1',
  row: 2,
  group: 'Group A',
  caption: 'Contrast',
  score: '−1.24',
  fdr: '< 0.01',
}
const other = { ...row, ref: 2, pmid: '8', pmcid: 'PMC88', score: '1.60', fdr: '0.000' }
const score = {
  ref: 1,
  measure: 'NES',
  value: '1.50',
  label: 'NES 1.50 · FDR < 0.02',
  quote: 'Reviewed',
  contrast: 'A versus B',
}
test('retain printed bounds and group per publication, separating libraries and checked estimates', () => {
  const panels = pathwayPanels(
    {
      name: 'DNA repair',
      tableRows: [row, other, { ...other, geneSet: 'KEGG_DNA_REPAIR' }],
      estimates: [score, { ...score, ref: 2 }],
    },
    sources,
  )
  assert.equal(panels.length, 3)
  assert.deepEqual(
    panels.map((p) => p.rows.length),
    [2, 1, 2],
  )
  assert.deepEqual(
    panels.map((p) => p.table),
    [true, true, false],
  )
  const [a, b] = panels[0].rows
  assert.equal(a.value, -1.24)
  assert.match(a.detail, /PMC77 · Table 1 row 2 · Contrast · Group A/)
  assert.match(a.printed, /< 0.01/)
  assert.match(b.printed, /1.60 .*0.000/)
  const { position, ticks } = axis(panels[0])
  assert.deepEqual(
    ticks.map((t) => t.label),
    ['-2', '0', '2'],
  )
  assert.equal(position(-1) + position(1), 2 * position(0))
})
test('suppress unlinked, nonfinite and isolated prose values', () => {
  assert.deepEqual(
    pathwayPanels(
      {
        name: 'DNA repair',
        tableRows: [
          { ...row, ref: 2 },
          { ...row, pmid: '8' },
          { ...row, score: '1e500' },
          { ...row, ref: 3 },
        ],
        estimates: [score],
      },
      sources,
    ),
    [],
  )
})
test('plot ratios and their intervals on a log axis within an endpoint, measure and adjustment class', () => {
  const ratio = {
    ...score,
    measure: 'risk ratio',
    endpoint: 'survival',
    label: 'survival · Risk ratio 1.5',
    low: '0.5',
    high: '2',
    level: '95',
  }
  const [p, ...rest] = pathwayPanels(
    {
      name: 'DNA repair',
      estimates: [
        ratio,
        { ...ratio, ref: 2, value: '0.75' },
        { ...ratio, adjusted: true },
        { ...ratio, endpoint: 'recurrence' },
        { ...ratio, measure: 'odds ratio' },
        { ...ratio, low: '0' },
        { ...ratio, low: '1.7' },
        { ...ratio, high: undefined },
      ],
    },
    sources,
  )
  assert.equal(rest.length, 0)
  assert.equal(p.rows.length, 2)
  assert.equal(p.scale, 'ratio')
  const { position, ticks } = axis(p)
  assert.equal(position(0.5) + position(2), 2 * position(1))
  assert.equal(ticks[1].label, '1')
})
