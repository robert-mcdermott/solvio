import { searchResults } from '../src/resultSearch.ts'
import test from 'node:test'
import assert from 'node:assert/strict'
import { annotationSummary, groupFigure, groupSummary } from '../src/anndataChart.ts'
import { disclosure, modelSummary, selectedValue } from '../src/chatFigures.ts'
import { recallSource, savedResults } from '../src/chartRecall.ts'

const report = {
  inventory: {
    observations: 12,
    sha256: 'private',
    fields: {
      fluorescence: { units: 'AU', missing: 1 },
      week: { units: 'week', missing: 3 },
      subject_id: { missing: 0 },
    },
  },
}
const counts = (observations, distinct) => ({ observations, donor: { distinct, missing: 0 } })
const data = {
  plan: {
    mapping: {
      visit: 'week',
      measurement: 'fluorescence',
      condition: 'group',
      donor: 'subject_id',
    },
    pair: { baseline: '0', followup: '4' },
    image: 'private',
  },
  counts: counts(12, 3),
  groups: [
    {
      condition: 'A',
      visits: [
        {
          visit: '0',
          counts: counts(6, 3),
          summary: { donors: 3, statistics: { q1: 5, median: 7, q3: 8 } },
        },
        {
          visit: '4',
          counts: counts(3, 2),
          summary: { donors: 2, statistics: { q1: 7, median: 8, q3: 9 } },
        },
        { visit: null, counts: counts(3, 1), summary: { donors: 1, statistics: null } },
      ],
      change: { both_visits: 2, donors: 2, statistics: { q1: -1, median: 0, q3: 1 } },
    },
    {
      condition: 'B',
      visits: [{ visit: '0', counts: counts(0, 0), summary: { donors: 0, statistics: null } }],
      change: { both_visits: 0, donors: 0, statistics: null },
    },
  ],
}

test('keep paired units, direction and zero estimates without including source metadata', () => {
  const figure = groupFigure(data, report, 'Paired change')
  assert.equal(figure.visits, 'Week 4 minus week 0')
  assert.deepEqual(figure.rows[0], { label: 'A', total: 2, used: 2, quartiles: [-1, 0, 1] })
  const result = { ...groupSummary(figure, data, report), figure }
  assert.equal(result.chart.rows.length, 1)
  assert.equal(result.chart.rows[0].value, 0)
  assert.doesNotMatch(
    JSON.stringify(result),
    /private|subject_id|Visit 0|week 4 minus week 0 minus/,
  )
  const question = modelSummary(result, selectedValue(result.chart, figure, 0))
  assert.equal(question.figure, undefined)
  assert.match(
    question.selection.detail,
    /Week 4 minus week 0 · 2 of 2 paired donors used · median 0/,
  )
  assert.match(selectedValue(result.chart, figure, 1).detail, /no usable donors/)
  assert.match(disclosure(figure), /Small groups/)
})

test('count distinct donors and observations separately and never treat missing medians as zero', () => {
  const donors = groupFigure(data, report, 'Donors')
  const obs = groupFigure(data, report, 'Observations')
  assert.deepEqual(
    donors.rows.map((r) => r.used),
    [3, 2, 1, 0],
  )
  assert.deepEqual(
    obs.rows.map((r) => r.used),
    [6, 3, 3, 0],
  )
  assert.ok(donors.rows.every((r) => r.quartiles === null))
  const medians = groupFigure(data, report, 'Donor medians')
  const saved = groupSummary(medians, data, report)
  assert.deepEqual(
    saved.chart.rows.map((r) => r.value),
    [7, 8],
  )
  assert.match(selectedValue(saved.chart, medians, 2).detail, /estimate withheld/)
  assert.match(medians.rows[2].label, /Missing visit/)
  const withheld = groupSummary({ ...medians, rows: medians.rows.slice(2) }, data, report)
  assert.equal(withheld.chart.axis, 'Usable donor counts only')
  assert.deepEqual(
    withheld.chart.rows.map((r) => r.value),
    [1, 0],
  )
  assert.equal(annotationSummary(report).chart.rows[0].label, 'week')
})

test('recall a stored or summary-only AnnData analysis and distinguish other chart requests', () => {
  const figure = groupFigure(data, report, 'Paired change')
  const summary = groupSummary(figure, data, report)
  for (const attachment of [summary, { ...summary, figure }]) {
    const turn = { id: 'saved', plan: { savedAnalysis: true }, status: 'complete', attachment }
    if (attachment.figure) {
      const entries = savedResults([turn], undefined)
      const [match] = searchResults(entries, figure.rows[1].label)
      assert.deepEqual(match.point, selectedValue(summary.chart, figure, 1))
    }
    for (const q of [
      'Show the paired change chart again',
      'show this plot',
      'show my AnnData chart',
    ]) {
      assert.equal(recallSource([turn], undefined, q)?.kind, 'anndata')
    }
    for (const q of [
      'Show donor counts plot',
      'show the donor medians chart',
      'show observation count chart',
      'change the visit order',
      'generate R code for a chart',
    ]) {
      assert.equal(recallSource([turn], undefined, q), undefined)
    }
  }
})
