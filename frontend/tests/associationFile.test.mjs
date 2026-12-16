import { test } from 'node:test'
import assert from 'node:assert/strict'
import { gzipSync, gunzipSync } from 'node:zlib'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { scanAssociations, maxRows, rankFile, displayStudy } from '../src/associationFile.ts'
import { parseTable } from '../src/dataset.ts'
import { suggestColumns, associationExport, associationCSV } from '../src/association.ts'
import { annotate, readGenes, readSets, geneCSV, geneExport } from '../src/locus.ts'

const asset = (name) => readFileSync(new URL('../src/references/' + name, import.meta.url))
const manifest = JSON.parse(asset('manifest.json'))
function verified(key) {
  const data = gunzipSync(asset(key + '.bin'))
  assert.equal(createHash('sha256').update(data).digest('hex'), manifest[key].sha256)
  return data.toString('utf8')
}
test('installed maps validate against the selected genome and match pathway IDs', () => {
  for (const build of ['GRCh37', 'GRCh38']) {
    const data = parseTable(verified(build), '\t', true)
    const genes = readGenes(data, build)
    assert.equal(genes.length, manifest[build].count)
    assert.ok(genes.length > 19000)
    assert.throws(
      () => readGenes(data, build === 'GRCh37' ? 'GRCh38' : 'GRCh37'),
      /build conversion/,
    )
    if (build === 'GRCh37') {
      const locus = genes.find((g) => g.symbol === 'STAT4')
      assert.ok(locus.chr === 2 && locus.start <= 191964633 && locus.end >= 191964633)
    }
  }
  const sets = readSets(verified('pathways'))
  assert.equal(sets.length, manifest.pathways.count)
  assert.ok(sets.find((s) => s.name.startsWith('R-HSA-1280215 · ')).ids.includes('STAT4'))
})

test('one-byte chunks preserve UTF-8, CRLF, embedded delimiters, escaped quotes and newlines', async () => {
  const text = '\uFEFFID,Notes\r\nv1,"A ""quoted"" α,\r\nvalue"\r\nv2,β'
  const bytes = new TextEncoder().encode(text)
  const file = {
    name: 'x.csv',
    size: bytes.length,
    stream: () =>
      new ReadableStream({
        start(c) {
          for (const b of bytes) c.enqueue(Uint8Array.of(b))
          c.close()
        },
      }),
  }
  const result = (await scanAssociations(file)).preview
  assert.deepEqual(result.rows, parseTable(text, ',').rows)
})
test('gzip import and exports retain rows, exclusions and gene positions across batches', async () => {
  const text =
    'ID\tCHR\tBP\tP\n' +
    Array.from(
      { length: 8200 },
      (_, i) => 'v' + i + '\t1\t' + (i + 1) + '\t' + (i % 2 ? 'NA' : '0.7'),
    ).join('\n')
  const progress = []
  const file = new File([gzipSync(text)], 'large.tsv.gz')
  const data = await scanAssociations(file, (n) => progress.push(n))
  assert.deepEqual(progress, [4096, 8192, 8200])
  const { figure: f, missing } = await rankFile(file, data, [
    suggestColumns(data.preview),
    'GRCh38',
    'none',
  ])
  assert.equal(displayStudy(f).significant, 0)
  assert.equal(f.tested, 4100)
  assert.equal(await associationExport(f, missing).text(), associationCSV(f, missing))
  const map = annotate(f, [{ symbol: 'Test', chr: 1, start: 8193, end: 8199 }])
  assert.equal(await geneExport(f, map).text(), geneCSV(f, map))
})
test('compressed inputs cannot bypass row, cell, byte, encoding or format checks', async () => {
  const gz = (text) => new File([gzipSync(text)], 'large.csv.gz')
  await assert.rejects(scanAssociations(gz('A\n' + 'x\n'.repeat(maxRows + 1))), /2,000,000/)
  const header = Array.from({ length: 100 }, (_, i) => 'c' + i).join(',')
  await assert.rejects(
    scanAssociations(gz(header + '\n' + (','.repeat(99) + '\n').repeat(240001))),
    /24 million/,
  )
  await assert.rejects(
    scanAssociations({ name: 'test.csv.gz', size: 256 * 1024 ** 2 + 1 }),
    /256 MiB/,
  )
  await assert.rejects(scanAssociations(gz('x\n"oops')), /quotation|quoted/)
  await assert.rejects(scanAssociations(new File(['a\nb'], 'test.tsv.gz')))
  await assert.rejects(scanAssociations(gz(Uint8Array.of(255))), /UTF-8/)
})
