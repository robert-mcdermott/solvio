import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { parseTable, sampleTable } from '../src/dataset.ts'
import { compare } from '../src/comparison.ts'
import { correlate } from '../src/correlation.ts'
import { cohortExample, cohortReview, exampleCohortPlan } from '../src/cohort.ts'
import { initialExpression, analyzeExpression, expressionExample } from '../src/expression.ts'
import { initialSurvival, survivalExample, survivalReport } from '../src/survival.ts'
import { initialPlan, reviewStudies, exampleStudies, reportFor } from '../src/forest.ts'
import { tableFigure, volcanoData, forestData, survivalData, scatterData } from '../src/chatFigures.ts'

const table = (text) => ({
  ...parseTable(text, ','),
  name: 'private-file.csv',
  sha256: 'private-hash',
})

test('each report figure renders offline from the saved snapshot alone', async () => {
  // Load TSX without starting a listener or the browser Python plugin.
  const vite = await createServer({
    configFile: false,
    define: { 'window.location.search': JSON.stringify('') },
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
  })
  try {
    const { ReportFigure } = await vite.ssrLoadModule('/src/ReportFigure.tsx')
    const de = table(expressionExample)
    const expression = analyzeExpression(de, initialExpression(de))
    const study = table(exampleStudies)
    const events = table(survivalExample)
    const interval = {
      kind: 'bootstrap', statistic: 'Mean paired change', measure: 'After − before',
      unit: 'm', seed: 42, included: 32, excluded: 1, engine: 'podman', missing: 'common',
      estimate: 1, interval95: [0.99999999, 1.00000001],
    }
    const figures = [
      interval,
      { ...interval, interval95: null },
      volcanoData(expression, { alpha: 0.05, minimum: 1 }, expression.genes[12]),
      forestData(reportFor(reviewStudies(study, initialPlan(study, true), true), [1])),
      survivalData(survivalReport(events, initialSurvival(events)), 12),
      scatterData(correlate(table(sampleTable), 1, 2, 'common', '', 'points')),
      tableFigure(compare(table(sampleTable), 1, 3, 'common', 'points')),
      cohortReview(table(cohortExample), exampleCohortPlan),
      {
        kind: 'anndata',
        axis: 'Score',
        metric: 'Donor medians',
        visits: null,
        rows: [
          { label: 'A', used: 3, total: 4, quartiles: [-2, 0, 2] },
          { label: 'B', used: 1, total: 3, quartiles: null },
        ],
      },
      {
        kind: 'followup',
        baseline: 'Distance',
        followup: 'Week 8',
        missingRule: 'common',
        groups: [
          { count: 4, observed: 4, statistics: { min: 1, q1: 2, median: 3, q3: 4, max: 5 } },
          { count: 2, observed: 0, statistics: null },
        ],
      },
    ]
    for (const figure of figures) {
      const html = renderToStaticMarkup(createElement(ReportFigure, { figure, synthetic: true }))
      assert.match(html, /<svg/, figure.kind)
      assert.doesNotMatch(
        html,
        /<(?:script|button|input|select)|private-file|private-hash|NaN|Infinity|undefined/,
        figure.kind,
      )
      if (figure.kind === 'bootstrap') {
        assert.match(html, /32 complete · 1 excluded/)
        if (figure.interval95) assert.match(html, />0.99999999 to 1.00000001<\/text>/)
        else assert.match(html, /Interval collapsed · estimate only/)
      }
      if (figure.kind === 'anndata') assert.match(html, /Unavailable/)
      if (figure.kind === 'cohort') assert.match(html, /Week 12/)
    }
  } finally {
    await vite.close()
  }
})
