import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseCsl } from '../src/csl.ts'

test('Zotero import keeps the citation and excludes unrelated private metadata', () => {
  const rows = [
    {
      title: 'A study',
      DOI: '10.1234/a',
      author: [{ family: 'Rivera', email: 'private' }],
      issued: { 'date-parts': [[2026, 4, 27]], raw: 'private' },
      URL: 'private',
      note: 'private',
      attachments: [{ path: 'private' }],
    },
  ]
  const data = parseCsl('\uFEFF' + JSON.stringify(rows))
  assert.equal(data[0].author[0].family, 'Rivera')
  assert.deepEqual(data[0].issued, { 'date-parts': [[2026]] })
  assert.equal(data[0].DOI, rows[0].DOI)
  assert.equal(JSON.stringify(data).includes('private'), false)
})
test('the whole import is rejected for a malformed record', () => {
  for (const invalid of ['null', '[', '[]', '[{"title":"Valid"},{}]'])
    assert.throws(() => parseCsl(invalid))
})
