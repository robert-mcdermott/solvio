import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const text = (html) => html.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ')

test('a reproduced result shows what is the same and links both ways', async () => {
  const vite = await createServer({
    configFile: false,
    define: { 'window.location.search': JSON.stringify('') },
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
  })
  try {
    const { CodeResult } = await vite.ssrLoadModule('/src/CodeResult.tsx')
    const { Reproduced } = await vite.ssrLoadModule('/src/Reproduced.tsx')
    const render = (view, props) =>
      renderToStaticMarkup(createElement(view, { progress: '', jump: () => {}, ...props }))
    const plan = {
      kind: 'reproduce', of: 'a', question: 'Does change differ by arm?', label: 'Reproduced',
      passed: true, files: [], attempts: ['r'], outputs: [],
      checks: [
        { name: 'Estimates', problems: [], note: '1 compared.' },
        { name: 'Figures', problems: [], note: 'Compare by eye.', skipped: true },
      ],
      compared: [{ name: 'Mean', first: '3', second: '3' }],
    }
    const turn = { id: 'b', status: 'complete', question: 'Reproduce this result', created: '2026-12-28T10:00:00Z', plan: { generated: plan } }
    const seen = text(render(Reproduced, { turn, plan }))
    assert.match(seen, /Reproduced Solvio ran the saved program again on the same files\. No model was used\. Show the original/)
    assert.match(seen, /Estimates · Same1 compared\./)
    assert.match(seen, /Figures · Not comparedCompare by eye\./)
    const failed = { ...plan, label: 'Not reproduced', passed: false, checks: [{ name: 'Estimates', problems: ['Mean: 3 before, 4 now.'] }] }
    const html = render(Reproduced, { turn, plan: failed })
    assert.match(html, /data-passed="false"/)
    assert.match(text(html), /Estimates · DiffersMean: 3 before, 4 now\./)

    const result = { method: '', assumptions: [], rows: [], estimates: [], requirements: [] }
    const first = { id: 'a', status: 'complete', question: 'Why?', model: 'model-a', plan: {} }
    const answer = { files: [], attempts: [], label: 'Generated code', prose: 'Done.', result }
    const shown = (props) => text(render(CodeResult, { turn: first, plan: answer, ...props }))
    assert.match(shown({ reproduce: () => {}, repeats: [turn] }), /Reproduced on .*Show the comparison.* Reproduce/)
    // A run that is still going, or one that failed, says nothing about the answer yet.
    assert.doesNotMatch(shown({ repeats: [{ ...turn, status: 'running' }] }), /Reproduced|Reproduce\b/)
  } finally {
    await vite.close()
  }
})
