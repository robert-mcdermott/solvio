import type { Inventory } from './libraryInput'

// Large files go to the server in parts. A lost connection then costs only the parts on their way,
// and a closed browser can continue later with the same file.
export const PART = 16 * 1024 ** 2
const AT_ONCE = 3
// The longest pause between two tries, in seconds.
const PATIENCE = 30
const TRIES = 8

export type Stored = {
  id: string
  name: string
  size: number
  modified: number
  project: string | null
  folder: string
  previous: string
  release: string | null
  part: number
  received: number
  until: string
  missing?: number[]
  checking?: number
}
export type Place = {
  // A project, "lab", or nothing for the person's own files.
  space?: string
  folder: string
  previous?: string
  release?: string
}
export type Upload = Place & {
  // The server's ID is not known at first, so the list needs its own.
  key: number
  id?: string
  name: string
  size: number
  modified: number
  // Missing after the page was closed. A browser can't open a file again by itself.
  file?: File
  // Bytes that arrived or are on their way.
  sent: number
  state: 'waiting' | 'sending' | 'offline' | 'paused' | 'checking' | 'changed' | 'labeled' | 'failed'
  message?: string
  // Seconds until it is complete, if known.
  left?: number
  until?: string
  // The version that the person chose to follow after a change.
  follows?: string
}
export type Transport = {
  start: (details: object) => Promise<Stored>
  state: (id: string) => Promise<Stored>
  send: (
    id: string,
    number: number,
    part: Blob,
    sent: (bytes: number) => void,
    signal: AbortSignal,
  ) => Promise<Partial<Stored>>
  finish: (id: string, details: object) => Promise<Inventory | Stored>
  cancel: (id: string) => Promise<Inventory>
  list: () => Promise<Inventory>
}

const statusOf = (e: unknown) =>
  e instanceof Error && 'status' in e && typeof e.status === 'number' ? e.status : 0
const passing = (status: number) => !status || status === 408 || status === 429 || status >= 500
const projectOf = (space?: string) => (space && space !== 'lab' ? space : null)
const running = (u: Upload) => u.state === 'waiting' || u.state === 'sending' || u.state === 'offline'

export const unsent = (list: Upload[]) => list.some(running)

function explain(e: unknown) {
  const status = statusOf(e)
  if (status === 404) return 'This upload is no longer available. It was canceled, or access ended.'
  return e instanceof Error ? e.message : 'Upload failed.'
}

export class Uploads {
  private items: Upload[] = []
  private shown: Upload[] = []
  private readers = new Set<() => void>()
  private receivers = new Set<(next: Inventory, name: string) => void>()
  private stops = new Map<number, AbortController>()
  private active?: number
  private last = 0
  private count = 0
  private wake = new Set<() => void>()
  private transport: Transport
  private clock: { now: () => number; wait: (ms: number) => Promise<void> }

  constructor(
    transport: Transport,
    clock = {
      now: () => Date.now(),
      wait: (ms: number) => new Promise<void>((done) => setTimeout(done, ms)),
    },
  ) {
    this.transport = transport
    this.clock = clock
  }

  subscribe = (read: () => void) => {
    this.readers.add(read)
    return () => void this.readers.delete(read)
  }
  snapshot = () => this.shown
  // Called with the new list of files after each finished or canceled upload.
  received = (receive: (next: Inventory, name: string) => void) => {
    this.receivers.add(receive)
    return () => void this.receivers.delete(receive)
  }
  // The connection is back, so don't wait for the next try.
  online = () => this.wake.forEach((go) => go())

  private emit(often = false) {
    const now = this.clock.now()
    if (often && now - this.last < 250) return
    this.last = now
    this.shown = this.items.map((u) => ({ ...u }))
    this.readers.forEach((read) => read())
  }
  private set(item: Upload, fields: Partial<Upload>) {
    Object.assign(item, { message: undefined, left: undefined }, fields)
    this.emit()
  }
  private drop(item: Upload) {
    this.items = this.items.filter((u) => u !== item)
    this.emit()
  }
  private find(key: number) {
    return this.items.find((u) => u.key === key)
  }

  // The new upload uses space from now on, so the list of files is out of date.
  private tell() {
    this.transport.list().then(
      (next) => this.receivers.forEach((receive) => receive(next, '')),
      () => {},
    )
  }

  add(file: File, place: Place) {
    const same = this.items.find(
      (u) =>
        u.name === file.name &&
        u.size === file.size &&
        u.modified === file.lastModified &&
        u.space === place.space &&
        u.folder === place.folder &&
        (u.previous ?? '') === (place.previous ?? ''),
    )
    if (same) {
      if (!same.file) this.choose(same.key, file)
      else if (!running(same)) this.resume(same.key)
      return
    }
    this.items.push({
      ...place,
      key: ++this.count,
      name: file.name,
      size: file.size,
      modified: file.lastModified,
      file,
      sent: 0,
      state: 'waiting',
    })
    this.emit()
    void this.next()
  }

