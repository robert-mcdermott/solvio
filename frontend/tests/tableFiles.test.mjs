import test from 'node:test'
import assert from 'node:assert/strict'
import { isKept, isSavedTable, isTable, MAX_BYTES, needsProgram, openTables } from '../src/tableFiles.ts'

const file = (name, size = 1000) => ({ name, size })

test('knows which saved files a program reads and which this browser reads', () => {
  for (const name of ['a.csv', 'a.TSV', 'a.xlsx', 'a.csv.gz', 'a.tsv.gz', 'a.parquet']) assert.ok(isSavedTable(name), name)
  for (const name of ['a.gz', 'a.h5ad', 'a.txt.gz', 'parquet', 'a.png']) assert.ok(!isSavedTable(name), name)
  // Files attached from this computer are still read here.
  assert.ok(!isTable('a.csv.gz') && !isTable('a.parquet'))
  assert.deepEqual(['a.csv', 'a.csv.gz', 'a.parquet'].map((n) => needsProgram(file(n))), [false, true, true])
  assert.deepEqual(['a.csv', 'a.csv.gz', 'a.parquet'].map((n) => isKept(file(n))), [false, false, true])
  assert.ok(isKept(file('a.csv', MAX_BYTES + 1)) && !isKept(file('a.csv', MAX_BYTES)))
})

test('says where to put a format that only a program reads', async () => {
  await assert.rejects(openTables([file('a.parquet')]), /Files page/)
  await assert.rejects(openTables([file('a.png')]), (e) => !/Files page/.test(e.message))
})
