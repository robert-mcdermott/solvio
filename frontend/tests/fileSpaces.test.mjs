import assert from 'node:assert/strict'
import test from 'node:test'
import {
  askProblem,
  firstRows,
  kindOf,
  listed,
  otherFiles,
  sizeText,
  spaceOf,
  subfolders,
  spaceLimit,
  usedBytes,
} from '../src/fileSpaces.ts'
import { reference, referenceChoices } from '../src/fileReferences.ts'
import { uploadLibraryFiles } from '../src/libraryUpload.ts'

let id = 0
const file = (mention, project = null, extra = {}) => {
  const [space, ...path] = mention.slice(1).split('/').map(decodeURIComponent)
  return {
    id: 'f' + ++id,
    project,
    mention,
    space,
    name: path.at(-1),
    folder: path.slice(0, -1).join('/'),
    versions: [{ id: 'v' + id, number: 1, size: 100 * id, sha256: 's' + id, created: '2026-12-0' + id }],
    ...extra,
  }
}
const files = [
  file('@lab/sleep.csv', null, { by: 'zoe', columns: ['age', 'hours'] }),
  file('@lab/Base/a.csv', null, { by: 'ana' }),
  file('@lab/Base/Week%201/b.png'),
  file('@lab/Baseline/c.csv'),
  file('@trial/Base/a.csv', 'p1', { description: 'Hours asleep' }),
  file('@other/x.h5ad', 'p2'),
]
const data = {
  files,
  folders: ['Base', 'Base/Week 1', 'Baseline', 'Empty'].map((path) => ({ project: null, path }))
    .concat({ project: 'p1', path: 'Base' }),
  quota: 1000,
  maxSize: 500,
  write: true,
  delete: true,
}
const view = { project: null, path: '', query: '', kind: '', sort: { by: 'name', down: false } }
const names = (v) => listed(data, { ...view, ...v }).map((f) => f.mention)

test('a folder lists its own files, and counts those in the folders below it', () => {
  assert.deepEqual(names({}), ['@lab/sleep.csv'])
  assert.deepEqual(names({ path: 'Base' }), ['@lab/Base/a.csv'])
  assert.deepEqual(subfolders(data, null, ''), [
    { path: 'Base', name: 'Base', count: 2 },
    { path: 'Baseline', name: 'Baseline', count: 1 },
    { path: 'Empty', name: 'Empty', count: 0 },
  ])
  assert.deepEqual(subfolders(data, null, 'Base'), [{ path: 'Base/Week 1', name: 'Week 1', count: 1 }])
  assert.deepEqual(subfolders(data, 'p2', ''), [])
})

test('a search looks at names, descriptions, columns and folders in every space', () => {
  assert.deepEqual(names({ query: 'hours' }), ['@trial/Base/a.csv', '@lab/sleep.csv'])
  assert.deepEqual(names({ query: 'week 1' }), ['@lab/Base/Week%201/b.png'])
  assert.deepEqual(names({ query: 'a.csv', kind: 'figure' }), [])
})

test('files are sorted by the chosen column', () => {
  const all = (by, down) => names({ query: 'csv', sort: { by, down } })
  assert.equal(all('size', true)[0], '@trial/Base/a.csv')
  assert.equal(all('changed', false)[0], '@lab/sleep.csv')
  assert.equal(all('added', true)[0], '@lab/sleep.csv')
})

test('one question uses a few files from one project', () => {
  const tables = files.filter((f) => f.name !== 'b.png')
  assert.equal(askProblem(tables.slice(0, 4)), undefined)
  assert.match(askProblem(tables.slice(3)), /one project/)
  assert.match(askProblem([...tables.slice(0, 4), ...tables.slice(0, 2)]), /up to 5/)
})

test('references keep their folder, and a bare name finds the file', () => {
  assert.equal(reference(files, '@lab/Base/a.csv'), files[1])
  assert.equal(reference(files, '@lab/a.csv'), undefined)
  assert.deepEqual(referenceChoices(files, '@a.csv').map((f) => f.mention), [
    '@lab/Base/a.csv',
    '@trial/Base/a.csv',
  ])
  assert.deepEqual(referenceChoices(files, '@lab/base').map((f) => f.mention).length, 3)
})

test('a file knows the space that new files beside it belong to', () => {
  assert.equal(spaceOf(files[0]), 'lab')
  assert.equal(spaceOf(files[4]), 'p1')
  assert.equal(spaceOf(file('@me/a.csv')), undefined)
})

test('an upload goes to the open folder, and a new version stays with its file', async () => {
  const sent = []
  const run = (options) =>
    uploadLibraryFiles({
      data,
      folder: null,
      lab: true,
      stopped: () => false,
      progress: () => {},
      saved: () => {},
      send: async (form) => {
        sent.push(Object.fromEntries([...form].filter(([k]) => k !== 'file')))
        return data
      },
      ...options,
    })
  const a = new File(['x'], 'a.csv')
  // The same name in another folder is another file.
  assert.equal((await run({ files: [a], path: 'Baseline' })).saved, 1)
  assert.match((await run({ files: [a], path: 'Base' })).failures[0], /Already saved here/)
  assert.equal((await run({ files: [a], previous: files[1] })).saved, 1)
  assert.equal((await run({ files: [a], folder: 'p1' })).saved, 1)
  assert.equal((await run({ files: [a], lab: false })).saved, 1)
  assert.deepEqual(sent, [
    { project: 'lab', folder: 'Baseline' },
    { project: 'lab', folder: 'Base', previous: files[1].versions[0].id },
    { project: 'p1' },
    {},
  ])
})

test('a preview reads quoted cells and stops at the limit', () => {
  assert.deepEqual(firstRows('a,b\r\n"x, ""y""","1\n2"\n\n3,4', 9), [
    ['a', 'b'],
    ['x, "y"', '1\n2'],
    ['3', '4'],
  ])
  assert.deepEqual(firstRows('a\n1\n2\n3\n', 2), [['a'], ['1']])
  assert.deepEqual(firstRows('', 2), [])
})

test('kinds and sizes', () => {
  assert.deepEqual(['a.csv.gz', 'b.XLSX', 'c.h5ad', 'd.PNG', 'e.docx'].map(kindOf), [
    'table', 'table', 'cells', 'figure', 'other',
  ])
  assert.deepEqual([12, 2000, 5e6, 3e9].map(sizeText), ['12 B', '2 KiB', '4.8 MiB', '2.8 GiB'])
  const data = {
    quota: 1000,
    projectQuota: 5000,
    used: [{ project: null, size: 300 }, { project: 'p1', size: 40 }],
  }
  assert.deepEqual([null, 'p1', 'p2'].map((p) => usedBytes(data, p)), [300, 40, 0])
  assert.deepEqual([null, 'p1'].map((p) => spaceLimit(data, p)), [1000, 5000])
})

test('other files are those that a program can read where the chat can find them', () => {
  const names = (project, versions = []) => otherFiles(data, project, versions).map((f) => f.mention)
  assert.deepEqual(names(undefined), ['@lab/sleep.csv', '@lab/Base/a.csv', '@lab/Baseline/c.csv'])
  assert.deepEqual(names('p1').at(-1), '@trial/Base/a.csv')
  assert.deepEqual(names('p2').at(-1), '@other/x.h5ad')
  const attached = files[0].versions[0].id
  assert.deepEqual(names(undefined, [attached, undefined]), ['@lab/Base/a.csv', '@lab/Baseline/c.csv'])
  const book = { ...data, files: [file('@lab/book.xlsx')] }
  assert.deepEqual(otherFiles(book, undefined, []), [])
})
