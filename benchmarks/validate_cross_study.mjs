// Offline. Compare both cross-study orientations against independently harmonised Catalog effects.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { suggestColumns } from '../frontend/src/association.ts'
import { scanAssociations, rankFile } from '../frontend/src/associationFile.ts'
import { harmonize } from '../frontend/src/harmonization.ts'
import { checkReference } from '../frontend/src/variantReference.ts'

const files = process.argv.slice(2)
const expected = [
  'c139eb1597aaae73995b60c5ae8a16f07c5ac3f95beb2678592890fa5882a0f3',
  '06eed1a4144757d31261db7078852e631d67ab3a4cbe803049d22df6675e76ac',
]
assert.equal(files.length, 2)
for (const [i, path] of files.entries()) {
  const normalized = readFileSync(path, 'utf8').replaceAll('\r\n', '\n')
  assert.equal(createHash('sha256').update(normalized).digest('hex'), expected[i])
}
const raw = execFileSync(
  'Rscript',
  ['--vanilla', fileURLToPath(new URL('./cross_study_reference.R', import.meta.url)), ...files],
  { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 },
)
const [a, b, shared] = raw
  .trim()
  .split('\n\n')
  .map((text) => {
    const [header, ...rows] = text.split('\n').map((line) => line.split('\t'))
    return rows.map((row) => Object.fromEntries(header.map((key, i) => [key, row[i]])))
  })
const matched = new Map(shared.map((row) => [row.rsid, row]))
async function study(rows, prefix) {
  const lines = rows.map((r) =>
    [r.rsid, r.chr, r.bp, r.p, r[prefix + 'ea'], r[prefix + 'other'], r[prefix + 'beta']].join(
      '\t',
    ),
  )
  const file = new File(
    ['rsid\tchr\tbp\tp\tea\tother_allele\tbeta\n', lines.join('\n')],
    'region.tsv',
  )
  const preview = await scanAssociations(file)
  const { figure, missing } = await rankFile(file, preview, [
    suggestColumns(preview.preview),
    'GRCh38',
    'beta',
    true,
  ])
  assert.equal(missing.length, 0)
  return figure
}
let swaps = 0
for (const [first, second, col] of [
  [a, b, 'beta.y'],
  [b, a, 'beta.x'],
]) {
  const target = await study(first, '')
  const original = await study(second, 'submitted_')
  const comparison = harmonize(target, original, [])
  const ref = await checkReference(
    original,
    new File(
      [
        'rsid\tbuild\tchr\tbp\tref\talt\n',
        first.map((r) => [r.rsid, 'GRCh38', r.chr, r.bp, r.other, r.ea].join('\t')).join('\n'),
      ],
      'catalog.tsv',
    ),
  )
  let checked = 0
  for (const v of target.variants) {
    const result = comparison.match(v)
    const truth = matched.get(v.name)
    if (!truth) assert.equal(result.status, 'absent', v.name)
    else if (truth.ambiguous === 'TRUE') {
      assert.equal(result.status, 'ambiguous', v.name)
      assert.equal(result.aligned, undefined)
    } else {
      assert.ok(
        Math.abs(result.aligned - Number(truth[col])) <= 1e-12,
        v.name + ' ' + result.status,
      )
      assert.equal(result.direction, truth.direction, v.name)
      checked++
    }
  }
  assert.ok(checked > 0)
  swaps += comparison.summary.counts.swap ?? 0
  assert.equal((ref.summary.counts.forward ?? 0) + (ref.summary.counts.complement ?? 0), checked)
  assert.equal(ref.summary.counts.ambiguous, comparison.summary.counts.ambiguous)
  assert.equal(ref.summary.counts.absent, second.length - shared.length)
  console.log({
    target: first.length,
    submitted: second.length,
    shared: shared.length,
    checked,
    ...comparison.summary,
    reference: ref.summary.counts,
  })
}
assert.ok(swaps > 0)
