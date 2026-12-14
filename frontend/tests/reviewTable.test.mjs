import test from 'node:test'
import assert from 'node:assert/strict'
import {
  fieldCoverage,
  methodQuestions,
  screeningProgress,
  screeningCsv,
  screeningMarkdown,
  reviewCsv,
  pairCsv,
  studyPairs,
  studyMarkdown,
  passage,
} from '../src/reviewTable.ts'
globalThis.window = { location: { search: '' } }
const { investigationType } = await import('../src/api.ts')
delete globalThis.window

const row = {
  source: 2,
  fields: {
    design: null,
    population: null,
    size: 1,
    methods: null,
    outcomes: 3,
    limitations: null,
  },
  quotes: { 1: 'Of 120 enrolled, 96 contributed paired data.', 3: '-4 points at week 8.' },
}
const table = { version: 1, rows: [row], skipped: [{ source: 1, reason: 'Publication alert' }] }
const sources = [
  { title: '=A2', publicationAlerts: [{ kind: 'correction' }] },
  { title: 'Fictional cohort', key: 'demo' },
]

test('study review preserves citation gaps and separates unselected fields from exclusions', () => {
  assert.equal(investigationType({ studyReview: true }), 'study')
  assert.equal(passage(row, 'size'), row.quotes[1])
  assert.equal(passage(row, 'limitations'), undefined)
  const text = studyMarkdown(table)
  assert.match(text, /Record \[2\]/)
  assert.match(text, /Outcomes — §3 -4 points/)
  assert.match(text, /Limitations — No passage selected/)
  assert.match(text, /\[1\] Publication alert/)
  assert.equal(studyMarkdown(undefined), '')
})
test('investigation exports preserve original record numbers and escape spreadsheet formulas', () => {
  const csv = reviewCsv(table, sources)
  assert.equal(csv.trim().split('\r\n').length, 8)
  assert.match(csv, /"2","demo","Fictional cohort"/)
  assert.match(csv, /"Proposed","Outcomes","3","'-4 points at week 8\."/)
  assert.match(csv, /"'=A2"/)
  assert.match(csv, /"Correction published","Publication alert"/)
})

test('screening preserves the original numbers, excluded reasons and private criteria in exports', () => {
  assert.equal(investigationType({ studyReview: true, screenStudies: true }), 'screen')
  const screen = {
    eligible: [2, 3],
    blocked: { 1: 'Publication alert' },
    limit: 1,
    criteria: '=private',
    choices: { 2: 'Include', 3: 'Outcome' },
  }
  assert.equal(screeningProgress(screen, { 2: 'Include' }).ready, false)
  assert.equal(screeningProgress(screen, { 2: 'Include', 3: 'Include' }).ready, false)
  assert.deepEqual(screeningProgress(screen, screen.choices), {
    included: 1,
    remaining: 0,
    ready: true,
  })
  const csv = screeningCsv(screen, [...sources, { title: 'Survey completion' }])
  assert.match(csv, /"Ineligible","Publication alert","'=private"/)
  assert.match(csv, /"Excluded","Outcome"/)
  assert.match(screeningMarkdown(screen), /\[2\] Included\n- \[3\] Excluded · Outcome/)
  assert.equal(screeningMarkdown({ ...screen, choices: undefined }), '')
})

test('outcome coverage and exports separate observed results from plans and missing counts', () => {
  const outcomes = {
    version: 1,
    template: 'outcomes',
    rows: [
      {
        source: 1,
        fields: { enrolled: 1, analyzed: 2, outcomes: 3 },
        quotes: { 1: '120 enrolled.', 2: '96 people contributed.', 3: '-4 points at week 8.' },
      },
      {
        source: 2,
        fields: { planned: 1, outcomes: null },
        quotes: { 1: 'The planned endpoint is fatigue.' },
      },
    ],
    skipped: [],
  }
  const fields = fieldCoverage(outcomes)
  assert.equal(fields.length, 8)
  assert.equal(fields.find((f) => f.key === 'analyzed').count, 1)
  assert.equal(fields.find((f) => f.key === 'missing').count, 0)
  const csv = reviewCsv(outcomes, sources)
  assert.equal(csv.trim().split('\r\n').length, 17)
  assert.match(csv, /"Analyzed","2","96 people contributed.","Outcomes & follow-up"/)
  assert.match(csv, /"No passage selected","Observed result","","","Outcomes & follow-up"/)
  assert.match(csv, /"Observed result","3","'-4 points at week 8\."/)
  const text = studyMarkdown(outcomes)
  assert.match(text, /Planned endpoint — §1 The planned endpoint is fatigue\./)
  assert.match(text, /Observed result — No passage selected/)
  assert.doesNotMatch(text, /Study design/)
  assert.equal(fieldCoverage(table).length, 6)
})

