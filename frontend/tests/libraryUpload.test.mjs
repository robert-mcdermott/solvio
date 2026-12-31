import assert from 'node:assert/strict'
import test from 'node:test'
import { uploadLibraryFiles } from '../src/libraryUpload.ts'

const saved = { name: 'a.csv', project: 'lab', versions: [{ id: 'pinned' }] }
const data = { files: [saved], write: true, maxSize: 128 }
const file = (name) => new File(['data'], name)
function batch(names, overrides = {}) {
  return {
    data,
    folder: 'lab',
    files: names.map(file),
    stopped: () => false,
    saved: () => {},
    progress: () => {},
    send: async () => {
      throw Error('unexpected upload')
    },
    ...overrides,
  }
}

test('skips existing names, ambiguous pairs, empty and oversized files without blocking other uploads', async () => {
  const sent = []
  const options = batch(['a.csv', 'b.csv', 'c.csv', 'b.csv'], {
    send: async (form) => {
      sent.push([form.get('file').name, form.get('project'), form.has('previous')])
      return data
    },
  })
  options.files.push(new File([], 'empty.tsv'), new File(['x'.repeat(129)], 'large.tsv'))
  const result = await uploadLibraryFiles(options)
  assert.equal(result.failures.length, 5)
  assert.equal(result.remaining, 0)
  assert.equal(result.saved, 1)
  assert.deepEqual(sent, [['c.csv', 'lab', false]])
})

test('only an explicit single-file replacement sends the expected version in the same scope', async () => {
  const sent = []
  const replacement = {
    previous: saved,
    send: async (form) => {
      sent.push([form.get('file').name, form.get('previous')])
      return data
    },
  }
  await uploadLibraryFiles(batch(['a.csv', 'b.csv'], replacement))
  await uploadLibraryFiles(batch(['a.csv'], { ...replacement, folder: null }))
  await uploadLibraryFiles(batch(['b.csv'], replacement))
  await uploadLibraryFiles(batch(['a.csv'], replacement))
  assert.deepEqual(sent, [['a.csv', 'pinned']])
})

test('sends one at a time and stops at a workspace change or interrupted connection', async () => {
  for (const reason of [403, 404, 503, undefined, 'stop']) {
    const sent = []
    const updated = []
    const result = await uploadLibraryFiles(
      batch(['a.csv', 'b.csv', 'c.csv'], {
        folder: null,
        stopped: () => reason === 'stop' && updated.length > 0,
        send: async (form) => {
          assert.equal(form.has('project'), false)
          sent.push(form.get('file').name)
          if (sent.length > 1) throw Object.assign(Error('interrupted'), { status: reason })
          return data
        },
        saved: (listing) => updated.push(listing),
      }),
    )
    assert.deepEqual(updated, [data])
    assert.deepEqual(sent, reason === 'stop' ? ['a.csv'] : ['a.csv', 'b.csv'])
    assert.equal(result.saved, 1)
    assert.equal(result.remaining, reason === 'stop' ? 2 : 1)
  }
})

test('a concurrent name conflict never triggers an overwrite or a retry', async () => {
  const sent = []
  const result = await uploadLibraryFiles(
    batch(['b.csv', 'c.csv'], {
      send: async (form) => {
        sent.push(form.get('file').name)
        if (sent.length === 1) throw Object.assign(Error('changed'), { status: 409 })
        return data
      },
    }),
  )
  assert.deepEqual(sent, ['b.csv', 'c.csv'])
  assert.deepEqual(result, { saved: 1, failures: ['b.csv · changed'], queued: 0, remaining: 0 })
})

test('a file that needs several requests goes to the background with its place', async () => {
  const large = []
  const big = (name) => Object.defineProperty(file(name), 'size', { value: 17 * 1024 ** 2 })
  const options = batch([], {
    data: { ...data, maxSize: 1024 ** 3 },
    files: [big('big.h5ad'), file('b.csv')],
    path: 'Baseline',
    lab: true,
    folder: null,
    send: async () => data,
    background: (f, place) => large.push([f.name, place.space, place.folder, place.previous]),
  })
  const result = await uploadLibraryFiles(options)
  assert.deepEqual(large, [['big.h5ad', 'lab', 'Baseline', undefined]])
  assert.deepEqual([result.saved, result.queued, result.remaining], [1, 1, 0])
  await uploadLibraryFiles({
    ...options,
    files: [big('a.csv')],
    folder: 'lab',
    previous: { ...saved, folder: '' },
    release: 'wave-2',
    background: (f, place) => large.push(place),
  })
  assert.deepEqual(large[1], {
    space: 'lab', folder: '', previous: 'pinned', release: 'wave-2',
  })
})
