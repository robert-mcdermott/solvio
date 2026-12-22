import assert from 'node:assert/strict'
import test from 'node:test'
import { inspectLibraryFile } from '../src/fileInspection.ts'

const pin = { id: 'example', number: 2, sha256: '0'.repeat(64) }
const inspect = (name, data) => inspectLibraryFile(new File([data], name), pin)
const counts = (result) => Object.fromEntries(result.chart.rows.map((r) => [r.label, r.value]))

test('JSON, FASTA and VCF inspections omit values, sequences and sample identifiers', async () => {
  const json = await inspect('study.JSON', '[{"secret":2},{"secret":1,"flag":false}]')
  assert.equal(counts(json)['Distinct object keys'], 2)
  const fasta = await inspect('set.fa', '>secret\nAA\n>secret\nAAAA\n')
  assert.equal(counts(fasta)['Median length'], 3)
  assert.equal(counts(fasta)['Repeated identifiers'], 1)
  const vcf = await inspect(
    'set.vcf',
    '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tsecret\n1\t3\t.\tA\tT,G\t.\tPASS\t.\tGT\t0/0\n',
  )
  assert.equal(counts(vcf)['PASS records'], 1)
  assert.equal(counts(vcf)['Sample columns'], 1)
  assert.doesNotMatch(JSON.stringify([json, fasta, vcf]), /secret|AAAA|0\/0/)
  await assert.rejects(inspect('bad.json', '{'), /parse/)
  await assert.rejects(inspect('bad.vcf', 'a,b,c'), /header/)
})

test('binary inspection respects user blocks and never interprets serialized data', async () => {
  const data = new Uint8Array(521)
  data.set([137, 72, 68, 70, 13, 10, 26, 10, 3], 512)
  const hdf = await inspect('matrix.h5ad', data)
  assert.equal(counts(hdf)['Signature offset'], 512)
  assert.equal(counts(hdf)['Superblock version byte'], 3)
  assert.match((await inspect('set.RData', new Uint8Array([31, 139]))).text, /Gzip wrapper/)
  assert.match((await inspect('set.rda', 'RDX3\npayload')).text, /workspace header/)
  assert.doesNotMatch(JSON.stringify(await inspect('set.xyz', 'payload')), /payload/)
  await assert.rejects(inspect('bad.hdf5', 'no'), /signature/)
})
