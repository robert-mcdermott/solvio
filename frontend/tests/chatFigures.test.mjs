import { searchResults } from '../src/resultSearch.ts'
import { savedResults } from '../src/chartRecall.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable, sampleTable } from '../src/dataset.ts'
import { correlate } from '../src/correlation.ts'
import { initialExpression, analyzeExpression, expressionExample } from '../src/expression.ts'
import { initialSurvival, survivalExample, survivalReport } from '../src/survival.ts'
import { initialPlan, reviewStudies, exampleStudies, reportFor } from '../src/forest.ts'
import {
  expressionSummary,
  tableSummary,
  forestSummary,
  survivalSummary,
} from '../src/resultSummary.ts'
import {
  volcanoData,
  forestData,
  survivalData,
  scatterData,
  modelSummary,
  selectedValue,
  followupTimes,
  initialIndex,
  fitsChat,
} from '../src/chatFigures.ts'
const table = (text) => ({
  ...parseTable(text, ','),
  name: 'file-not-shared.csv',
  sha256: 'private-hash',
})
function checkProjection(s, fig, index, forbidden) {
  const raw = JSON.stringify(fig)
  assert.ok(fitsChat(fig))
  assert.doesNotMatch(raw, /private-hash|file-not-shared/)
  assert.doesNotMatch(raw, forbidden)
  const choice = selectedValue(s.chart, JSON.parse(raw), index)
  const entries = savedResults(
    [
      {
        id: 'test',
        status: 'complete',
        plan: { savedAnalysis: true },
        attachment: { ...s, figure: fig },
      },
    ],
    undefined,
  )
  const found = searchResults(entries, choice.label)
  assert.deepEqual(found[0].point, choice)
  assert.equal(searchResults(entries, 'participant-secret').length, 0)
  const summary = modelSummary({ ...s, figure: fig }, choice)
  assert.deepEqual(summary, { ...s, selection: choice })
  assert.equal('figure' in summary, false)
  assert.deepEqual(JSON.parse(JSON.stringify(modelSummary({ ...s, figure: fig }))), s)
  return choice
}
test('volcano retains tested genes and focus without individual profiles or rejected rows', () => {
  const t = table(expressionExample)
  const r = analyzeExpression(t, initialExpression(t))
  const filters = { alpha: 0.05, minimum: 1 }
  const focus = r.genes[12]
  const fig = volcanoData(r, filters, focus)
  const s = expressionSummary(r, filters, focus)
  assert.equal(initialIndex(fig), 12)
  assert.equal(fig.genes.length, 600)
  const choice = checkProjection(
    s,
    fig,
    fig.genes.findIndex((g) => g.name === 'ESR1'),
    /means|reference|comparison|sample|row/,
  )
  assert.equal(choice.label, 'ESR1')
  assert.match(choice.detail, /BH adjusted p/)
  assert.equal(fitsChat({ ...fig, genes: Array(2001).fill(fig.genes[0]) }), false)
  assert.equal(
    fitsChat({ ...fig, genes: Array(1800).fill({ ...fig.genes[0], name: '長'.repeat(100) }) }),
    false,
  )
})
test('survival selection includes the original time and distinguishes censoring from events', () => {
  const t = table(survivalExample)
  const r = survivalReport(t, initialSurvival(t))
  const fig = survivalData(r, 12)
  const choice = checkProjection(
    survivalSummary(r, 12),
    fig,
    initialIndex(fig),
    /participantId|observations|columns/,
  )
  assert.equal(followupTimes(fig)[initialIndex(fig)], 12)
  assert.match(choice.detail, /at risk 9, events 1, censored 0/)
  assert.match(choice.detail, /at risk 12, events 0, censored 1/)
})
test('forest selection excludes omitted and invalid estimates and unneeded source fields', () => {
  const t = table(exampleStudies)
  const r = reportFor(reviewStudies(t, initialPlan(t, true), true), [1])
  const fig = forestData(r)
  assert.equal(fig.total, 7)
  assert.equal(fig.studies.length, 5)
  const choice = checkProjection(
    forestSummary(r),
    fig,
    fig.studies.findIndex((s) => s.study === 'Cedar 2022'),
    /source|Fictional report|issue|columns/,
  )
  assert.match(choice.detail, /1.08.*95% CI/)
})
test('scatter carries only paired values with axes and retains no original row numbers', () => {
  const t = table(sampleTable)
  t.rows[0][0] = 'participant-secret'
  const r = correlate(t, 1, 2, 'common', '', 'points')
  const fig = scatterData(r)
  assert.equal(fig.pairs.length, 13)
  const choice = checkProjection(
    tableSummary(r, true),
    fig,
    0,
    /participant-secret|row|excluded|North/,
  )
  assert.match(choice.detail, /62.*46/)
  assert.equal(fitsChat({ ...fig, pairs: Array(3001).fill([1, 2]) }), false)
  assert.equal(selectedValue(tableSummary(r, true).chart, undefined, 0).label, 'Pearson r')
})
