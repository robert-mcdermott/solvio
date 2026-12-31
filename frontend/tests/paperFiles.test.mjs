import assert from 'node:assert/strict'
import test from 'node:test'
import { fileNames, isPdf, numbered, papersFor, papersIn, paperRequest } from '../src/paperFiles.ts'
import { addPdf } from '../src/paperUpload.ts'
import { askProblem, kindOf } from '../src/fileSpaces.ts'
import { referenceChoices } from '../src/fileReferences.ts'

let id = 0
const file = (mention, project = null, versions = 1, more = {}) => ({
  id: 'f' + ++id,
  project,
  mention,
  folder: decodeURIComponent(mention.split('/').slice(1, -1).join('/')),
  name: decodeURIComponent(mention.split('/').at(-1)),
  versions: Array.from({ length: versions }, (_, i) => ({ id: 'v' + id + '.' + (versions - i), number: versions - i, size: 100 })),
  ...more,
})
const trial = file('@me/Papers/trial.pdf', null, 2, { paper: { state: 'ready', pages: 9, title: 'Evening messages for shift workers' } })
const nurses = file('@me/Papers/night%20nurses.pdf', null, 1, { paper: { state: 'ready', pages: 1 } })
const scan = file('@me/scan.pdf', null, 1, { paper: { state: 'failed', pages: null, problem: 'This PDF has no text.' } })
const table = file('@me/trial.csv')
const inside = file('@study/draft.pdf', 'p1')
const other = file('@other/draft.pdf', 'p2')
const library = { files: [trial, nurses, scan, table, inside, other] }
const names = (found) => found?.map((f) => f.name + ' v' + f.versions[0].number)

test('a message that names PDFs asks about them, in their versions', () => {
  assert.ok(isPdf('Main.PDF') && !isPdf('a.pdf.csv'))
  assert.deepEqual(names(paperRequest('What does @me/Papers/trial.pdf show?', library)), ['trial.pdf v2'])
  assert.deepEqual(
    names(paperRequest('Compare (@me/Papers/trial.pdf#v1) with @me/Papers/night%20nurses.pdf.', library)),
    ['trial.pdf v1', 'night nurses.pdf v1'],
  )
  assert.equal(papersIn('@me/scan.pdf and @me/scan.pdf', library.files).length, 1)
  assert.equal(paperRequest('Compare arms in @me/trial.csv', library), undefined)
  // These go the usual way, which says that the name isn't clear or the file isn't there.
  assert.equal(paperRequest('@me/scan.pdf and @me/gone.pdf', library), undefined)
  assert.equal(paperRequest('@me/scan.pdf and @trial.pdf', library), undefined)
  assert.throws(() => paperRequest('@me/scan.pdf and @me/trial.csv', library), /separate questions/)
})

test('PDFs stay in their project, and a question has at most five', () => {
  assert.throws(() => paperRequest('@study/draft.pdf?', library), /project/)
  assert.equal(paperRequest('@study/draft.pdf?', library, 'p1').length, 1)
  assert.equal(paperRequest('@study/draft.pdf?', library, undefined, true).length, 1)
  assert.throws(() => paperRequest('@study/draft.pdf @other/draft.pdf', library, undefined, true), /one project/)
  const many = Array.from({ length: 6 }, (_, i) => file('@me/' + i + '.pdf'))
  assert.throws(() => paperRequest(many.map((f) => f.mention).join(' '), { files: many }), /up to 5/)
  assert.match(askProblem(many), /up to 5/)
  assert.match(askProblem([trial, table]), /separate questions/)
  assert.equal(askProblem([trial, nurses]), undefined)
  assert.equal(kindOf('a.pdf'), 'paper')
})

test('a follow-up keeps the PDFs, and a new one replaces them unless it compares', () => {
  const kept = papersFor('', [trial])
  assert.deepEqual(kept, [{ version: trial.versions[0].id, file: 'trial.pdf', number: 2, pages: 9, project: null }])
  const read = (text, files) => papersFor(text, files, kept).map((p) => p.file)
  assert.deepEqual(read('Who paid for it?', []), ['trial.pdf'])
  assert.deepEqual(read('What does this show?', [nurses]), ['night nurses.pdf'])
  assert.deepEqual(read('Compare it with this one', [nurses]), ['trial.pdf', 'night nurses.pdf'])
  assert.equal(papersFor('x', [scan])[0].problem, 'This PDF has no text.')
})

test('names and numbers read as a sentence', () => {
  assert.equal(fileNames(papersFor('', [trial, nurses, scan])), 'trial.pdf (9 pages), night nurses.pdf (1 page) and scan.pdf')
  assert.equal(numbered([5]), 'paper 5')
  assert.equal(numbered([5, 2, 3]), 'papers 2, 3 and 5')
})

