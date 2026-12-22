import assert from 'node:assert/strict'
import test from 'node:test'
import { gzipSync } from 'node:zlib'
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


const scan = (name, data, q) => inspectLibraryFile(new File([data], name), pin, q)

test('gzip inventories count FASTA coverage lengths and distinct VCF record types', async () => {
  const fasta = await inspect('assembly.fa.gz', gzipSync('>A\nAAAA\n>B\nTTT\n>C\nAAA\n'))
  assert.equal(counts(fasta).N50, 3)
  assert.equal(counts(fasta).L50, 2)
  const vcf = await inspect(
    'variants.vcf.gz',
    gzipSync(
      '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n' +
        ['A\tT', 'CT\tT', 'G\tA,C', 'C\t<DEL>']
          .map((ref) => '1\t1\t.\t' + ref + '\t.\tPASS\t.')
          .join('\n'),
    ),
  )
  assert.equal(counts(vcf)['Data records'], 4)
  assert.equal(counts(vcf)['Single-base substitutions'], 1)
  assert.equal(counts(vcf)['Length-changing alleles'], 1)
  assert.equal(counts(vcf)['Multiallelic records'], 1)
  await assert.rejects(inspect('assembly.fa.gz', gzipSync('>A\nAAAA').subarray(0, -3)))
})

test('multi-pass numeric scans preserve quoted records, missing counts and high values', async () => {
  const file = gzipSync('note,Value\r\n"private\nline",1\r\n"x,""y""",NA\r\n,2\r\n,3')
  const result = await scan('visits.csv.gz', file, 'Plot a histogram of Value in this table')
  assert.match(result.text, /Observed 3 · Missing 1 · Mean 2 · Sample SD 1/)
  assert.doesNotMatch(JSON.stringify(result), /private/)
  assert.deepEqual(Object.values(counts(result)), [1, 0, 0, 0, 1, 0, 0, 1])
  assert.equal(counts(await scan('visits.csv.gz', file, 'Summarize this table'))['Data rows'], 4)
  const large = 'score\n' + '3\n'.repeat(99999) + '11'
  assert.match(
    (await scan('data.csv', large, 'mean score in this table')).text,
    /Observed 100000 · Missing 0 · Mean 3.00008/,
  )
  await assert.rejects(scan('data.csv', large + '\n12,13', 'mean score in this table'), /100001/)
  await assert.rejects(scan('data.csv', large + '\nbad', 'mean score in this table'), /nonnumeric/)
  await assert.rejects(
    scan('data.csv', large, 'Compare score by treatment in this table'),
    /one numeric/,
  )
  await assert.rejects(scan('data.csv', 'score\n"1', 'inspect this table'), /quoted|quote/)
})

test('nested JSON and compressed JSON Lines use explicit paths without disclosing values on parse errors', async () => {
  const records = [{ v: { score: 1 } }, {}, { v: { score: null } }, { v: { score: 3 } }]
  const q = 'What is the average of v.score in this table?'
  const result = await scan('visits.json', JSON.stringify(records), q)
  const lines = await scan(
    'visits.jsonl.gz',
    gzipSync(records.map((v) => JSON.stringify(v)).join('\n')),
    q,
  )
  assert.equal(lines.text, result.text)
  assert.match(lines.text, /Observed 2 · Missing 2 · Mean 2/)
  await assert.rejects(scan('bad.json', '[private]', q), (e) => !e.message.includes('private'))
  await assert.rejects(scan('bad.jsonl', '{}\nprivate', q), /record 2/)
  await assert.rejects(scan('bad.jsonl', '{}', q), /absent/)
})