  // Show what earlier visits left unfinished, and finish what has arrived in full.
  adopt(stored: Stored[], own?: string) {
    this.items = this.items.filter(
      (u) => u.file || u.state === 'checking' || stored.some((s) => s.id === u.id),
    )
    for (const s of stored) {
      const known = this.items.find((u) => u.id === s.id)
      if (known) {
        // Someone can have renamed the folder.
        known.folder = s.folder
        if (!known.file && known.state === 'paused')
          Object.assign(known, { sent: s.received, until: s.until })
        continue
      }
      // A file that is starting right now gets its ID with the next reply.
      if (this.items.some((u) => !u.id && u.name === s.name && u.size === s.size)) continue
      const item: Upload = {
        key: ++this.count,
        id: s.id,
        name: s.name,
        size: s.size,
        modified: s.modified,
        space: s.project ?? own,
        folder: s.folder,
        previous: s.previous || undefined,
        release: s.release ?? undefined,
        sent: s.received,
        until: s.until,
        state: 'paused',
      }
      this.items.push(item)
      if (s.received === s.size) void this.check(item)
    }
    this.emit()
  }

  // Continue after a visit ended. Returns a problem if it is not the same file.
  choose(key: number, file: File) {
    const item = this.find(key)
    if (!item) return
    if (file.name !== item.name || file.size !== item.size || file.lastModified !== item.modified)
      return (
        'This is not the file that you started with, or it changed since then. ' +
        'Choose ' + item.name + ' again, or cancel this upload and start a new one.'
      )
    item.file = file
    this.resume(key)
  }

  pause(key: number) {
    const item = this.find(key)
    if (!item) return
    this.stops.get(key)?.abort()
    this.set(item, { state: 'paused' })
  }

  resume(key: number) {
    const item = this.find(key)
    if (!item) return
    if (!item.file) {
      if (item.id) void this.check(item)
      return
    }
    this.set(item, { state: 'waiting' })
    void this.next()
  }

  async cancel(key: number) {
    const item = this.find(key)
    if (!item) return
    this.stops.get(key)?.abort()
    if (item.id)
      try {
        const next = await this.transport.cancel(item.id)
        this.receivers.forEach((receive) => receive(next, ''))
      } catch (e) {
        if (statusOf(e) !== 404) return this.set(item, { state: 'failed', message: explain(e) })
      }
    this.drop(item)
  }

  // Somebody saved this name meanwhile. The person decided to add theirs as a newer version.
  async replace(key: number) {
    const item = this.find(key)
    if (!item) return
    try {
      const { files } = await this.transport.list()
      const current =
        // The same file, also if it was renamed or moved.
        files.find((f) => f.versions.some((v) => v.id === item.previous)) ??
        files.find(
          (f) =>
            f.project === projectOf(item.space) &&
            (f.folder ?? '') === item.folder &&
            f.name === item.name,
        )
      await this.check(item, current?.versions[0].id ?? '')
    } catch (e) {
      this.set(item, { state: 'changed', message: explain(e) })
    }
  }

  // The file has a version with this label already, so save this one without it.
  async unlabel(key: number) {
    const item = this.find(key)
    if (!item) return
    item.release = undefined
    await this.check(item, item.follows, null)
  }

  // Repeat a request until it gets an answer. A lost connection has no limit, a failing server has.
  private async insist<T>(item: Upload, stop: AbortSignal, ask: () => Promise<T>) {
    for (let failed = 0, delay = 1; ; delay = Math.min(delay * 2, PATIENCE)) {
      try {
        const answer = await ask()
        if (item.state === 'offline' && !stop.aborted) this.set(item, { state: 'sending' })
        return answer
      } catch (e) {
        stop.throwIfAborted()
        const status = statusOf(e)
        if (!passing(status) || (status && ++failed >= TRIES)) throw e
        if (!status && item.file)
          try {
            await item.file.slice(0, 1).arrayBuffer()
          } catch {
            throw Error(
              item.name + ' changed or moved on your computer. Cancel this upload and choose it again.',
            )
          }
        this.set(item, {
          state: 'offline',
          message: status ? (e as Error).message : 'Connection lost. Solvio keeps trying.',
        })
        let go = () => {}
        const early = new Promise<void>((done) => (go = done))
        this.wake.add(go)
        stop.addEventListener('abort', go, { once: true })
        await Promise.race([this.clock.wait(delay * 1000), early])
        this.wake.delete(go)
        stop.throwIfAborted()
      }
    }
  }

