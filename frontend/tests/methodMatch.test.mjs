import assert from 'node:assert/strict'
import test from 'node:test'
import { complete, entries, match, matchValues, readColumns, relevance, suggest, untested } from '../src/methodMatch.ts'

const input = {
  name: 'trial.csv',
  about: 'One row per participant',
  columns: [
    { name: 'arm', about: 'Treatment arm', type: 'text', values: ['treated', 'control'] },
    { name: 'change', about: 'Change from baseline', type: 'number' },
  ],
}
const method = (extra = {}) => ({
  id: 'a',
  name: 'Welch comparison of two arms',
  question: 'Does the change differ between two arms?',
  state: 'approved',
  inputs: [input],
  can: ['run'],
  ...extra,
})
const table = (text, name = 'x.csv') => readColumns(new File([text], name))

test('a file with the same columns fits without questions', async () => {
  const t = await table('id,Arm,change\n1,Treated,2\n2,control,3\n')
  const m = match(input, t)
  assert.deepEqual(m, {
    columns: { arm: 'Arm', change: 'change' },
    values: { arm: { treated: 'Treated', control: 'control' } },
  })
  assert.ok(complete(input, m))
})

test('other names wait for a choice', async () => {
  const t = await table('id;Group;delta\n1;drug;2\n2;placebo;3\n')
  assert.deepEqual(t.columns, ['id', 'Group', 'delta'])
  const m = match(input, t)
  assert.deepEqual(m, { columns: { arm: '', change: '' }, values: {} })
  assert.ok(!complete(input, m))
  const chosen = { columns: { arm: 'Group', change: 'delta' }, values: { arm: matchValues(input.columns[0], t, 'Group') } }
  assert.deepEqual(chosen.values.arm, { treated: '', control: '' })
  assert.ok(!complete(input, chosen))
  chosen.values.arm = { treated: 'drug', control: 'placebo' }
  assert.ok(complete(input, chosen))
  // One column can't stand in for two.
  assert.ok(!complete(input, { ...chosen, columns: { arm: 'Group', change: 'Group' } }))
  assert.deepEqual(entries(t, 'Group'), ['drug', 'placebo'])
})

test('numbers that are written differently are the same entry', async () => {
  const dose = { name: 'dose', about: '', type: 'number', values: ['1', '10'] }
  const t = await table('dose\n1.0\n10\n')
  assert.deepEqual(matchValues(dose, t, 'dose'), { 1: '1.0', 10: '10' })
})

test('entries that differ only in case are not merged', async () => {
  const geno = { name: 'geno', about: '', type: 'text', values: ['BB', 'WT'] }
  const t = await table('geno\nWT\nBB\nBb\nbb\nNA\n')
  const values = matchValues(geno, t, 'geno')
  assert.deepEqual(values, { BB: 'BB', WT: 'WT' })
  const found = { columns: { geno: 'geno' }, values: { geno: values } }
  assert.deepEqual(untested({ columns: [geno] }, found, t), ['geno: bb, Bb'])
  // Two spellings and no exact one leave the choice to the researcher.
  assert.equal(matchValues(geno, await table('geno\nWT\nBb\nbb\n'), 'geno').BB, '')
})

test('a third group keeps a method from being suggested, and one entry fills one group', async () => {
  const asked = 'Is the change different between the two arms?'
  const third = await table('arm,change\ntreated,2\ncontrol,3\nplacebo,4\n')
  assert.equal(suggest(asked, [third], [method()]), undefined)
  // A program that reads its two groups from the file has no names to compare.
  const two = { ...input, columns: [{ name: 'arm', about: '', type: 'text', groups: 2 }] }
  assert.deepEqual(untested(two, match(two, third), third), ['3 groups under arm'])
  // An untreated group can be called none. Among numbers, none is a blank.
  const dose = { ...input, columns: [{ name: 'dose', about: '', type: 'text', groups: 2 }] }
  const words = await table('dose\nnone\nlow\nhigh\nNA\n')
  assert.deepEqual(untested(dose, match(dose, words), words), ['3 groups under dose'])
  const numbers = await table('dose\nnone\n1\n2\n')
  assert.deepEqual(untested(dose, match(dose, numbers), numbers), [])
  const both = { columns: { arm: 'arm', change: 'change' }, values: { arm: { treated: 'placebo', control: 'placebo' } } }
  assert.ok(!complete(input, both))
})

test('two columns that read alike are not guessed', async () => {
  const t = await table('Arm,ARM,change\ntreated,control,1\ncontrol,treated,2\n')
  assert.equal(match(input, t).columns.arm, '')
})

test('a method is suggested only for its question and its columns', async () => {
  const fits = await table('arm,change\ntreated,2\ncontrol,3\n')
  const other = await table('group,change\ntreated,2\ncontrol,3\n')
  const asked = 'Is the change different between the two arms?'
  assert.equal(suggest(asked, [fits], [method()])?.id, 'a')
  assert.equal(suggest(asked, [other], [method()]), undefined)
  assert.equal(suggest('Plot survival by site', [fits], [method()]), undefined)
  assert.equal(suggest(asked, [fits, fits], [method()]), undefined)
  assert.equal(suggest(asked, [fits], [method({ can: [] })]), undefined)
  // A reviewed method comes before an unreviewed one.
  const both = [method({ id: 'b', state: 'proposed' }), method()]
  assert.equal(suggest(asked, [fits], both)?.id, 'a')
})

test('one shared word is not the same question', () => {
  assert.equal(relevance('Does change follow a normal distribution?', method()), 0)
  assert.ok(relevance('Do arms differ in change?', method()) >= 0.5)
})