test('a paper is found by its title', () => {
  assert.deepEqual(names(referenceChoices(library.files, '@shift')), ['trial.pdf v2'])
})

const blob = (name, size = 100) => new File([new Uint8Array(size)], name, { type: 'application/pdf' })
function space(files, options = {}) {
  const sent = []
  const receivers = new Set()
  const readers = new Set()
  const uploads = []
  const state = { write: true, maxSize: 1e9, files }
  return {
    sent, receivers, readers, uploads, state,
    options: {
      project: null,
      lab: false,
      files: async () => state,
      send: async (form) => {
        sent.push(Object.fromEntries(form))
        const at = form.get('project')
        state.files = [...state.files, {
          ...file('@me/Papers/' + encodeURIComponent(form.get('file').name)),
          project: at && at !== 'lab' ? at : null,
        }]
        return state
      },
      background: (f, place) => sent.push({ file: f, ...place }),
      received: (receive) => {
        receivers.add(receive)
        return () => receivers.delete(receive)
      },
      unfinished: () => uploads,
      subscribe: (read) => {
        readers.add(read)
        return () => readers.delete(read)
      },
      ...options,
    },
  }
}

test('an added PDF goes to the folder for papers', async () => {
  const mine = space([])
  assert.equal(await addPdf({ ...mine.options, file: blob('main.pdf') }), mine.state.files[0].versions[0].id)
  assert.equal(mine.sent[0].folder, 'Papers')
  assert.ok(!('project' in mine.sent[0]))
  const lab = space([], { lab: true })
  await addPdf({ ...lab.options, file: blob('main.pdf') })
  assert.equal(lab.sent[0].project, 'lab')
  const project = space([], { lab: true, project: 'p1' })
  await addPdf({ ...project.options, file: blob('main.pdf') })
  assert.equal(project.sent[0].project, 'p1')
})

test('another paper with the same name gets its own name', async () => {
  const there = file('@me/Papers/main.pdf')
  const mine = space([there])
  assert.equal(await addPdf({ ...mine.options, file: blob('main.pdf', 100) }), there.versions[0].id)
  assert.equal(mine.sent.length, 0)
  await addPdf({ ...mine.options, file: blob('main.pdf', 90) })
  assert.equal(mine.sent[0].file.name, 'main 2.pdf')
})

test('a large PDF is sent in parts', async () => {
  const mine = space([])
  const adding = addPdf({ ...mine.options, file: blob('large.pdf', 17 * 1024 ** 2) })
  await new Promise((done) => setTimeout(done, 5))
  assert.equal(mine.sent[0].folder, 'Papers')
  const [receive] = mine.receivers
  receive({ ...mine.state, files: [] })
  const saved = file('@me/Papers/large.pdf')
  receive({ ...mine.state, files: [saved] })
  assert.equal(await adding, saved.versions[0].id)
  assert.equal(mine.receivers.size, 0)
})

test('a large PDF that fails or is canceled says so', async () => {
  const large = blob('large.pdf', 17 * 1024 ** 2)
  const item = { name: 'large.pdf', size: large.size, folder: 'Papers', space: undefined, state: 'sending' }
  const tell = (mine) => mine.readers.forEach((read) => read())
  const start = async () => {
    const mine = space([])
    const adding = addPdf({ ...mine.options, file: large })
    await new Promise((done) => setTimeout(done, 5))
    mine.uploads.push({ ...item })
    tell(mine)
    return { mine, adding }
  }
  const full = await start()
  full.mine.uploads[0] = { ...item, state: 'failed', message: 'Your space is full.' }
  tell(full.mine)
  await assert.rejects(full.adding, /space is full/)
  assert.equal(full.mine.receivers.size + full.mine.readers.size, 0)
  const canceled = await start()
  canceled.mine.uploads.pop()
  tell(canceled.mine)
  await assert.rejects(canceled.adding, /canceled/)
  // A complete upload leaves the list just before the file arrives.
  const complete = await start()
  complete.mine.uploads.pop()
  tell(complete.mine)
  const saved = file('@me/Papers/large.pdf')
  complete.mine.receivers.forEach((receive) => receive({ ...complete.mine.state, files: [saved] }))
  assert.equal(await complete.adding, saved.versions[0].id)
})

test('what can not be added says why', async () => {
  const mine = space([])
  await assert.rejects(addPdf({ ...mine.options, file: blob('notes.docx') }), /Choose a PDF/)
  await assert.rejects(addPdf({ ...mine.options, file: blob('empty.pdf', 0) }), /empty/)
  mine.state.maxSize = 50
  await assert.rejects(addPdf({ ...mine.options, file: blob('a.pdf') }), /limit/)
  mine.state.write = false
  await assert.rejects(addPdf({ ...mine.options, file: blob('a.pdf') }), /not add/)
})