  // One file at a time, so that the first one is complete as early as possible.
  private async next() {
    if (this.active !== undefined) return
    const item = this.items.find((u) => u.state === 'waiting' && u.file)
    if (!item) return
    this.active = item.key
    const stop = new AbortController()
    this.stops.set(item.key, stop)
    try {
      this.set(item, { state: 'sending' })
      const known = await this.insist(item, stop.signal, () =>
        item.id
          ? this.transport.state(item.id)
          : this.transport.start({
              name: item.name,
              size: item.size,
              modified: item.modified,
              project: item.space,
              folder: item.folder,
              previous: item.previous,
              release: item.release,
            }),
      )
      // Canceled before the server answered, so free the space that it reserved.
      if (!this.items.includes(item)) {
        await this.transport.cancel(known.id).catch(() => {})
        return
      }
      // The server found an upload from an earlier visit that the list shows separately.
      this.items = this.items.filter((u) => u === item || u.id !== known.id)
      if (!item.id) this.tell()
      item.id = known.id
      let missing = known.missing
      while (missing?.length) missing = await this.parts(item, known.part, missing, stop.signal)
      void this.check(item)
    } catch (e) {
      // After a pause or cancel, the list already shows the new state.
      if (!stop.signal.aborted) this.set(item, { state: 'failed', message: explain(e) })
    } finally {
      stop.abort()
      if (this.stops.get(item.key) === stop) this.stops.delete(item.key)
      this.active = undefined
      void this.next()
    }
  }

  // Send these parts. The answer lists parts that the server wants again.
  private async parts(item: Upload, size: number, numbers: number[], stop: AbortSignal) {
    const file = item.file!
    const queue = [...numbers]
    const bytes = (n: number) => Math.min(size, file.size - (n - 1) * size)
    let arrived = file.size - queue.reduce((total, n) => total + bytes(n), 0)
    const moving = new Map<number, number>()
    // If one part fails for good, the others stop too.
    const group = new AbortController()
    const end = () => group.abort()
    stop.addEventListener('abort', end, { once: true })
    const samples = [{ at: this.clock.now(), sent: arrived }]
    let again: number[] | undefined
    const progress = () => {
      if (group.signal.aborted) return
      const at = this.clock.now()
      item.sent = arrived + [...moving.values()].reduce((a, b) => a + b, 0)
      if (at - samples.at(-1)!.at >= 1000) samples.push({ at, sent: item.sent })
      while (samples.length > 2 && at - samples[0].at > 20_000) samples.shift()
      const rate = (item.sent - samples[0].sent) / (at - samples[0].at)
      if (at - samples[0].at > 3000 && rate > 0) item.left = (file.size - item.sent) / rate / 1000
      this.emit(true)
    }
    progress()
    const worker = async () => {
      while (queue.length && !again) {
        const n = queue.shift()!
        const part = file.slice((n - 1) * size, n * size)
        const answer = await this.insist(item, group.signal, () => {
          moving.delete(n)
          return this.transport.send(item.id!, n, part, (sent) => {
            moving.set(n, Math.min(sent, part.size))
            progress()
          }, group.signal)
        })
        moving.delete(n)
        if (answer.missing) {
          again = answer.missing
          return
        }
        arrived += part.size
        progress()
      }
    }
    try {
      await Promise.all(Array.from({ length: AT_ONCE }, worker))
    } finally {
      stop.removeEventListener('abort', end)
      end()
    }
    return again
  }

  // The server reads the complete file for its checksum. That can take minutes.
  private async check(item: Upload, previous?: string, release?: null) {
    item.follows = previous
    const stop = new AbortController()
    this.stops.set(item.key, stop)
    this.set(item, { state: 'checking', sent: 0 })
    try {
      for (let failed = 0; ; ) {
        const answer = await this.transport
          .finish(item.id!, {
            ...(previous === undefined ? {} : { previous }),
            ...(release === undefined ? {} : { release }),
          })
          .catch(async (e) => {
            if (statusOf(e) !== 404 && !passing(statusOf(e))) throw e
            // The answer may have been lost after the file was saved.
            const next = await this.transport.list().catch(() => undefined)
            if (next?.files.some((f) => f.versions.some((v) => v.id === item.id))) return next
            if (statusOf(e) === 404 || (statusOf(e) && ++failed >= TRIES)) throw e
            await this.clock.wait(3000)
            return undefined
          })
        if (stop.signal.aborted) return
        if (!answer) continue
        if ('files' in answer) {
          this.drop(item)
          this.receivers.forEach((receive) => receive(answer, item.name))
          return
        }
        if (answer.missing?.length) {
          item.sent = answer.received
          this.set(item, { state: item.file ? 'waiting' : 'paused', until: answer.until })
          void this.next()
          return
        }
        this.set(item, { sent: answer.checking ?? 0 })
        await this.clock.wait(300)
      }
    } catch (e) {
      if (stop.signal.aborted) return
      const changed = statusOf(e) === 409
      if (changed) this.tell()
      this.set(item, {
        state: changed ? 'changed' : statusOf(e) === 422 ? 'labeled' : 'failed',
        sent: item.size,
        message: changed
          ? 'Someone changed or added this file while yours was on its way.'
          : explain(e),
      })
    } finally {
      if (this.stops.get(item.key) === stop) this.stops.delete(item.key)
    }
  }
}

export function timeLeft(seconds: number) {
  if (seconds < 60) return 'less than a minute left'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return 'about ' + minutes + ' min left'
  return 'about ' + Math.floor(minutes / 60) + ' h ' + (minutes % 60) + ' min left'
}
