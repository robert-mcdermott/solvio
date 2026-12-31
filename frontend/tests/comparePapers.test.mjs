import assert from 'node:assert/strict'
import test from 'node:test'
import {
  aboutTable,
  choices,
  emptyText,
  morePapers,
  notesOf,
  paperLabel,
  places,
  questionsIn,
  retriable,
  tableCsv,
  tallyLine,
  unread,
} from '../src/comparePapers.ts'

const source = (n, more = {}) => ({
  kind: 'PubMed', key: 'PMID ' + n, title: 'Paper ' + n, authors: 'Smith A, Jones B', publicationYear: 2020 + n,
  url: 'https://pubmed.ncbi.nlm.nih.gov/' + n, ...more,
})
const note = (id, more = {}) => ({
  id, p: id, where: 'Results', label: 'Results', kind: 'text', quote: 'quote ' + id, says: '', ...more,
})
const table = () => ({
  model: 'haiku',
  sources: [source(1, { doi: '10.1/A' }), source(2), source(3), source(4)],
  plan: {
    comparison: {
      version: 1,
      question: 'Do calls help?',
      fields: [
        { id: 'f1', name: 'People', ask: 'How many people?', by: 'you' },
        { id: 'f2', name: 'Smoke-free', ask: 'How many stopped?', by: 'model' },
      ],
      cells: {
        1: { f1: { value: '412 people', notes: [1] }, f2: { value: '=31%, "all"', notes: [2, 3] } },
        2: { f1: { state: 'absent' }, f2: { state: 'unchecked' } },
        3: { f1: { state: 'absent' } },
      },
      checked: { '1:f2': '2026-12-31T08:00:00Z' },
    },
    reading: {
      papers: [
        { source: 1, state: 'whole', notes: [note(1), note(2, { where: 'Table 2', label: 'Table 2' }), note(3)] },
        { source: 2, state: 'whole', notes: [] },
        { source: 3, state: 'abstract', why: 'failed' },
        { source: 4, state: 'out', why: 'none' },
      ],
    },
  },
})

test('The papers to compare come from finished answers, once each and the open answer first', () => {
  const turns = [
    { id: 'a', status: 'complete', plan: {}, sources: [source(1), source(2)] },
    { id: 'b', status: 'complete', plan: {}, sources: [source(2), { ...source(3), kind: 'UniProt' }, source(4)] },
    { id: 'c', status: 'running', plan: {}, sources: [source(5)] },
  ]
  assert.deepEqual(choices(turns, 'b').map((c) => [c.key, c.pick, c.group]), [
    ['pmid 2', { turn: 'b', source: 1 }, 'Papers of this answer'],
    ['pmid 4', { turn: 'b', source: 3 }, 'Papers of this answer'],
    ['pmid 1', { turn: 'a', source: 1 }, 'Other papers in this chat'],
  ])
  assert.equal(choices(turns, 'b')[0].detail, 'Smith A, 2022')
})

test('PDFs are chosen from the table that can open them, also if two have the same name', () => {
  const pdf = (more) => source(1, { kind: 'File', key: 'manuscript.pdf', title: 'Draft', ...more })
  const turns = [
    {
      id: 'table', status: 'complete', sources: [pdf(), pdf(), pdf({ doi: '10.1/A' })],
      plan: { pdfs: [{ source: 1, version: 'v1' }, { source: 2, version: 'v2' }, { source: 3, version: 'v3' }] },
    },
    { id: 'follow-up', status: 'complete', sources: [pdf(), pdf()], plan: { tableOf: 'table' } },
  ]
  assert.deepEqual(choices(turns).map((c) => [c.key, c.pick]), [
    ['v1', { turn: 'table', source: 1 }],
    ['v2', { turn: 'table', source: 2 }],
    ['10.1/a', { turn: 'table', source: 3 }],
  ])
})

test('An empty cell says why it is empty', () => {
  const { papers } = table().plan.reading
  assert.equal(emptyText(papers[1], { state: 'absent' }, false), 'Not in the paper')
  assert.equal(emptyText(papers[1], { state: 'unchecked' }, false), 'Couldn’t be matched with the paper')
  assert.equal(emptyText(papers[2], { state: 'absent' }, false), 'Only the abstract was read')
  assert.equal(emptyText({ source: 5, state: 'part' }, { state: 'absent' }, false), 'Not in the parts that were read')
  assert.match(emptyText({ source: 5, state: 'whole', blank: [3] }, { state: 'absent' }, false), /no readable text/)
  assert.equal(emptyText(papers[3], undefined, true), 'No text or abstract')
  // Still to come while the table is made, and left open if it stopped.
  assert.equal(emptyText(papers[1], undefined, true), '')
  assert.equal(emptyText(papers[1], undefined, false), 'Not read yet')
})

