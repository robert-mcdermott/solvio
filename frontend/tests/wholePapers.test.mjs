import assert from 'node:assert/strict'
import test from 'node:test'
import { linkCitations } from '../src/citations.ts'
import {
  blankPages,
  byline,
  citedNotes,
  headLine,
  highlights,
  noteAt,
  pageMarks,
  passageExport,
  passageLines,
  progressLine,
  quotesLine,
  readingSummary,
  usedNotes,
  readPaper,
  shortLabel,
  stateLabel,
  textsOf,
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
  assert.match(passageExport(turn).join('\n'), /### Cited passages\nNoted by Haiku\. Papers: 1 read whole.*\.\n> \[1\]/)
  assert.deepEqual(passageExport({ model: 'Haiku', plan: {} }), [])
})

const own = {
  step: 9,
  papers: [
    { source: 1, state: 'whole', version: 'v1', file: 'main.pdf', notes: [note(1), note(2, { check: true }), note(3)] },
    { source: 2, state: 'out', version: 'v2', file: 'scan.pdf', why: 'scan' },
    { source: 3, state: 'abstract', why: 'closed' },
  ],
  cites: { 1: [1, 2, 2] },
}

test('a PDF of the researcher says so', () => {
  assert.equal(stateLabel(own.papers[0]), 'Your PDF, whole')
  assert.equal(stateLabel({ ...own.papers[0], state: 'part' }), 'Your PDF, in part')
  assert.equal(stateLabel(own.papers[1]), 'Left out')
  assert.equal(stateLabel(own.papers[2]), 'Only the abstract')
  assert.equal(stateLabel({ source: 4, state: 'whole' }), 'Read whole')
  assert.equal(readingSummary(own), '1 read whole, 1 abstract, 1 left out')
  assert.equal(progressLine(own.papers[1]), 'The PDF has no readable text. Left out')
})

test('pages without text are named', () => {
  const paper = (blank, state = 'whole') => blankPages({ ...own.papers[0], state, blank })
  assert.equal(paper(undefined), '')
  assert.equal(paper([4]), 'No readable text on page 4.')
  assert.equal(paper([4, 5]), 'No readable text on pages 4 and 5.')
  assert.equal(paper([1, 2, 3, 4, 5, 6, 7, 9]), 'No readable text on pages 1, 2, 3, 4, 5, 6 and 2 more.')
  assert.equal(paper([4], 'out'), '')
})

test('rows that are hard to tell apart are not counted as matches', () => {
  assert.equal(quotesLine({ plan: { reading: own } }),
    '1 cited passage matches its paper, 1 table row to check on the page')
  assert.equal(quotesLine({ plan: { reading: { ...own, cites: { 1: [2] } } } }), '1 table row to check on the page')
  assert.equal(quotesLine({ plan: { reading: { ...own, cites: { 1: [1, 3, 2] } } } }),
    '2 cited passages match their papers, 1 table row to check on the page')
})

test('cited passages are marked on their pages', () => {
  const places = { 1: [[1, 10, 20, 90, 30], [2, 10, 5, 60, 15]], 3: [[4, 0, 0, 5, 5]] }
  const notes = [note(1), note(1, { id: 9 }), note(3), note(7)]
  const marks = pageMarks(places, notes, notes[2])
  assert.deepEqual(marks.map((m) => [m.page, m.now]), [[1, false], [2, false], [4, true]])
  assert.deepEqual(marks[0], { page: 1, left: 10, top: 20, right: 90, bottom: 30, now: false })
  assert.deepEqual(pageMarks(undefined, notes), [])
})

test('a table cites the passages of its cells', () => {
  const notes = [1, 2, 3].map((id) => ({ id, where: 'Results', quote: 'quote ' + id }))
  const turn = {
    plan: {
      reading: { papers: [{ source: 1, state: 'whole', notes }, { source: 2, state: 'abstract' }] },
      comparison: {
        fields: [{ id: 'f1' }, { id: 'f2' }, { id: 'f3' }],
        cells: { 1: { f1: { value: '412', notes: [3, 1] }, f2: { state: 'absent' }, f3: { value: '9', notes: [1] } } },
      },
    },
  }
  assert.deepEqual(usedNotes(turn, 1).map((u) => u.note.id), [3, 1])
  assert.deepEqual(usedNotes(turn, 2), [])
  assert.deepEqual(passageLines(turn), ['[1] Results · “quote 3”', '[1] Results · “quote 1”'])
})

test('a row of column names reads as the note quotes it', () => {
  assert.equal(headLine([{ t: 'Visit' }, { t: 'Calls\n(n = 38)', c: 2 }]), 'Visit | Calls / (n = 38)')
})

test('the text of a paper has its tables too', () => {
  const blocks = [
    { k: 'p', t: 'Deposited in GSE994.' },
    { k: 't', caption: 'Studies', head: [[{ t: 'Number' }]], rows: [{ c: [{ t: 'GSE7895' }] }], notes: [{ n: 1, t: 'From GEO' }] },
  ]
  assert.deepEqual(textsOf(blocks), ['Deposited in GSE994.', 'Studies', 'Number', 'GSE7895', 'From GEO'])
})
