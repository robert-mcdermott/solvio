export type Mode = 'research' | 'papers' | 'trials' | 'chat'
export type Attachment = { name: string; text: string }
export type Source = {
  key: string
  kind: string
  title: string
  url: string
  detail: string
  excerpt: string
  authors: string
  type: string
  doi: string
}
export type Search = {
  kind: string
  query: string
  time: string
  count: number | null
  kept: number
  limit: number
}
export type Thread = { id: string; title: string; updated: string }
export type Turn = {
  id: string
  question: string
  mode: Mode
  answer: string
  created: string
  status: string
  notice: string
  model: string
  provider: string
  sources: Source[]
  searches: Search[]
  attachment: Attachment | null
}
export type Workspace = {
  name: string
  guest: boolean
  guests: boolean
  signups: boolean
  model: string
  provider: string
  cloud: boolean
  bookmarks: Source[]
  threads: Thread[]
}

export async function request(path: string, method = 'GET', data?: unknown, signal?: AbortSignal) {
  const token = document.cookie
    .split('; ')
    .find((c) => c.startsWith('solvio_csrf='))
    ?.split('=')[1]
  const response = await fetch('/api/' + path, {
    method,
    signal,
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token || '' },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  if (!response.ok) {
    const failure = await response.json().catch(() => null)
    throw new Error(
      failure?.error ||
        (response.status === 403
          ? 'Session changed. Refresh this page.'
          : 'Request failed. Refresh the workspace and try again.'),
    )
  }
  return response
}
export async function api<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  return (await request(path, method, data)).json()
}

export type Accepted = Pick<Turn, 'id' | 'created' | 'provider' | 'model'> & {
  thread: string
  title: string
}
export type Snapshot = Partial<Turn> & { stage: string; delta?: string; revoked?: boolean }

export function download(name: string, content: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([content], { type: 'text/plain;charset=utf-8' }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function exportChat(title: string, turns: Turn[]) {
  const content = turns
    .map((t) =>
      [
        '## ' + t.question,
        t.created + ' · ' + t.provider + ' / ' + t.model + ' · ' + t.mode + ' · ' + t.status,
        t.attachment ? 'Attached context: ' + t.attachment.name + ' (contents omitted)' : '',
        t.answer,
        t.notice,
        t.searches.length ? '### Searches' : '',
        ...t.searches.map(
          (s) =>
            '- ' +
            s.time +
            ' · ' +
            s.kind +
            ' · ' +
            s.query +
            ' · ' +
            (s.count === null
              ? 'unavailable'
              : s.kept + ' retained from ' + s.count + ' hits (limit ' + s.limit + ')'),
        ),
        t.sources.length ? '### Retrieved records' : '',
        ...t.sources.map(
          (s, i) =>
            '[' +
            (i + 1) +
            '] ' +
            s.title +
            ' · ' +
            s.authors +
            ' · ' +
            s.detail +
            ' · ' +
            s.key +
            ' · ' +
            s.url +
            '\n\n' +
            s.excerpt,
        ),
      ]
        .filter(Boolean)
        .join('\n\n'),
    )
    .join('\n\n---\n\n')
  download('solvio-research.md', '# ' + title + '\n\n' + content)
}
