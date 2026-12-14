import { test } from 'node:test'
import assert from 'node:assert/strict'
import { suggestion, checkParticipants, publication } from '../src/skillCatalog.ts'
import { parseTable, sampleTable } from '../src/dataset.ts'

test('only registered suggestions are accepted and abstentions survive', () => {
  const plan = { toolId: 'suggest_skill', toolVersion: 1 }
  for (const skill of [null, 'compare_studies', 'paired_outcomes', 'forest_plot', 'kaplan_meier'])
    assert.equal(suggestion({ ...plan, plan: { skill } }), skill)
  for (const skill of ['constructor', 'unexpected', {}, ''])
    assert.throws(() => suggestion({ ...plan, plan: { skill } }))
  assert.throws(() => suggestion({ ...plan, toolVersion: 2, plan: { skill: 'compare_studies' } }))
  assert.equal(publication({ source: { kind: 'Project file' } }), false)
  assert.equal(publication({ source: { kind: 'PubMed' } }), true)
})
test('pairing checks all participant IDs, including rows missing an outcome', () => {
  const table = parseTable(sampleTable, ',')
  const plan = { x: 'c2', y: 'c3' }
  assert.equal(checkParticipants(table, 'c1', plan), '')
  assert.match(checkParticipants(table, '', plan), /Select/)
  assert.match(checkParticipants(table, 'c2', plan), /distinct/)
  table.rows[3][0] = ' 1 '
  assert.match(checkParticipants(table, 'c1', plan), /rows 1 and 4/)
  for (const marker of ['', 'NA', 'n\/a', 'Null']) {
    table.rows[3][0] = marker
    assert.match(checkParticipants(table, 'c1', plan), /Missing participant ID in data row 4/)
  }
})
