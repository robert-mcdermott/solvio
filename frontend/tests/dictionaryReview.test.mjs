import test from 'node:test'
import assert from 'node:assert/strict'
import {
  namedDictionaries,
  checkReviewedFactors,
  dictionaryGoal,
  checkMappings,
  mappingCsv,
  reviewDictionaries,
} from '../src/dictionaryReview.ts'
import { parseTable } from '../src/dataset.ts'

function input(id, text) {
  const pin = { id, name: id + '.csv', number: 1, sha256: id.repeat(64) }
  return {
    pin,
    table: { ...parseTable(text, ','), name: pin.name, delimiter: ',', sha256: pin.sha256 },
  }
}
const header =
  'Variable Name,Concept ID,Units,Data Type,Time Point,Assay,Specimen,Missing Code,Transform,Value Labels\n'
const a = 'marker,M,mg/L,continuous,baseline,method1,serum,NA,raw,'
const b = 'test,M,mg/dL,numeric,baseline,method1,serum,NA,raw,'
function review(left = a, right = b, ...data) {
  return reviewDictionaries([input('a', header + left), input('b', header + right), ...data])
    .dictionaryReview
}
const row = (...args) => review(...args).rows[0]

test('natural questions including British spelling and follow-up requests', () => {
  for (const q of [
    'Compare these data dictionaries',
    'Can we harmonise these cohorts?',
    'check units',
    'Read both codebooks',
  ])
    assert.ok(dictionaryGoal(q))
  assert.ok(checkMappings('Can you check these mappings against this table and this table?'))
  assert.ok(
    namedDictionaries('compare this table and this table', ['A_codebook.csv', 'B-dictionary.tsv']),
  )
  assert.ok(dictionaryGoal('Are these units compatible?'))
  assert.ok(!dictionaryGoal('What predicts score in this table? Validate on this table'))
})
test('case-sensitive dimensional conversion is from B to A', () => {
  assert.equal(row().decision, 'Convert')
  assert.equal(row(a, b.replace('test', 'test [mg/L]')).decision, 'Keep separate')
  assert.match(row().action, /by 10 to express in mg\/L/)
  assert.match(row(b, a).action, /by 1\/10 /)
  assert.match(row(a, b.replace('mg/dL', 'µg/mL')).action, /by 1 /)
  assert.match(row(a.replace('mg/L', 'µmol/L'), b.replace('mg/dL', 'mmol/L')).action, /by 1000 /)
  assert.equal(row(a, b.replace('mg/dL', 'mmol/L')).decision, 'Keep separate')
  for (const unit of ['MG/L', 'mM', 'U/L', 'unknown', 'constructor', ''])
    assert.equal(row(a, b.replace('mg/dL', unit)).decision, 'Review')
})
test('shared concept alone cannot resolve protocol, endpoint, transform or unit conflicts', () => {
  for (const [key, value] of [
    ['baseline', 'week 2'],
    ['serum', 'plasma'],
    ['method1', 'method2'],
    ['raw', 'log10'],
    ['numeric', 'binary'],
  ]) {
    const r = row(a, b.replace(key, value))
    assert.equal(r.decision, 'Keep separate')
    assert.doesNotMatch(r.action, /Multiply/)
  }
  assert.equal(row(a.replace('raw', 'log'), b.replace('raw', 'log')).decision, 'Review')
  assert.equal(row(a.replace('serum', ''), b.replace('serum', '')).decision, 'Review')
  assert.equal(row(a, b.replace('method1', '')).decision, 'Review')
  assert.equal(row(a, a.replace(',M,', ',other,')).decision, 'Keep separate')
  assert.equal(row(a, b.replace(',NA,', ',-999,')).decision, 'Review')
  const incomplete = reviewDictionaries([
    input('a', 'field,unit\nmarker,m'),
    input('b', 'column,units\nmarker,cm'),
  ])
  assert.equal(incomplete.dictionaryReview.rows[0].decision, 'Review')
})
test('symmetric ambiguity, missing counterparts and repeated fields are explicit', () => {
  const pair = b + '\n' + b.replace('test', 'alternate')
  assert.equal(row(a, pair).decision, 'Review')
  assert.deepEqual(
    review(pair, a).rows.map((r) => r.decision),
    ['Review', 'Review'],
  )
  assert.deepEqual(
    review(a, b.replace(',M,', ',X,')).rows.map((r) => r.decision),
    ['Unmatched', 'Unmatched'],
  )
  assert.throws(() => review(a + '\n' + a), /distinct field/)
  assert.throws(
    () =>
      reviewDictionaries([input('a', 'name,time\nprivate,12'), input('b', 'name,time\nother,9')]),
    /two dictionaries/,
  )
})
test('category proposals require a one-to-one codebook and check actual values without revealing rows', () => {
  const x = 'event,E,,binary,day 90,registry,,NA,,0=No|1=Yes'
  const y = 'status,E,,categorical,day 90,registry,,NA,,0=Yes|1=No'
  assert.match(row(x, y).action, /0 → 1 \(Yes\), 1 → 0 \(No\)/)
  assert.equal(row(x, y.replace('No', 'Yes')).decision, 'Review')
  assert.equal(row(x, y.replace('No', 'Pending')).decision, 'Keep separate')
  assert.equal(row(x, y.replace(',NA,', ',0,')).decision, 'Keep separate')
  const r = row(
    x,
    y,
    input('c', 'event,id\n0,100\n1,200'),
    input('d', 'status,id\nNA,300\nconfidential,400'),
  )
  assert.equal(r.decision, 'Review')
  assert.match(r.checks, /B 1\/2 missing, 1 invalid/)
  assert.doesNotMatch(JSON.stringify(r), /confidential|400/)
})
test('verify hashes, coverage and spreadsheet-safe mappings', () => {
  const c = input('c', 'marker\n1\nNA'),
    d = input('d', 'test\n<0.2')
  assert.equal(row(a, b, c, d).decision, 'Review')
  assert.throws(() => row(a, b, d, c), /No exact/)
  d.pin.sha256 = '0'.repeat(64)
  assert.throws(() => row(a, b, c, d), /versions/)
  assert.match(mappingCsv(review(a.replace('marker', '=x'), b)), /"'=x"/)
})
test('only the latest review of the exact pair governs validation, including a third cohort', () => {
  const left = input('c', 'marker\n12'),
    right = input('d', 'marker\n1')
  const mismatch = review(a, a.replace('mg/L', 'mg/dL'), left, right)
  const aligned = review(a, a, left, right)
  const table = left.table,
    plan = { outcome: 0, predictors: [], external: right.pin.sha256 }
  assert.throws(() => checkReviewedFactors([mismatch], table, plan), /Scoring paused/)
  assert.throws(
    () => checkReviewedFactors([mismatch], right.table, { ...plan, external: table.sha256 }),
    /Scoring paused/,
  )
  checkReviewedFactors([mismatch, aligned], table, plan)
  checkReviewedFactors([mismatch], table, { ...plan, external: 'e'.repeat(64) })
  assert.throws(
    () =>
      checkReviewedFactors([aligned, mismatch], table, {
        ...plan,
        external: 'e'.repeat(64),
        transport: plan.external,
      }),
    /Scoring paused/,
  )
})
