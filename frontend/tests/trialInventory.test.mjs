import { test } from 'node:test'
import assert from 'node:assert/strict'
import { filterStudies, trialInventoryCsv, statusText, trialSiteRequest } from '../src/trialInventoryData.ts'
import { searchCoverage } from '../src/publications.ts'

const registry = {
  role: 'site',
  rows: Array.from({ length: 28 }, (_, i) => ({
    id: 'NCT' + String(10000000 + i),
    title: '=Literal title',
    lead: 'Example University',
    phase: 'PHASE2',
    type: 'INTERVENTIONAL',
    status: i === 0 ? 'COMPLETED' : 'RECRUITING',
    start: '2025-12',
    match: 'Study Center (RECRUITING)',
  })),
}

test('registry status and free text apply together across every page', () => {
  assert.equal(filterStudies(registry, 'RECRUITING', 'university').length, 27)
  assert.equal(filterStudies(registry, 'RECRUITING', '10000000').length, 0)
  assert.equal(filterStudies(registry, '', '10000027').length, 1)
  assert.equal(filterStudies(registry, 'COMPLETED', 'Study Center').length, 1)
  assert.equal(statusText('ACTIVE_NOT_RECRUITING'), 'Active not recruiting')
})

test('the audit export includes every retained record and its query, role, time and source', () => {
  const csv = trialInventoryCsv(registry, 'Facility phrase', '2026-12-14T00:00:00Z')
  const lines = csv.trim().split('\r\n')
  assert.equal(lines.length, 29)
  assert.ok(lines[1].includes("'=Literal title"))
  assert.ok(lines[28].includes('https://clinicaltrials.gov/study/NCT10000027'))
  assert.ok(lines[28].includes('"site","Study Center (RECRUITING)"'))
  assert.ok(lines[28].includes('"Facility phrase","2026-12-14T00:00:00Z"'))
  assert.equal(
    searchCoverage([{ kind: 'ClinicalTrials.gov', count: 31, kept: 28, registry }], 0),
    '28 retained · 31 registry matches checked',
  )
})

test('an availability request can offer a registry preview without intercepting general questions', () => {
  assert.ok(trialSiteRequest(
    'what clinical trials are currently active and recruiting at the Fred Hutchinson Cancer Center?',
  ))
  assert.ok(trialSiteRequest('Show recruiting studies at Example Hospital'))
  assert.ok(trialSiteRequest('Which trials are actively recruiting at Example Hospital?'))
  for (const question of [
    'What are clinical trials?',
    'Write a recruitment email for our clinical trials.',
    'What are the primary endpoints for trials recruiting at Example Hospital?',
    'Compare trials recruiting at Example Hospital.',
    'What trials were completed at Example Clinic?',
  ]) assert.equal(trialSiteRequest(question), false)
})
