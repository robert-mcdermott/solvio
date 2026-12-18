import assert from 'node:assert/strict'
import test from 'node:test'

globalThis.window = { location: { search: '' } }
const { chatMarkdown } = await import('../src/api.ts')

test('transcripts distinguish support, counterevidence and missing support', () => {
  const conclusionAudit = {
    status: 'checked',
    checks: { interpretation: 'issue' },
    recovered: [],
    issues: ['Potentially contradictory evidence'],
    requests: [
      { text: 'Did mobility improve?', status: 'answered', claims: [1] },
      { text: 'What about sleep?', status: 'open', claims: [] },
    ],
    claims: [
      {
        text: 'Mobility improved.',
        supporting: [{ source: 1, passage: 1, text: 'Scores rose.' }],
        opposing: [{ source: 2, passage: 2, text: 'Scores fell.' }],
      },
      { text: 'Sleep improved.', supporting: [], opposing: [] },
    ],
  }
  const turn = {
    question: 'Did outcomes improve?', answer: 'Both outcomes improved.',
    plan: { conclusionAudit }, review: [], searches: [], sources: [],
  }
  const text = chatMarkdown('Outcomes', [turn])
  assert.ok(text.includes('Whole-answer check by the citation reviewer'))
  assert.ok(text.includes('Addressed · Did mobility improve? · Claim 1'))
  assert.ok(text.includes('Open · What about sleep?'))
  assert.ok(text.includes('Supporting [1] · Scores rose.'))
  assert.ok(text.includes('Potential contradiction [2] · Scores fell.'))
  assert.match(text, /Sleep improved\.[\s\S]*No direct support selected/)
  conclusionAudit.claims[1].focus = 'Check the timing of the sleep outcome.'
  assert.ok(chatMarkdown('Outcomes', [turn]).includes(conclusionAudit.claims[1].focus))
  delete conclusionAudit.claims
  assert.ok(chatMarkdown('Outcomes', [turn]).includes('Whole-answer check by the answer model'))
})
