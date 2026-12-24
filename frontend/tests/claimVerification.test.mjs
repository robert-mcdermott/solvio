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

test('transcript keeps publication links and restricted results tied to local records', () => {
  const studyFindings = {
    reportLinks: [
      { kind: 'update', sources: [2, 1] },
      { kind: 'registration', sources: [3, 4], registration: 'NCT12345678' },
    ],
    papers: [{
      source: 1, results: ['Full result.', 'Subset result.'],
      scopeLabels: ['', 'Check subgroup or restricted analysis'],
    }],
  }
  const text = chatMarkdown('Review', [{
    question: 'Compare the reviews', answer: '', plan: { studyFindings },
    review: [], searches: [], sources: [],
  }])
  assert.match(text, /PubMed update · \[2\] → \[1\] · Earlier findings withheld/)
  assert.match(text, /Shared registration NCT12345678 · \[3\], \[4\]/)
  assert.match(text, /Result · Full result\./)
  assert.match(text, /Result · Check subgroup or restricted analysis · Subset result\./)
})

test('transcript keeps historical excerpts distinct from verified findings', async () => {
  const { decisionLabel } = await import('../src/api.ts')
  assert.match(decisionLabel({ action: 'search', option: 2, emptyRetry: true }), /no matches/)
  const text = chatMarkdown('History', [{
    question: 'Compare editions', answer: 'Earlier result withheld.', review: [], searches: [], sources: [],
    plan: {
      comparisonScope: { priorEditions: [{ earlier: '21', current: '22' }] },
      editionHistory: [{ sources: [2, 1], excerpts: ['Old estimate.', 'New estimate.'] }],
    },
  }])
  assert.ok(text.includes('PMID 21 updated by PMID 22'))
  assert.ok(text.includes('excluded from synthesis'))
  assert.ok(text.includes('Historical [2] · Old estimate.'))
  assert.ok(text.includes('Update [1] · New estimate.'))
})

test('checked findings lead the transcript and keep unsupported text in the draft', () => {
  const turn = {
    question: 'What changed?', answer: 'Both outcomes improved.',
    plan: { conclusionVersion: 2 }, review: [], searches: [], sources: [],
    checkedConclusion: {
      partial: true, gaps: ['What about sleep?'],
      items: [{ text: 'Mobility improved.', source: 1, note: 'Check timing.' }],
      limitation: 'Different measures.',
    },
  }
  const text = chatMarkdown('Findings', [turn])
  assert.match(text, /Mobility improved\. \[1\] Check timing\.[\s\S]*Different measures\.[\s\S]*unresolved\.[\s\S]*Full answer for review\nBoth outcomes improved\./)
  turn.checkedConclusion.interpretation = { source: 1, text: 'Direction uncertain.' }
  assert.match(chatMarkdown('Findings', [turn]), /Statistical interpretation\nDirection uncertain\. \[1\]\nReported findings\n- Mobility/)
  delete turn.checkedConclusion
  assert.match(chatMarkdown('Findings', [turn]), /No conclusion passed the direct evidence checks/)
})
