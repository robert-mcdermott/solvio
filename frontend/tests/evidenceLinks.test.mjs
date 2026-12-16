import { test } from 'node:test'
import assert from 'node:assert/strict'
import { composerOrigin, evidenceLink, paperChoices, validCore } from '../src/evidenceLinks.ts'

const award = { id: 1234, core: 'R01XX123456' }
const awards = {
  id: 'awards',
  status: 'complete',
  mode: 'research',
  plan: { inventoryFrom: 'chat' },
  tools: ['NIH RePORTER'],
  sources: [],
  searches: [{ portfolio: { rows: [award] } }],
}
const paper = { key: 'PMID 12', kind: 'PubMed', excerpt: 'Trial NCT01234567 (nct01234567).' }
const results = {
  id: 'papers',
  status: 'complete',
  mode: 'research',
  tools: ['NIH RePORTER', 'PubMed'],
  plan: { projectLink: { turn: 'awards', pmids: ['12'] } },
  sources: [paper],
  searches: [{ kind: 'PubMed', citations: [1] }],
}

test('follow an award only when the application is unambiguous', () => {
  assert.equal(evidenceLink('Find papers for R01XX123456', awards).grants[0].applicationId, 1234)
  const more = { ...awards, searches: [{ portfolio: { rows: [award, { ...award, id: 9876 }] } }] }
  assert.equal(evidenceLink('Find papers for R01XX123456', more), undefined)
  assert.equal(
    evidenceLink('Show publications linked to application 9876?', more).grants[0].applicationId,
    9876,
  )
  assert.equal(evidenceLink('Find papers for R01XX123456 in 2025', awards), undefined)
  assert.equal(
    evidenceLink('Find papers for R01XX123456', { ...awards, status: 'failed' }),
    undefined,
  )
  assert.equal(validCore('R01XX123456A'), false)
})

test('only one distinct complete registration in a retained, eligible abstract qualifies', () => {
  assert.deepEqual(paperChoices(results), [{ source: 1, pmid: '12', registration: 'NCT01234567' }])
  for (const changes of [
    { excerpt: 'NCT00000000' },
    { excerpt: 'NCT012345678 NCT0123456 xNCT01234567' },
    { excerpt: 'NCT01234567 NCT87654321' },
    { kind: 'ClinicalTrials.gov' },
    { key: 'PMID 0' },
    { publicationAlerts: [{ kind: 'correction' }] },
  ])
    assert.deepEqual(paperChoices({ ...results, sources: [{ ...paper, ...changes }] }), [])
  for (const changes of [
    { status: 'running' },
    { searches: [] },
    { plan: { registration: {} } },
    { plan: { reviewOf: 'other' } },
  ])
    assert.deepEqual(paperChoices({ ...results, ...changes }), [])
})

test('ambiguous references require an explicit citation number', () => {
  const multiple = {
    ...results,
    plan: {},
    sources: [paper, { ...paper, key: 'PMID 34' }],
    searches: [{ kind: 'PubMed', citations: [1, 2] }],
  }
  assert.equal(evidenceLink('Check the trial registration', results).paper.pmid, '12')
  assert.equal(evidenceLink('Check the trial registration', multiple), undefined)
  assert.equal(evidenceLink('Check registration for paper 2', multiple).paper.pmid, '34')
  assert.equal(evidenceLink('Check registration for paper 3', multiple), undefined)
  assert.equal(evidenceLink('Explain how trial registration works', multiple), undefined)
})

test('reopening a linked comparison restores the original source choices', () => {
  const check = { id: 'comparison', plan: { paperTrial: { turn: 'papers' } } }
  assert.equal(composerOrigin([awards, results, check]), awards)
  assert.equal(composerOrigin([awards, results]), awards)
  assert.equal(composerOrigin([results, check]), results)
  assert.equal(composerOrigin([]), undefined)
})

test('a multi-project request resolves every distinct core in the same inventory or none', () => {
  const pair = {
    ...awards,
    searches: [{ portfolio: { rows: [award, { id: 2345, core: 'R01XX987654' }] } }],
  }
  const request = evidenceLink('Compare papers for projects R01XX123456 and R01XX987654.', pair)
  assert.deepEqual(
    request.grants.map((g) => g.applicationId),
    [1234, 2345],
  )
  assert.equal(evidenceLink('Find papers for 1234, R01XX123456', pair), undefined)
  assert.equal(evidenceLink('Find papers for 1234 and 3456', pair), undefined)
})
