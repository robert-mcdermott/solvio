import assert from 'node:assert/strict'
import test from 'node:test'
import { linkCitations } from '../src/citations.ts'
import {
  byline,
  citedNotes,
  highlights,
  noteAt,
  passageExport,
  passageLines,
  progressLine,
  quotesLine,
  readingSummary,
  readPaper,
  shortLabel,
} from '../src/wholePapers.ts'

const note = (id, more = {}) => ({
  id, p: id, where: 'Results', label: 'Results', kind: 'text', quote: 'quote ' + id, says: '', ...more,
})
const reading = {
  step: 9,
  papers: [
    { source: 1, state: 'whole', notes: [note(1), note(2, {
      kind: 'row', where: 'Table 2', label: 'Table 2', quote: '6 | 31%', text: 'Table 2. Visit: 6; Calls: 31%',
    })] },
    { source: 2, state: 'abstract', why: 'closed' },
    { source: 3, state: 'part', parts: ['Results'], notes: [note(1)] },
  ],
  cites: { 1: [2, null, 1, 2], 3: [1] },
}
const turn = { model: 'Haiku', plan: { reading } }

test('each citation leads to its own passage', () => {
  const answer = 'A [1], B [1] and `x[1]`.\n```\ny[1]\n```\nC [3] [2](x).'
  assert.equal(
    linkCitations(answer, true),
    'A [1](#record-1-1), B [1](#record-1-2) and `x[1]`.\n```\ny[1]\n```\nC [3](#record-3-1) [2](x).',
  )
  // Answers without whole papers keep their links.
  assert.match(linkCitations(answer), /A \[1\]\(#record-1\), B \[1\]\(#record-1\)/)
  // Citations in code are counted, because the server counts them.
  assert.match(linkCitations('`[1]` then [1]', true), /then \[1\]\(#record-1-2\)/)
  assert.match(linkCitations('~~~\n[1] [1]\n~~~\n[1]', true), /\[1\]\(#record-1-3\)$/)
  assert.equal(noteAt(reading, 1, 1).label, 'Table 2')
  assert.equal(noteAt(reading, 1, 2), undefined)
  assert.equal(noteAt(reading, 1, 9), undefined)
  assert.equal(noteAt(reading, 2, 1), undefined)
  assert.equal(noteAt(undefined, 1, 1), undefined)
})

test('a passage that is cited twice counts once', () => {
  assert.deepEqual(citedNotes(reading, 1).map(({ note, at }) => [note.id, at]), [[2, 1], [1, 3]])
  assert.deepEqual(citedNotes(reading, 2), [])
  assert.equal(quotesLine(turn), 'All 3 cited passages match their papers')
  assert.equal(quotesLine({ plan: {} }), '')
  assert.equal(quotesLine({ plan: { reading: { ...reading, cites: { 3: [1] } } } }),
    'The cited passage matches its paper')
})

test('states and reasons in words', () => {
  assert.equal(readingSummary(reading), '1 read whole, 1 read in part, 1 abstract')
  assert.equal(readPaper(turn, 2), undefined)
  assert.equal(readPaper(turn, 3).state, 'part')
  assert.equal(progressLine({ source: 1, state: 'reading', passages: 1204, tables: 1 }),
    'Reading 1,204 passages and 1 table')
  assert.equal(progressLine({ source: 1, state: 'whole', found: 1 }), '1 passage noted for the answer')
  assert.equal(progressLine(reading.papers[1]), 'The text isn’t open. Using the abstract')
})

test('labels fit a citation', () => {
  assert.equal(shortLabel('Table 2'), 'Table 2')
  assert.equal(shortLabel('3.1 Results.'), 'Results')
  assert.equal(shortLabel('IV. RESULTS AND DISCUSSION'), 'Results and discussion')
  assert.equal(shortLabel('DNA extraction'), 'DNA extraction')
  assert.equal(shortLabel('PCR'), 'PCR')
  assert.equal(shortLabel('TABLE 3'), 'Table 3')
  assert.equal(shortLabel('Participants and recruitment in clinics'), 'Participants and…')
  assert.equal(shortLabel('Supplementarymethodsandmaterials').length, 24)
  assert.equal(byline({ authors: 'Rivera A, Chen B, Patel C.', publicationYear: 2023 }), 'Rivera A and others, 2023')
  assert.equal(byline({ authors: 'Rivera A, Chen B.' }), 'Rivera A and Chen B')
})

test('quotes are marked where they stand', () => {
  const first = note(1, { quote: '64 of 206' })
  const second = note(2, { quote: '206 people' })
  const parts = highlights('Then 64 of 206 people quit.', [first, second], second)
  assert.deepEqual(parts.map((p) => [p.text, p.mark, p.now]), [
    ['Then ', false, false],
    ['64 of ', true, false],
    ['206', true, true],
    [' people', true, true],
    [' quit.', false, false],
  ])
  assert.equal(highlights('Other words', [first]).some((p) => p.mark), false)
})

test('copies and exports name each cited passage', () => {
  assert.deepEqual(passageLines(turn), [
    '[1] Table 2 · “Table 2. Visit: 6; Calls: 31%”',
    '[1] Results · “quote 1”',
    '[3] Results · “quote 1”',
  ])
  assert.match(passageExport(turn).join('\n'), /### Cited passages\nFrom papers that Haiku read whole\.\n> \[1\]/)
  assert.deepEqual(passageExport({ model: 'Haiku', plan: {} }), [])
})
