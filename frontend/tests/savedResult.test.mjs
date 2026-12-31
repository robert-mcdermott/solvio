import assert from 'node:assert/strict'
import test from 'node:test'
import { fileAt, fileName, freeName, placesFor, savedAs, sources } from '../src/savedResult.ts'

const file = (name, folder = '', project = null, made) => ({
  id: name + folder + project, name, folder, project, mention: '@mine/' + name,
  versions: [
    { id: 'new', number: 2 },
    { id: 'old', number: 1, ...(made ? { made } : {}) },
  ],
})
const made = { turn: 't1', file: 'means.csv' }
const data = {
  files: [
    file('means.csv', 'Results', null, made),
    file('means 2.csv', 'Results'),
    file('means.csv', '', 'p1'),
  ],
  folders: [
    { project: null, path: 'Results' },
    { project: null, path: 'Raw' },
    { project: 'p1', path: 'Week 1' },
  ],
}

test('a title becomes a name that the library accepts', () => {
  assert.equal(fileName('means.csv'), 'means.csv')
  assert.equal(fileName('Does it work? β-blockers: a test', '.pdf'), 'Does it work β-blockers a test.pdf')
  assert.equal(fileName('Trial.', '.docx'), 'Trial.docx')
  assert.equal(fileName('???', '.pdf'), 'result.pdf')
  assert.equal(fileName('Report.PDF', '.pdf'), 'Report.pdf')
  assert.equal(fileName('-(x) y', '.csv'), 'x) y.csv')
  assert.ok(fileName('word '.repeat(60), '.docx').length < 100)
})

test('the space of the chat goes first, with its results', () => {
  const spaces = [
    { project: null, title: 'My files' },
    { project: 'p1', title: 'Trial' },
  ]
  assert.deepEqual(placesFor(data, spaces, 'p1').map((p) => p.label), [
    'Trial / Results', 'Trial', 'Trial / Week 1', 'My files / Results', 'My files', 'My files / Raw',
  ])
  assert.equal(placesFor(data, spaces, null)[0].label, 'My files / Results')
  assert.equal(placesFor(data, spaces, 'gone')[0].label, 'My files / Results')
})

test('another result of the same name gets a free one', () => {
  const place = { project: null, folder: 'Results' }
  assert.equal(freeName(data, place, 'means.csv'), 'means 3.csv')
  assert.equal(freeName(data, place, 'plot.png'), 'plot.png')
  assert.equal(freeName(data, { project: null, folder: '' }, 'means.csv'), 'means.csv')
  assert.equal(fileAt(data, place, 'means.csv').versions[0].number, 2)
  assert.equal(fileAt(data, place, 'other.csv'), undefined)
})

test('a result that was saved before is found, also under a later version', () => {
  assert.deepEqual(savedAs(data, made).map((f) => f.folder), ['Results'])
  assert.deepEqual(savedAs(data, { turn: 't2', file: 'means.csv' }), [])
  assert.deepEqual(savedAs(data, { turn: 't1', file: 'plot.png' }), [])
})

test('only the files that everything started from are listed as sources', () => {
  const trial = { name: 'trial.csv', sha256: 'a', version: 'v1' }
  const found = sources([
    { inputs: [{ name: 'people.csv', sha256: 'b', made: { turn: 't0', file: 'people.csv' } }] },
    { inputs: [trial, { name: 'notes.csv', sha256: 'c' }] },
    { inputs: [trial] },
  ])
  assert.deepEqual(found.map((i) => i.name), ['trial.csv', 'notes.csv'])
})
