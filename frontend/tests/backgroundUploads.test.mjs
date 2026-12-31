import assert from 'node:assert/strict'
import test from 'node:test'
import { timeLeft, unsent, Uploads } from '../src/backgroundUploads.ts'

const error = (status, message = 'Problem') => Object.assign(Error(message), { status })
const place = { folder: 'Baseline' }
const file = (name = 'large.h5ad', size = 10, lastModified = 5) =>
  new File(['x'.repeat(size)], name, { lastModified })
const tick = (n = 30) => new Promise((done) => setTimeout(done, n))

// A server that keeps parts of 4 bytes.
function server(overrides = {}) {
  const calls = []
  const stored = new Map()
  const files = []
  const state = (u) => {
    const count = Math.ceil(u.size / 4)
    const missing = Array.from({ length: count }, (_, i) => i + 1).filter((n) => !u.parts.has(n))
    return { ...u, received: u.size - missing.length * 4, missing }
  }
  const transport = {
    async start(details) {
      calls.push('start')
      const id = 'u' + (stored.size + 1)
      stored.set(id, { ...details, id, part: 4, project: null, parts: new Map() })
      return state(stored.get(id))
    },
    async state(id) {
      calls.push('state')
      if (!stored.has(id)) throw error(404)
      return state(stored.get(id))
    },
    async send(id, n, part, sent, signal) {
      signal.throwIfAborted()
      calls.push('part ' + n)
      stored.get(id).parts.set(n, await part.text())
      sent(part.size)
      return { received: 0 }
    },
    async finish(id, { previous }) {
      calls.push('finish' + (previous === undefined ? '' : ' ' + previous))
      if (!stored.has(id)) throw error(404)
      const u = stored.get(id)
      if (state(u).missing.length) return state(u)
      stored.delete(id)
      files.push({ name: u.name, project: null, folder: u.folder, versions: [{ id }] })
      return { files }
    },
    async cancel(id) {
      calls.push('cancel')
      stored.delete(id)
      return { files }
    },
    list: async () => ({ files }),
    ...overrides,
  }
  const uploads = new Uploads(transport, { now: () => Date.now(), wait: () => tick(1) })
  const received = []
  uploads.received((next, name) => name && received.push(name))
  return { calls, stored, files, transport, uploads, received }
}

test('files go up in parts, one after the other', async () => {
  const s = server()
  s.uploads.add(file(), place)
  s.uploads.add(file('second.csv', 3), place)
  assert.ok(unsent(s.uploads.snapshot()))
  await tick()
  assert.deepEqual(s.received, ['large.h5ad', 'second.csv'])
  assert.equal(s.uploads.snapshot().length, 0)
  assert.ok(s.calls.indexOf('part 3') < s.calls.lastIndexOf('start'))
})

test('a lost connection, a busy server and a repeated part do not lose anything', async () => {
  const problems = [error(0), Error('no status'), error(503)]
  const states = new Set()
  const s = server()
  const send = s.transport.send
  s.transport.send = async (...args) => {
    if (problems.length) throw problems.pop()
    return send(...args)
  }
  s.uploads.subscribe(() => states.add(s.uploads.snapshot()[0]?.state))
  s.uploads.add(file(), place)
  await tick(60)
  assert.deepEqual(s.received, ['large.h5ad'])
  assert.ok(states.has('offline') && states.has('checking'))
})

test('a server that keeps failing ends the upload with its message, and it can go on later', async () => {
  let broken = true
  const s = server()
  const send = s.transport.send
  s.transport.send = async (id, n, ...rest) => {
    if (broken && n === 2) throw error(507, 'The server is almost out of disk space.')
    return send(id, n, ...rest)
  }
  s.uploads.add(file(), place)
  await tick(120)
  const [item] = s.uploads.snapshot()
  assert.equal(item.state, 'failed')
  assert.match(item.message, /disk space/)
  broken = false
  s.uploads.resume(item.key)
  await tick()
  assert.deepEqual(s.received, ['large.h5ad'])
  // The parts that arrived before were not sent again.
  assert.equal(s.calls.filter((c) => c === 'part 1').length, 1)
})

