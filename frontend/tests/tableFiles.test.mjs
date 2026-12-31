import test from 'node:test'
import assert from 'node:assert/strict'
import { isKept, isSavedTable, isTable, keptProblem, MAX_BYTES, needsProgram, openTables } from '../src/tableFiles.ts'

const file = (name, size = 1000) => ({ name, size })

test('knows which saved files a program reads and which this browser reads', () => {
  for (const name of ['a.csv', 'a.TSV', 'a.xlsx', 'a.csv.gz', 'a.tsv.gz', 'a.parquet', 'a.H5AD']) assert.ok(isSavedTable(name), name)
  for (const name of ['a.gz', 'a.h5', 'a.txt.gz', 'parquet', 'a.png']) assert.ok(!isSavedTable(name), name)
  // Files attached from this computer are still read here.
  assert.ok(!isTable('a.csv.gz') && !isTable('a.parquet'))
  assert.deepEqual(['a.csv', 'a.csv.gz', 'a.parquet'].map((n) => needsProgram(file(n))), [false, true, true])
  assert.deepEqual(['a.csv', 'a.csv.gz', 'a.parquet', 'a.h5ad'].map((n) => isKept(file(n))), [false, false, true, true])
  assert.ok(isKept(file('a.csv', MAX_BYTES + 1)) && !isKept(file('a.csv', MAX_BYTES)))
})

test('says where to put a format that only a program reads', async () => {
  await assert.rejects(openTables([file('a.parquet')]), /Files page/)
  await assert.rejects(openTables([file('a.png')]), (e) => !/Files page/.test(e.message))
})

test('says why no worker can read a file that stays on the worker', () => {
  const worker = { space: 5000, cells: 2000 }
  assert.equal(keptProblem([file('a.csv', 9000), file('a.h5ad', 2000)], worker), undefined)
  assert.match(keptProblem([file('a.h5ad', 2001)], worker), /room for a file this large/)
  assert.match(keptProblem([file('a.parquet', 3000), file('b.parquet', 3000)], worker), /room for files/)
  // A worker with an older image has the room and can’t open the file.
  assert.match(keptProblem([file('a.h5ad')], { space: 5000, cells: 0 }), /can open single-cell files/)
})
