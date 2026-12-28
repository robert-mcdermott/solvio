import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const text = (html) => html.replace(/<[^>]+>/g, '').replace(/\s+/g, ' ')

test('answers, methods and reports name the model that wrote them', async () => {
  const vite = await createServer({
    configFile: false,
    define: { 'window.location.search': JSON.stringify('') },
    server: { middlewareMode: true, watch: null, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
  })
  try {
    const { CodeResult } = await vite.ssrLoadModule('/src/CodeResult.tsx')
    const { MethodSaved } = await vite.ssrLoadModule('/src/MethodSaved.tsx')
    const { ReportView } = await vite.ssrLoadModule('/src/ResearchTask.tsx')
    const result = { method: '', assumptions: [], rows: [], estimates: [], requirements: [] }
    const plan = { files: [], attempts: [], label: 'Generated code', prose: 'Done.', result }
    const turn = { id: 'a', status: 'complete', question: 'Why?', model: 'model-a', plan: {} }
    const show = (view, props) => text(renderToStaticMarkup(createElement(view, props)))
    assert.match(
      show(CodeResult, { turn, plan, progress: '' }),
      /model-a wrote this program for your question\. No person has reviewed it\./,
    )
    const method = { id: 'm', name: 'Two arms', version: 2, label: '' }
    const saved = (writer) =>
      show(CodeResult, { turn, plan: { ...plan, method: { ...method, writer } }, progress: '' })
    assert.match(
      saved('model-c'),
      /Two arms, version 2\. model-c wrote its program\. No model was used for this answer\./,
    )
    // Older results don't say who wrote the method, so nobody is named.
    assert.match(saved(undefined), /Two arms, version 2\. No model was used for this answer\./)
    assert.ok(!saved(undefined).includes('model-a'))
    const kept = { ...plan, saved: 'm', writer: 'model-c', label: 'Method saved' }
    assert.match(
      show(MethodSaved, { turn: { ...turn, plan: { generated: kept } }, plan: kept, progress: '' }),
      /model-c wrote this program\. It found the known answer/,
    )
    const report = { answer: 'B did better.', findings: [], unsettled: [], next: [], tests: 0, removed: 0 }
    const written = (planner) =>
      show(ReportView, { turn, report, planner, progress: '', jump: () => {} })
    assert.match(written('model-a'), /model-a planned the steps and wrote this summary\./)
    assert.match(written('model-b'), /model-b planned the steps and model-a wrote this summary\./)
  } finally {
    await vite.close()
  }
})
