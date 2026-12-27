import assert from 'node:assert/strict'
import test from 'node:test'
import { builtInReference } from '../src/builtInReference.ts'
import { parseTable } from '../src/dataset.ts'

// Ten people in two arms. The means are 3 and 6, so the difference is 3.
const arms = {
  ...parseTable(
    'id,arm,crp,age\n' +
      [1, 2, 3, 4, 5].map((v, i) => `a${i},control,${v},${40 + 3 * i}`).join('\n') +
      '\n' +
      [4, 5, 6, 7, 8].map((v, i) => `b${i},treated,${v},${41 + 2 * i}`).join('\n'),
    ',',
  ),
  delimiter: ',',
  name: 'arms.csv',
  sha256: 'e'.repeat(64),
}

test('a group comparison gives the difference and its interval', async () => {
  const found = await builtInReference(arms, 'Compare crp by arm')
  assert.ok(found)
  assert.match(found.name, /in mean crp$/)
  assert.equal(Math.abs(found.value), 3)
  // The order of the name has to match the sign.
  assert.equal(found.name.startsWith('treated minus control'), found.value > 0)
  assert.ok(found.low < found.value && found.value < found.high)
  // Standard error 1 with 8 degrees of freedom: t = 3, p = 0.0171.
  assert.ok(Math.abs(found.p - 0.01707) < 0.0001)
  assert.equal(found.null, 0)
  assert.deepEqual(found.missing, [])
})

test('parts the built-in method leaves out are named', async () => {
  const found = await builtInReference(arms, 'Compare crp by arm using a Bayesian model')
  assert.ok(found)
  assert.equal(Math.abs(found.value), 3)
  assert.match(found.missing.join(' '), /bayesian/i)
})

test('a correlation gives Pearson r', async () => {
  const found = await builtInReference(arms, 'Is age correlated with crp?')
  assert.equal(found?.name, 'Pearson r')
  assert.ok(found.value > 0 && found.value <= 1)
})

test('no reference where nothing built in comes close', async () => {
  for (const question of [
    'What is a good journal for this?',
    'Compare missing_column by arm',
    'Summarize the file',
    '',
  ])
    assert.equal(await builtInReference(arms, question), undefined, question)
  // A table without a fingerprint can't be recalculated.
  assert.equal(await builtInReference({ ...arms, sha256: undefined }, 'Compare crp by arm'), undefined)
})
