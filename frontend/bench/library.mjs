// Run with node --experimental-strip-types frontend/bench/library.mjs
// Exercise the same two-pass reader used by the chat worker at the upload limit.
import assert from 'node:assert/strict'
import { scanTable } from '../src/fileScan.ts'

const block = new Blob([('1,' + 'a'.repeat(61) + '\n3,' + 'b'.repeat(61) + '\n').repeat(8192)])
const file = new File(
  ['score,annotation'.padEnd(63) + '\n', ...Array(255).fill(block), block.slice(64)],
  'large.csv',
)
assert.equal(file.size, 256 * 1024 ** 2)
const start = performance.now()
const [, bins, note] = await scanTable(file, 'Plot a histogram of score in this table')
assert.deepEqual(Object.values(bins), [2097151, 0, 0, 0, 0, 0, 0, 2097152])
assert.match(note, /Observed 4194303 · Missing 0 · Mean 2 · Sample SD 1 /)
console.log('256 MiB CSV in %d ms', Math.round(performance.now() - start), note)
