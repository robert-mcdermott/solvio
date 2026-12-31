import assert from 'node:assert/strict'
import test from 'node:test'
import {
  isPicture,
  limits,
  listNames,
  namesPicture,
  pictureRequest,
  picturesFor,
  picturesIn,
  staysOnPicture,
} from '../src/pictures.ts'
import { askProblem } from '../src/fileSpaces.ts'

let id = 0
const file = (mention, project = null, versions = 1) => ({
  id: 'f' + ++id,
  project,
  mention,
  name: decodeURIComponent(mention.split('/').at(-1)),
  versions: Array.from({ length: versions }, (_, i) => ({ id: 'v' + id + '.' + (versions - i), number: versions - i, size: 100 })),
})
const cells = file('@me/cells.png', null, 2)
const gel = file('@me/Blots/Week%201/gel.tiff')
const table = file('@me/trial.csv')
const inside = file('@trial/scan.jpg', 'p1')
const other = file('@other/scan.jpg', 'p2')
const library = { files: [cells, gel, table, inside, other] }
const names = (found) => found?.map((f) => f.name + ' v' + f.versions[0].number)
const tools = ['PubMed', 'ClinicalTrials.gov', 'Web search', 'UniProt']

test('a message that names a picture asks about it, in its version', () => {
  assert.deepEqual(names(pictureRequest('@me/cells.png what does this show?', library)), ['cells.png v2'])
  assert.deepEqual(
    names(pictureRequest('Compare (@me/cells.png#v1) with @me/Blots/Week%201/gel.tiff.', library)),
    ['cells.png v1', 'gel.tiff v1'],
  )
  assert.equal(picturesIn('@me/cells.png and @me/cells.png', library.files).length, 1)
  assert.equal(pictureRequest('Compare arms in @me/trial.csv', library), undefined)
  // These go the usual way, which says that the name isn't clear or the file isn't there.
  assert.equal(pictureRequest('@me/cells.png and @me/gone.png', library), undefined)
  assert.equal(pictureRequest('@me/cells.png and @gel.tiff', library), undefined)
  assert.throws(() => pictureRequest('@me/cells.png and @me/trial.csv', library), /separate questions/)
})

test('pictures stay in their project', () => {
  assert.throws(() => pictureRequest('@trial/scan.jpg?', library), /project/)
  assert.equal(pictureRequest('@trial/scan.jpg?', library, 'p1').length, 1)
  assert.equal(pictureRequest('@trial/scan.jpg?', library, undefined, true).length, 1)
  assert.throws(() => pictureRequest('@trial/scan.jpg @other/scan.jpg', library, undefined, true), /one project/)
  const many = Array.from({ length: 5 }, (_, i) => file('@me/' + i + '.png'))
  assert.throws(() => pictureRequest(many.map((f) => f.mention).join(' '), { files: many }), /up to 4/)
})

test('a follow-up keeps the pictures, and a new one replaces them unless it compares', () => {
  const kept = picturesFor('', [cells])
  assert.deepEqual(kept, [{ version: 'v1.2', name: 'cells.png', number: 2, project: null }])
  const seen = (text, files) => picturesFor(text, files, kept).map((p) => p.name)
  assert.deepEqual(seen('How many are dividing?', []), ['cells.png'])
  assert.deepEqual(seen('Which lanes have bands?', [gel]), ['gel.tiff'])
  assert.deepEqual(seen('How does it differ from this one?', [gel]), ['cells.png', 'gel.tiff'])
  assert.deepEqual(seen('Compare it with itself', [cells]), ['cells.png'])
  const four = Array.from({ length: 4 }, (_, i) => file('@me/' + i + '.png'))
  assert.equal(picturesFor('Compare all of them', four, kept).length, 4)
})

test('a request to look something up is not about the picture', () => {
  for (const text of ['', 'How many cells are dividing?', 'Are the nuclei enlarged?', 'What evidence in it supports that?', 'Describe the upper left'])
    assert.equal(staysOnPicture(text, tools), true, text)
  for (const text of ['Find papers about tubular adenoma', 'Search PubMed for crypt structure', 'Are there clinical trials recruiting?', '/investigate crypts', 'What does UniProt say about MUC2?'])
    assert.equal(staysOnPicture(text, tools), false, text)
})

test('names, notes and the Files page follow the same rules', () => {
  for (const name of ['a.png', 'A.JPEG', 'b.tif', 'c.webp', 'd.bmp', 'e.gif']) assert.ok(isPicture(name))
  for (const name of ['a.svg', 'a.png.csv', 'png', 'a.pdf']) assert.ok(!isPicture(name))
  assert.ok(namesPicture('See @me/a%20b.png.') && namesPicture('@cells.tif#v2 what?'))
  assert.ok(!namesPicture('cells.png') && !namesPicture('@me/a.csv'))
  assert.equal(listNames([{ name: 'a' }]), 'a')
  assert.equal(listNames([{ name: 'a' }, { name: 'b' }, { name: 'c' }]), 'a, b and c')
  const shown = { width: 4000, height: 3000, sent: [2000, 1500], frames: 12, stretched: true }
  assert.deepEqual(limits(shown), [
    'Reduced from 4,000 × 3,000 to 2,000 × 1,500 pixels',
    'First of 12 images in this file',
    'Brightness spread over the full range',
  ])
  assert.deepEqual(limits({ width: 9, height: 9, sent: [9, 9], frames: 1 }), [])
  assert.match(askProblem([cells, table]), /separate questions/)
  assert.equal(askProblem([cells, gel]), undefined)
})
