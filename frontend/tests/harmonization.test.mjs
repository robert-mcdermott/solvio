import { test } from 'node:test'
import assert from 'node:assert/strict'
import { align, harmonize } from '../src/harmonization.ts'
import { analyzeAssociations, suggestColumns, associationSnapshot } from '../src/association.ts'
import { parseTable } from '../src/dataset.ts'
import { scanAssociations, rankFile, displayStudy } from '../src/associationFile.ts'

const a = { chr: 1, bp: 100, ea: 'A', other: 'C', effect: 0.5 }
test('harmonization transforms single-base alleles into study A coding, preserving input', () => {
  for (const [ea, other, status, flip] of [
    ['A', 'C', 'direct', false],
    ['C', 'A', 'swap', true],
    ['T', 'G', 'strand', false],
    ['G', 'T', 'both', true],
  ]) {
    const b = Object.freeze({ ...a, ea, other, effect: 2 })
    assert.deepEqual(align(a, b, 'beta'), {
      status,
      aligned: flip ? -2 : 2,
      direction: flip ? 'opposite' : 'same',
    })
    assert.deepEqual(align(a, b, 'OR'), {
      status,
      aligned: flip ? 0.5 : 2,
      direction: flip ? 'same' : 'opposite',
    })
  }
  assert.equal(align(a, { ...a, effect: 1 }, 'OR').direction, 'neutral')
  assert.equal(align(a, { ...a, effect: 0 }, 'beta').direction, 'neutral')
})
test('uncertain cases and numerical overflow are excluded, never assigned a direction', () => {
  for (const [change, status] of [
    [{ other: 'T' }, 'ambiguous'],
    [{ ea: 'G', other: 'C' }, 'ambiguous'],
    [{ other: 'G' }, 'mismatch'],
    [{ other: 'AC' }, 'complex'],
    [{ chr: 2 }, 'position'],
    [{ bp: 101 }, 'position'],
    [{ effect: null }, 'missing'],
    [{ ea: 'C', other: 'A', effect: Number.MIN_VALUE }, 'range'],
  ])
    assert.deepEqual(align(a, { ...a, ...change }, 'OR'), { status })
  assert.equal(align({ ...a, other: 'T' }, a, 'beta').status, 'ambiguous')
})
test('build and measure checks, exact rsID and position, missing tests and CSV accounting', async () => {
  const load = (lines) => {
    const table = parseTable('ID,CHR,BP,P,EA,NEA,BETA\n' + lines, ',')
    return analyzeAssociations(table, suggestColumns(table), 'GRCh37', 'beta')
  }
  const { figure: first } = load(
    'rs1,1,1,0.01,A,C,2\nrs2,1,2,0.1,A,C,1\nrs3,1,3,0.2,T,G,1\nrs4,1,4,0.3,C,T,1\nlabel,1,5,0.4,T,G,2',
  )
  const { figure: second, missing } = load(
    'RS2,1,2,0.2,C,A,-1\nrs10,1,1,0.2,A,C,1\nrs3,1,33,0.1,G,T,3\nrs4,1,4,NA,C,T,1',
  )
  assert.throws(() => harmonize(first, { ...second, build: 'GRCh38' }, missing), /build/)
  assert.throws(() => harmonize(first, { ...second, measure: 'OR' }, missing), /scale/)
  const c = harmonize(first, second, missing)
  assert.deepEqual(c.summary.counts, { absent: 1, swap: 1, position: 1, missingP: 1, invalid: 1 })
  assert.equal(c.summary.same, 1)
  const csv = parseTable(await c.exportPairs().text(), ',')
  assert.equal(csv.rows.length, 5)
  assert.deepEqual(csv.rows[1].slice(-3), ['Swapped', '1', 'same'])
  assert.equal(csv.rows[0].at(-1), '')
})
test('full-file checks span batch boundaries, including late metadata and exclusions', async () => {
  const header = 'ID,CHR,BP,P,scope\n'
  const text =
    header +
    Array.from({ length: 4096 }, (_, i) => 'rs' + (i + 1) + ',1,' + (i + 1) + ',0.4,\n').join('')
  async function process(row) {
    const file = new File([text, row], 'study.csv')
    const source = await scanAssociations(file)
    assert.equal(source.preview.rows.length, 0)
    return rankFile(file, source, [suggestColumns(source.preview), 'GRCh38', 'none'])
  }
  await assert.rejects(process('rs1,2,2,NA,'), /4097.*unique/)
  await assert.rejects(process('rs4097,1,1,0.3,'), /4097.*unique/)
  await assert.rejects(process('rs4097,2,1,0.3,Regional extract'), /regional extract/)
})
test('bounded display retains peak per interval and full chat ranks for an appended exact match', () => {
  const tested = 500005
  const variants = Array.from({ length: tested }, (_, i) => ({
    rank: i + 1,
    chr: i === 450003 ? 2 : 1,
    bp: i + 1,
    p: i < 30217 ? 1e-11 : 0.5,
  }))
  const { figure, significant } = displayStudy({ tested, total: tested, variants })
  assert.equal(significant, 30217)
  assert.ok(figure.variants.length < 50000)
  assert.ok(figure.variants.includes(variants[450003]))
  const selected = variants.find((v, i) => i > 30000 && !figure.variants.includes(v))
  figure.variants.push(selected)
  const saved = associationSnapshot(figure, figure.variants.length - 1)
  assert.equal(saved.variants[saved.initial].rank, selected.rank)
  assert.equal(saved.variants.length, 600)
  assert.equal(saved.variants.at(-1).rank, tested)
  assert.ok(saved.variants.every((v, i) => !i || saved.variants[i - 1].rank < v.rank))
})
