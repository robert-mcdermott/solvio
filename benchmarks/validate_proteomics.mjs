// Node 22.17+ · no download or network call. Supply the pinned public file.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { parseTable } from '../frontend/src/dataset.ts'
import { compareProteins } from '../frontend/src/proteomics.ts'
const file = process.argv[2]
const raw = readFileSync(file)
const hash = createHash('sha256').update(raw).digest('hex')
assert.equal(hash, '5f0a7937ef4afb5f07b039ad52062d48fd3c876d09320195e4f2006318659284')
const ref = spawnSync(
  'Rscript',
  ['--vanilla', fileURLToPath(new URL('./protein_reference.R', import.meta.url)), file],
  { encoding: 'utf8', maxBuffer: 2e6 },
)
assert.equal(ref.status, 0, ref.error?.message || ref.stderr)
const [header, ...lines] = raw.toString().trimEnd().split(/\r?\n/)
const fields = header.split('\t')
const samples = fields.flatMap((s, i) => (s.startsWith('LFQ.intensity.') ? [i] : []))
const data = lines.flatMap((line, i) => {
  const row = line.split('\t')
  if (
    ['Only.identified.by.site', 'Reverse', 'Potential.contaminant'].some(
      (f) => row[fields.indexOf(f)] === '+',
    )
  )
    return []
  // Preserve one source row per protein group, even for long multiple-accession labels.
  return [
    [
      i + 1,
      ...samples.map((j) =>
        Number(row[j]) === 0 ? '' : Math.log2(Number(row[j])).toPrecision(15),
      ),
    ].join('\t'),
  ]
})
const table = parseTable(
  [['sourceRow', ...samples.map((j) => fields[j])].join('\t'), ...data].join('\n'),
  '\t',
  true,
)
let pairs = 0,
  tested = 0,
  excluded = 0,
  remaining = 0,
  byName
const qc = new Map()
function near(v, target) {
  assert.ok(
    Number.isFinite(v) && Math.abs(v - target) <= 1e-12 + 1e-9 * Math.abs(target),
    v + ' vs ' + target,
  )
}
for (const line of ref.stdout.trim().split('\n')) {
  const [key, ...cells] = line.trim().split(/\s+/)
  const numbers = cells.map(Number)
  if (key === 'sample') {
    qc.set(numbers[0], numbers.slice(1))
    continue
  }
  if (key === 'pair') {
    assert.equal(remaining, 0)
    pairs++
    const groups = table.columns.map((_, i) =>
      numbers.slice(0, 3).includes(i) ? 'A' : numbers.slice(3).includes(i) ? 'B' : '-',
    )
    const result = compareProteins(table, 0, groups)
    byName = new Map([...result.proteins, ...result.skipped].map((p) => [p.name, p]))
    remaining = byName.size
    assert.equal(remaining, 120)
    result.qc.forEach((q, i) => {
      const target = qc.get(table.columns.indexOf(result.labels[i]))
      assert.equal(q.observed, target[0])
      q.quartiles.forEach((v, j) => near(v, target[j + 1]))
    })
    continue
  }
  const p = byName.get(key)
  assert.ok(byName.delete(key))
  remaining--
  assert.deepEqual([p.a, p.b], numbers.slice(0, 2))
  if (cells[4] === 'NA') {
    assert.ok(p.reason)
    excluded++
  } else {
    ;[p.mean, p.effect, p.p, p.adjusted].forEach((v, i) => near(v, numbers[i + 2]))
    tested++
  }
}
assert.equal(remaining, 0)
assert.equal(qc.size, 36)
assert.equal(pairs, 66)
assert.equal(tested + excluded, 7920)
console.log({ hash, pairs, tested, excluded, samples: qc.size })
