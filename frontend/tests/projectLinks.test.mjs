import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  linkedCores,
  fundedCitations,
  fundingMethods,
  initialPapers,
  linkRows,
  linksCsv,
  projectMethods,
  paperStatus,
} from '../src/projectLinks.ts'
import { composerOrigin } from '../src/evidenceLinks.ts'
import { auditCsv } from '../src/publicationInventoryData.ts'
const searches = [
  {
    query: 'UM1AI069481',
    linkedPmids: ['11', '12', '13', '14', '15', '16', '17', '18', '19', '20'],
  },
  { query: 'R01XX012345', linkedPmids: ['12', '23', '24', '25', '26', '27'] },
]
test('one CSV row per unique paper carries all matching project associations', () => {
  const rows = linkRows(searches)
  assert.equal(rows.length, 15)
  assert.deepEqual(rows[1], { pmid: '12', cores: ['UM1AI069481', 'R01XX012345'] })
  const csv = linksCsv(searches)
  assert.equal(csv.split('\r\n').length, 17)
  assert.match(csv, /"12","UM1AI069481 \| R01XX012345","2"/)
  assert.deepEqual(initialPapers(searches), [
    '11',
    '12',
    '23',
    '13',
    '24',
    '14',
    '25',
    '15',
    '26',
    '16',
  ])
  assert.deepEqual(initialPapers([{ linkedPmids: [] }, searches[1]]), searches[1].linkedPmids)
})
test('report methods retain the saved project, date, limits and citation numbers', () => {
  const projects = [
    {
      applicationId: 1234,
      coreProject: 'UM1AI069481',
      time: '2026-12-16',
      checked: 500,
      reported: 702,
      linked: 490,
      pmids: ['12', '11', '13', '14'],
    },
  ]
  const turn = {
    sources: [{ key: 'PMID 11' }],
    plan: { projectLink: { projects, pmids: projects[0].pmids } },
    searches: [{ excludedPmids: ['12'], alertPmids: ['14'] }],
  }
  assert.equal(paperStatus(turn, '11'), '[1]')
  assert.equal(paperStatus(turn, '14'), 'Publication alert')
  assert.equal(paperStatus(turn, '13'), 'No separate abstract retained')
  assert.match(
    projectMethods(turn),
    /2026-12-16 · 500 of 702 links checked · 490 distinct IDs · Selected PMID 12 Excluded, PMID 11 \[1\]/,
  )
})
test('a comparison can be traced through the report and link inventory to the saved mode', () => {
  const turns = [
    { id: 'a', plan: { inventoryFrom: 'chat' } },
    { id: 'b', plan: { projectLink: { turn: 'a' } } },
    { id: 'c', plan: { projectLink: { turn: 'b' } } },
    { id: 'd', plan: { paperTrial: { turn: 'c' } } },
  ]
  assert.equal(composerOrigin(turns), turns[0])
})

const fundingLinks = {
  projects: [
    {
      coreProject: 'UM1AI069481',
      applicationId: 12,
      pmids: ['11', '12', '13'],
      time: '2026',
      checked: 4,
      reported: 4,
    },
    {
      coreProject: 'UM1AI068617',
      applicationId: 34,
      pmids: ['11', '14'],
      time: '2026',
      checked: 2,
      reported: 2,
    },
  ],
}

test('report maps shared papers to the final citation order and omits unsourced and unquoted papers', () => {
  const turn = {
    plan: {
      fundingLinks,
      studyTable: {
        rows: [
          { source: 1, quotes: { outcome: 'observed' } },
          { source: 2, quotes: {} },
          { source: 3, quotes: { design: 'cohort' } },
        ],
      },
    },
    sources: [{ key: 'PMID 13' }, { key: 'PMID 14' }, { key: 'PMID 11' }],
  }
  assert.deepEqual(
    fundedCitations(turn).map((p) => p.citations),
    [[1, 3], [3]],
  )
  assert.match(fundingMethods(turn), /UM1AI068617 .*Contributing records \[3\]/)
  assert.equal(fundingMethods({ plan: {} }), '')
})

test('inventory export retains all core links in one row per paper with literal spreadsheet text', () => {
  const data = {
    rows: [
      {
        pmid: '11',
        year: 2026,
        title: '=Title',
        journal: 'Journal',
        doi: '',
        abstract: true,
        alerts: [],
      },
    ],
  }
  const projects = linkedCores(fundingLinks.projects)
  const csv = auditCsv(data, 'query', 'time', undefined, undefined, projects)
  assert.match(csv, /"PMID","Core projects"/)
  assert.match(csv, /"11","UM1AI069481 \| UM1AI068617","2026","'=Title"/)
  assert.equal(csv.trim().split('\n').length, 2)
  assert.doesNotMatch(auditCsv(data, 'query', 'time'), /Core projects/)
  assert.match(
    fundingMethods({ plan: { fundingLinks, bibliography: {} }, sources: [] }),
    /PMIDs 11, 12, 13/,
  )
})