test('a file that changed on the computer is not mixed with its earlier contents', async () => {
  const s = server({ send: async () => { throw error(0) } })
  const changed = file()
  changed.slice = () => ({ size: 4, arrayBuffer: async () => { throw Error('NotReadable') } })
  s.uploads.add(changed, place)
  await tick()
  assert.match(s.uploads.snapshot()[0].message, /changed or moved on your computer/)
})

test('pause stops sending, resume continues and cancel removes', async () => {
  const s = server()
  const held = []
  const send = s.transport.send
  s.transport.send = (id, n, part, sent, signal) =>
    n === 1 ? send(id, n, part, sent, signal) : new Promise((_, reject) => {
      held.push(n)
      signal.addEventListener('abort', () => reject(error(0)))
    })
  s.uploads.add(file(), place)
  s.uploads.add(file('second.csv', 3), place)
  await tick()
  const [first] = s.uploads.snapshot()
  s.uploads.pause(first.key)
  await tick()
  assert.deepEqual(held, [2, 3])
  // The next file goes on meanwhile.
  assert.deepEqual(s.received, ['second.csv'])
  assert.equal(s.uploads.snapshot()[0].state, 'paused')
  assert.ok(!unsent(s.uploads.snapshot()))
  s.transport.send = send
  s.uploads.resume(first.key)
  await tick()
  assert.deepEqual(s.received, ['second.csv', 'large.h5ad'])
  s.transport.send = () => new Promise(() => {})
  s.uploads.add(file('third.csv'), place)
  await tick()
  await s.uploads.cancel(s.uploads.snapshot()[0].key)
  assert.ok(s.calls.includes('cancel'))
  assert.equal(s.uploads.snapshot().length, 0)
  assert.equal(s.stored.size, 0)
})

test('canceling before the server answers leaves nothing reserved', async () => {
  const s = server()
  const start = s.transport.start
  s.transport.start = async (details) => {
    await tick(20)
    return start(details)
  }
  s.uploads.add(file(), place)
  s.uploads.add(file('second.csv', 3), place)
  await s.uploads.cancel(s.uploads.snapshot()[0].key)
  assert.ok(!s.calls.includes('cancel'))
  await tick(90)
  assert.equal(s.stored.size, 0)
  assert.deepEqual(s.received, ['second.csv'])
  assert.ok(s.calls.includes('cancel'))
})

test('an earlier visit continues only with the same file', async () => {
  const s = server()
  const parts = new Map([[1, 'xxxx']])
  const earlier = {
    id: 'old', name: 'large.h5ad', size: 10, modified: 5, folder: 'Baseline', project: null, part: 4,
    previous: '', release: null, received: 4, until: '2030-01-08', parts,
  }
  s.stored.set('old', earlier)
  s.uploads.adopt([earlier], 'lab')
  s.uploads.adopt([earlier], 'lab')
  const [item] = s.uploads.snapshot()
  assert.deepEqual([item.state, item.sent, item.space], ['paused', 4, 'lab'])
  assert.match(s.uploads.choose(item.key, file('large.h5ad', 10, 6)), /not the file/)
  assert.match(s.uploads.choose(item.key, file('large.h5ad', 11)), /not the file/)
  assert.equal(s.uploads.choose(item.key, file()), undefined)
  await tick()
  assert.deepEqual(s.received, ['large.h5ad'])
  assert.ok(!s.calls.includes('part 1') && !s.calls.includes('start'))
  // An upload that ended elsewhere leaves the list.
  s.uploads.adopt([{ ...earlier, id: 'other' }], 'lab')
  assert.equal(s.uploads.snapshot().length, 1)
  s.uploads.adopt([], 'lab')
  assert.equal(s.uploads.snapshot().length, 0)
})

