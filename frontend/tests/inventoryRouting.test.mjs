import assert from 'node:assert/strict'
import test from 'node:test'
import { inventoryRoute } from '../src/inventoryRouting.ts'

const available = [
  { name: 'NIH RePORTER', recipientSearch: {} },
  { name: 'PubMed', publicationSearch: {} },
  { name: 'ClinicalTrials.gov', registrySearch: {} },
]
const funding = 'What are the active grants that the Fred Hutchinson Cancer Center currently has?'
const bibliography = 'How many melanoma papers list Example University as an affiliation in 2024?'
const site = 'What clinical trials are currently active and recruiting at Example University?'
const count = 'How many clinical trials has Example University sponsored?'
const period = 'Graph those for the past five years.'

test('suggest the inventory provider only for supported scopes and automatic sources', () => {
  for (const [q, source] of [
    [funding, 'NIH RePORTER'],
    ['who many research grants does the Sample Research have?', 'NIH RePORTER'],
    [bibliography, 'PubMed'],
    [count, 'ClinicalTrials.gov'],
  ]) {
    for (const mode of ['research', 'deep', 'chat']) {
      assert.equal(inventoryRoute(q, available, mode, [])?.source, source)
      assert.equal(inventoryRoute(q, [], mode, []), undefined)
    }
    assert.equal(inventoryRoute(q, available, 'deep', ['Web search']), undefined)
    assert.equal(inventoryRoute(q, available, 'research', ['PubMed']), undefined)
    assert.equal(inventoryRoute(q, available, 'investigation', []), undefined)
  }
  assert.equal(
    inventoryRoute(bibliography, [{ name: 'PubMed', service: 'Europe PMC' }], 'chat', []),
    undefined,
  )
  assert.equal(inventoryRoute(site, available, 'chat', [])?.mode, 'trials')
  assert.equal(inventoryRoute(site, available, 'research', [])?.mode, 'trials')
})

test('do not redirect general questions, mixed sources or patient counts', () => {
  for (const q of [
    'How many patients were enrolled across these trials?',
    'Compare active awards at Example University with its publications.',
    'How many papers cite these clinical trials?',
    'Summarize all articles on melanoma.',
    'Which trials are relevant to this topic?',
    'How many publications report outcomes?',
    'What funding opportunities are open?',
    'Write a grant proposal for Example University.',
    'What is the blood count in these articles?',
    'Do not search PubMed. How many papers are in this list?',
    'Do all papers agree?',
    period,
  ])
    assert.equal(inventoryRoute(q, available, 'chat', []), undefined, q)
})

test('only a completed recipient inventory offers a period change with its institution visible', () => {
  const previous = {
    plan: { portfolio: { recipient: 'Example University' } },
    status: 'complete',
    searches: [{ portfolio: {} }],
  }
  assert.match(
    inventoryRoute(period, available, 'research', [], previous).purpose,
    /Example University/,
  )
  for (const override of [{ searches: [] }, { status: 'failed' }, { plan: {} }])
    assert.equal(
      inventoryRoute(period, available, 'chat', [], { ...previous, ...override }),
      undefined,
    )
})