test('A value leads to its passages', () => {
  const { comparison, reading } = table().plan
  const notes = notesOf(reading.papers[0], comparison.cells[1].f2)
  assert.deepEqual(notes.map((n) => n.id), [2, 3])
  assert.equal(places(notes), 'Table 2, Results')
  assert.deepEqual(notesOf(reading.papers[1], comparison.cells[2].f1), [])
})

test('The table says what is left to read and what can be tried again', () => {
  const turn = table()
  assert.deepEqual(unread(turn).map((p) => p.source), [3])
  assert.deepEqual(retriable(turn).map((p) => p.source), [3])
  assert.equal(paperLabel({ source: 1, state: 'waiting' }, true), 'Waiting')
  assert.equal(paperLabel({ source: 1, state: 'waiting' }, false), 'Not read yet')
  assert.equal(paperLabel({ source: 1, state: 'whole', version: 'v' }, false), 'Your PDF')
  assert.match(tallyLine(turn), /^1 of 2 values checked by you\. haiku found the values, and each quote matches its paper\.$/)
})

test('A value from rows that were hard to tell apart does not count as a match', () => {
  const turn = table()
  turn.plan.reading.papers[0].notes[1].check = true
  assert.match(tallyLine(turn), / found the values\. The quote of 1 matches its paper\. Check 1 on the page\.$/)
  assert.match(tableCsv(turn), /Table 2 \(check on the page\); Results/)
  delete turn.plan.comparison.cells[1].f1
  assert.match(tallyLine(turn), / found the value\. Check it on the page\.$/)
})

test('The CSV file keeps the passage of every value and is safe to open', () => {
  const [header, first, second] = tableCsv(table()).split('\r\n')
  assert.match(header.replaceAll('"', ''), /^Paper,Title,Authors,Year,DOI,Link,Read,How many people\?,How many stopped\?,Passage: People/)
  assert.match(first, /412 people/)
  // A value that starts like a formula stays text.
  assert.doesNotMatch(first, /,"?=31%/)
  assert.match(first, /quote 2 … quote 3/)
  assert.match(first, /2026-12-31/)
  assert.match(second, /\(Not in the paper\)/)
})

test('Each line is a question for every paper', () => {
  assert.deepEqual(questionsIn('- Who took part?\n\n2. How long?\nwho took part?\n  '), ['Who took part?', 'How long?'])
})

test('A question after a table stays with its papers', () => {
  for (const text of [
    'What did they find?',
    'Which trials checked abstinence with a test?',
    'How does paper 3 differ from the others?',
    'Is the effect larger in women?',
  ])
    assert.equal(aboutTable(text, false), true, text)
  // Words that usually start a search still mean the table if they point at it.
  assert.equal(aboutTable('Which of these studies was the largest?', true), true)
  for (const text of [
    'Find trials in teenagers',
    'Are there newer studies?',
    'Search PubMed for varenicline',
    'What do other trials say?',
    '/table',
  ])
    assert.equal(aboutTable(text, false), false, text)
  assert.equal(aboutTable('Does varenicline cause bad dreams?', true), false)
})

test('Reading can go on with the next papers of the same search', () => {
  const row = (n, more = {}) => ({ pmid: String(n), title: 'T', match: 'both', ...more })
  const turn = {
    mode: 'research',
    sources: [source(1), source(2)],
    searches: [{ service: 'NCBI', topicScreen: [row(1), row(2), row(3), row(4), row(5, { match: 'partial' }), row(6, { flagged: true })] }],
    plan: { reading: { papers: [{ source: 1, state: 'whole' }, { source: 2, state: 'abstract', why: 'limit' }] } },
  }
  assert.equal(morePapers(turn, 6), 3)
  assert.equal(morePapers(turn, 2), 2)
  assert.equal(morePapers({ ...turn, mode: 'chat' }, 6), 0)
  assert.equal(morePapers({ ...turn, plan: { ...turn.plan, task: { root: 'x' } } }, 6), 0)
  assert.equal(morePapers({ ...turn, plan: {} }, 6), 0)
  // One answer holds twenty papers at most.
  const full = Array.from({ length: 20 }, (_, i) => source(i + 1))
  assert.equal(morePapers({ ...turn, sources: full }, 6), 0)
})