test('choosing the same file with the upload button also continues it', async () => {
  const s = server()
  const earlier = {
    id: 'old', name: 'large.h5ad', size: 10, modified: 5, folder: 'Baseline', project: null, part: 4,
    previous: '', release: null, received: 4, until: '2030-01-08', parts: new Map([[1, 'xxxx']]),
  }
  s.stored.set('old', earlier)
  s.uploads.adopt([earlier])
  s.uploads.add(file(), place)
  await tick()
  assert.deepEqual(s.received, ['large.h5ad'])
  assert.ok(!s.calls.includes('start'))
})

test('a complete upload finishes without the file, even when the last answer was lost', async () => {
  const s = server()
  const complete = {
    id: 'old', name: 'large.h5ad', size: 4, modified: 5, folder: '', project: null, part: 4,
    previous: '', release: null, received: 4, until: '2030-01-08', parts: new Map([[1, 'xxxx']]),
  }
  s.stored.set('old', complete)
  const finish = s.transport.finish
  let lost = true
  s.transport.finish = async (...args) => {
    const answer = await finish(...args)
    if (lost) {
      lost = false
      throw error(0)
    }
    return answer
  }
  s.uploads.adopt([complete])
  await tick()
  assert.deepEqual(s.received, ['large.h5ad'])
  assert.equal(s.files.length, 1)
})

test('a name that was saved meanwhile needs a decision', async () => {
  const s = server()
  const finish = s.transport.finish
  s.transport.finish = async (id, details) => {
    if (details.previous !== 'theirs') throw error(409, 'This file changed.')
    return finish(id, details)
  }
  s.uploads.add(file(), place)
  await tick()
  const [item] = s.uploads.snapshot()
  assert.equal(item.state, 'changed')
  s.files.push({ name: 'large.h5ad', project: null, folder: 'Baseline', versions: [{ id: 'theirs' }] })
  await s.uploads.replace(item.key)
  await tick()
  assert.deepEqual(s.received, ['large.h5ad'])
})

test('a label that the file has already can be dropped', async () => {
  const s = server()
  const finish = s.transport.finish
  const asked = []
  s.transport.finish = async (id, details) => {
    asked.push(details)
    if (details.previous !== 'theirs') throw error(409, 'This file changed.')
    if (details.release !== null) throw error(422, 'This file already has a version in that release.')
    return finish(id, details)
  }
  s.uploads.add(file(), { ...place, previous: 'first', release: 'wave-2' })
  await tick()
  // The file has another name by now.
  s.files.push({ name: 'renamed.h5ad', project: null, folder: '', versions: [{ id: 'theirs' }, { id: 'first' }] })
  await s.uploads.replace(s.uploads.snapshot()[0].key)
  await tick()
  const [item] = s.uploads.snapshot()
  assert.deepEqual([item.state, item.message], ['labeled', 'This file already has a version in that release.'])
  await s.uploads.unlabel(item.key)
  await tick()
  assert.deepEqual(asked.at(-1), { previous: 'theirs', release: null })
  assert.deepEqual(s.received, ['large.h5ad'])
})

test('an upload follows its folder', async () => {
  const s = server()
  const stored = { id: 'u1', name: 'large.h5ad', size: 10, part: 4, project: null, folder: 'Raw', received: 0, missing: [1, 2, 3] }
  s.uploads.adopt([stored])
  s.uploads.adopt([{ ...stored, folder: 'Baseline' }])
  assert.deepEqual(s.uploads.snapshot().map((u) => u.folder), ['Baseline'])
})

test('a start that is refused shows why and can be dismissed', async () => {
  const s = server({ start: async () => { throw error(413, 'There is not enough space left here.') } })
  s.uploads.add(file(), place)
  await tick()
  const [item] = s.uploads.snapshot()
  assert.deepEqual([item.state, item.message], ['failed', 'There is not enough space left here.'])
  await s.uploads.cancel(item.key)
  assert.equal(s.uploads.snapshot().length, 0)
  assert.ok(!s.calls.includes('cancel'))
})

test('time left', () => {
  assert.deepEqual([20, 90, 700, 7000].map(timeLeft), [
    'less than a minute left', 'about 2 min left', 'about 12 min left', 'about 1 h 57 min left',
  ])
})
