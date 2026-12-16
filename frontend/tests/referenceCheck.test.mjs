import { test } from 'node:test'
import assert from 'node:assert/strict'
import { gzipSync } from 'node:zlib'
import { checkReference } from '../src/variantReference.ts'

const header = 'rsid,build,chr,bp,ref,alt\n'
const variants = ['AG', 'CT', 'AT', 'AC', 'AA', 'AG', 'AG', 'AG', '', 'AG'].map((pair, i) =>
  Object.freeze({
    name: i === 9 ? 'custom' : 'rs' + (i + 1),
    rank: i + 1,
    chr: 1,
    bp: 101 + i,
    ea: i === 4 ? 'AA' : (pair[0] ?? ''),
    other: i === 4 ? 'C' : (pair[1] ?? ''),
  }),
)
const f = { build: 'GRCh38', tested: variants.length, variants }
test('reference checks every observed test without editing, choosing duplicate loci or flipping estimates', async () => {
  const rows = [
    'RS1,GRCh38,1,101,G,A',
    'rs2,GRCh38,1,102,A,G',
    'rs3,GRCh38,1,103,T,A',
    'rs4,GRCh38,1,104,A,T',
    'rs5,GRCh38,1,105,A,G',
    'rs6,GRCh38,1,100,A,G',
    'rs7,GRCh38,1,107,A,G',
    'rs7,GRCh38,1,107,A,T',
    'rs9,GRCh38,1,109,A,G',
  ]
  const result = await checkReference(
    f,
    new File([gzipSync(header + rows.join('\n'))], 'ref.csv.gz'),
  )
  assert.deepEqual(result.summary.counts, {
    forward: 1,
    complement: 1,
    ambiguous: 1,
    different: 1,
    complex: 1,
    position: 1,
    multiple: 1,
    absent: 1,
    positionOnly: 1,
    invalid: 1,
  })
  assert.equal(result.lookup(2), 'Complement only')
  const lines = (await result.exportChecks().text()).split('\r\n')
  assert.equal(lines.length, 11)
  assert.match(lines[7], /Multiple reference rows/)
})
test('reject mixed builds, extra fields, unsupported reference rows and out of range positions', async () => {
  for (const text of [
    'wrong\nrow',
    header + 'rs1,GRCh37,1,101,A,T',
    header + 'rs1,GRCh38,1,0,A,T',
    header + 'rs1,GRCh38,1,999999999,A,T',
    header + 'rs1,GRCh38,1,10,A,A',
    header + 'rs2,GRCh38,1,101,A,G\nrs1,GRCh37,1,100,A,G',
  ]) {
    await assert.rejects(checkReference(f, new File([text], 'ref.csv')))
  }
})
