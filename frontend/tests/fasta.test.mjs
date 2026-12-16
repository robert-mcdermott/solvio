import assert from 'node:assert/strict'
import { test } from 'node:test'
import { inspectFasta, fastaSummary } from '../src/fasta.ts'

test('FASTA counts multiline records without exposing inputs', async () => {
  const file = new File(
    ['>private1 note\r\nAC\r\nTT\r\n>private2\nMMK*\n>private1 updated\nX\n>PRIVATE1\nGT\n'],
    'personal.FAA',
  )
  const stats = await inspectFasta(file)
  assert.deepEqual(stats, { records: 4, total: 11, min: 1, max: 4, median: 3, repeats: 1 })
  assert.doesNotMatch(JSON.stringify(fastaSummary(stats)), /private|personal|MMK|updated|note/i)
})
test('FASTA refuses incomplete, malformed, over-limit and nontext input', async () => {
  for (const text of [
    '',
    '>id\n',
    '>\nACT',
    '>id\n>id2\nACT',
    '>id\nAT-G',
    'ACT',
    '>id\n123',
    '>id\nA B',
    new Uint8Array([255]),
    '>id\nA\n'.repeat(50001),
  ]) {
    await assert.rejects(inspectFasta(new File([text], 'test.fa')))
  }
  await assert.rejects(inspectFasta({ name: 'big.fa', size: 5242881 }), /5 MiB/)
})
