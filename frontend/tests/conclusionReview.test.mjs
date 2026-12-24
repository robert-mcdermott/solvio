import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('chat shows the checked interpretation and distinguishes preservation from correction', async () => {
  const vite = await createServer({
    configFile: false,
    define: { 'window.location.search': JSON.stringify('') },
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
  })
  try {
    const { Exchange } = await vite.ssrLoadModule('/src/Reading.tsx')
    for (const preserved of [true, false]) {
      const turn = {
        id: 'test', reasoning: 'default', status: 'complete', mode: 'research', question: 'Does it help?',
        answer: 'The estimate was lower [1].', searches: [], review: [], usage: [],
        sources: [{ kind: 'PubMed', title: 'Trial', excerpt: 'The estimate was lower.' }],
        plan: {
          multiStep: true, conclusionVersion: 2, queries: [],
          revision: { status: 'applied', preserved, priorIssues: [], recovered: [], targets: 0 },
          conclusionAudit: {status: 'checked', issues: [], checks: {}, missed: [], recovered: []},
        },
        checkedConclusion: {
          partial: false, gaps: [],
          interpretation: { text: 'Benefit remains uncertain [1].', source: 1,
            context: ['The trial enrolled adults with diabetes.'] },
          items: [{ statement: 1, source: 1, text: 'The estimate was lower.', note: '' }],
        },
      }
      const html = renderToStaticMarkup(createElement(Exchange, {turn, reportOptions: {choices: []}}))
      assert.ok(html.includes('Benefit remains uncertain.'))
      assert.match(html, /Study context.*The trial enrolled adults with diabetes\./)
      assert.ok(html.indexOf('Benefit remains uncertain.') < html.indexOf('Checked findings'))
      assert.equal(html.includes('Interpretation confirmed'), preserved)
      assert.equal(html.includes('Solvio corrected the interpretation'), !preserved)
      assert.match(html, /title="Inspect the supporting study">\[1\]<\/button>/)
    }
  } finally {
    await vite.close()
  }
})

test('copy preserves the confirmed interpretation with a single source marker', async () => {
  globalThis.window = {location: { search: '' }}
  const { checkedAnswer } = await import('../src/api.ts')
  delete globalThis.window
  const text = checkedAnswer({
    status: 'complete', plan: {conclusionVersion: 2},
    checkedConclusion: {
      interpretation: {text: 'The association does not establish causation [1].', source: 1,
        context: ['The study followed adults.']},
      items: [{text: 'The estimate was higher.', source: 1, note: ''}],
    },
    answer: 'The estimate was higher [1].',
  })
  assert.match(text, /causation\. \[1\]\nStudy context\nThe study followed adults\.\nReported findings/)
})