test('methods questions remain attached to the sampled record and the two passages', () => {
  const study = {
    source: 2,
    fields: { enrolled: 1, analyzed: 3, outcomes: 4, missing: null },
    quotes: {
      1: '120 enrolled.',
      3: '96 participants provided scores.',
      4: 'Fatigue scores fell.',
    },
    checks: [
      { code: 'different_counts', fields: ['enrolled', 'analyzed'], question: 'Who contributed?' },
      {
        code: 'missing_method',
        fields: ['missing', 'outcomes'],
        question: 'How were missing scores handled?',
      },
    ],
  }
  const sampled = {
    version: 2,
    template: 'outcomes',
    rows: [study],
    skipped: [{ source: 1, reason: 'Excluded' }],
  }
  assert.deepEqual(
    methodQuestions(sampled).map((q) => q.row.source),
    [2, 2],
  )
  const markdown = studyMarkdown(sampled)
  assert.match(markdown, /\[2\] Enrolled §1 · Analyzed §3 — Who contributed\?/)
  assert.match(markdown, /\[2\] Missing data \(no selection\) · Observed result §4/)
  const lines = reviewCsv(sampled, sources).trim().split('\r\n')
  assert.equal(lines.length, 10)
  assert.ok(lines[0].endsWith('"Methods questions for review"'))
  assert.ok(lines.every((line) => line.split('","').length === 13))
  assert.equal(lines.filter((l) => l.includes('Who contributed?')).length, 2)
  assert.ok(
    lines.filter((l) => l.includes('Who contributed?')).every((l) => l.includes('"2","demo"')),
  )
  assert.ok(lines.at(-1).endsWith('"Outcomes & follow-up",""'))
  assert.equal(methodQuestions({ ...sampled, version: 1 }).length, 0)
  assert.equal(methodQuestions({ ...sampled, template: 'general' }).length, 0)
})

test('cross-study results retain original record numbers, quotes and safe spreadsheet text', () => {
  const a = { ...row, quotes: { 3: 'Mean fatigue fell by 4 points at week 8.' } }
  const b = {
    source: 4,
    fields: { outcomes: 1 },
    quotes: { 1: 'Mean fatigue increased by 3 points at week 8.' },
  }
  const pair = {
    left: 2,
    right: 4,
    signal: 'opposite',
    directions: ['down', 'up'],
    reason: 'Check the populations.',
  }
  const reviewed = { ...table, rows: [a, b], comparison: { version: 1, pairs: [pair] } }
  assert.equal(studyPairs(table).length, 0)
  assert.equal(studyPairs({ ...reviewed, rows: [a] }).length, 0)
  assert.equal(studyPairs({ ...reviewed, comparison: { version: 2, pairs: [pair] } }).length, 1)
  assert.equal(studyPairs({ ...reviewed, comparison: { version: 3, pairs: [pair] } }).length, 1)
  assert.equal(studyPairs({ ...reviewed, comparison: { version: 4, pairs: [pair] } }).length, 0)
  const md = studyMarkdown(reviewed)
  assert.ok(md.includes('[2] §3 and [4] §1 · Opposite directions — Check the populations.'))
  const csv = pairCsv(reviewed, [...sources, {}, { key: 'FOUR', title: '=test' }])
  assert.ok(csv.includes('"2","demo"') && csv.includes('"4","FOUR","\'=test"'))
  assert.ok(csv.includes('"3","' + a.quotes[3] + '","down"'))
  assert.ok(csv.includes('"1","' + b.quotes[1] + '","up"'))
  assert.equal(csv.trim().split('\r\n').length, 2)
})

test('screening exports keep AI passages separate from the actual reviewer decisions', () => {
  const screen = { eligible: [1, 2], blocked: {}, choices: { 1: 'Include', 2: 'Study design' } }
  const proposals = { 1: { label: 'Population', quote: '=formula' }, 2: { label: 'Unclear' } }
  const csv = screeningCsv(screen, sources, proposals)
  assert.ok(csv.includes(`"Included","","","Exclude · Population","'=formula"`))
  assert.ok(csv.includes('"Excluded","Study design","","Unclear",""'))
  assert.match(screeningMarkdown(screen, proposals), /Included · AI suggested Exclude · Population/)
  assert.doesNotMatch(screeningCsv(screen, sources), /AI suggestion/)
  assert.doesNotMatch(screeningMarkdown(screen, {}), /AI suggested/)
})

test('deferred papers are never reported as scientific exclusions', () => {
  const screen = { eligible: [1, 2], blocked: {}, choices: { 1: 'Defer', 2: 'Include' } }
  assert.match(screeningCsv(screen, sources), /"Deferred","",""/)
  assert.match(screeningMarkdown(screen), /\[1\] Deferred\n/)
  assert.doesNotMatch(screeningMarkdown(screen), /Excluded/)
})
