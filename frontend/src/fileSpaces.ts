import { matchesMetadata } from './libraryDiscovery.ts'
import { isSavedTable } from './tableFiles.ts'
import { isWorkbook } from './workbook.ts'
import { isPicture, MOST } from './pictures.ts'
import { isPdf } from './paperFiles.ts'
import type { Entry, Inventory } from './libraryInput'

export const sizeText = (n: number) =>
  n < 1024
    ? n + ' B'
    : n < 1024 ** 2
      ? Math.ceil(n / 1024) + ' KiB'
      : n < 1024 ** 3
        ? +(n / 1024 ** 2).toFixed(1) + ' MiB'
        : +(n / 1024 ** 3).toFixed(1) + ' GiB'

// The space as the server names it. A file outside a project is the person's own or the lab's.
export const spaceOf = (file: Pick<Entry, 'project' | 'mention'>) =>
  file.project ?? (file.mention.startsWith('@lab/') ? 'lab' : undefined)

export type Kind = 'table' | 'cells' | 'figure' | 'paper' | 'other'
export function kindOf(name: string): Kind {
  const base = name.toLowerCase().replace(/\.gz$/, '')
  if (/\.(csv|tsv|xlsx|xlsm|xls|parquet|jsonl|ndjson)$/.test(base)) return 'table'
  if (/\.(h5ad|h5|hdf5|loom|mtx|rds)$/.test(base)) return 'cells'
  if (/\.(png|jpe?g|gif|webp|svg|tiff?|bmp)$/.test(base)) return 'figure'
  return isPdf(base) ? 'paper' : 'other'
}

const inside = (folder: string, path: string) => !path || (folder + '/').startsWith(path + '/')

export const usedBytes = (data: Inventory, project: string | null) =>
  data.used?.find((u) => u.project === project)?.size ?? 0
export const spaceLimit = (data: Inventory, project: string | null) =>
  (project ? data.projectQuota : undefined) ?? data.quota

export const filesIn = (data: Inventory, project: string | null, path = '') =>
  data.files.filter((f) => f.project === project && inside(f.folder ?? '', path))

export const foldersIn = (data: Inventory, project: string | null) =>
  (data.folders ?? []).filter((f) => f.project === project).map((f) => f.path)

// The folders directly below a path, each with the number of files anywhere inside it.
export function subfolders(data: Inventory, project: string | null, path: string) {
  const depth = path ? path.split('/').length : 0
  return foldersIn(data, project)
    .filter((p) => inside(p, path) && p.split('/').length === depth + 1)
    .map((p) => ({ path: p, name: p.split('/').at(-1)!, count: filesIn(data, project, p).length }))
}

export type Sort = { by: 'name' | 'size' | 'changed' | 'added'; down: boolean }
export type View = { project: string | null; path: string; query: string; kind: string; sort: Sort }

// A search looks in every space. Otherwise only the open folder is listed.
export function listed(data: Inventory, { project, path, query, kind, sort }: View) {
  const files = data.files.filter(
    (f) =>
      (query.trim()
        ? matchesMetadata(f, query)
        : f.project === project && (f.folder ?? '') === path) &&
      (!kind || kindOf(f.name) === kind),
  )
  const key = {
    name: (f: Entry) => f.name.toLowerCase(),
    size: (f: Entry) => f.versions[0].size,
    changed: (f: Entry) => Date.parse(f.versions[0].created),
    added: (f: Entry) => (f.by ?? '').toLowerCase(),
  }[sort.by]
  return files.sort((a, b) => {
    const x = key(a), y = key(b)
    return (x < y ? -1 : x > y ? 1 : 0) * (sort.down ? -1 : 1)
  })
}

// Files that a program could read, besides those of the question, where its chat can find them.
export const otherFiles = (data: Inventory, project: string | undefined, versions: (string | undefined)[]) =>
  data.files.filter(
    (f) =>
      (!f.project || f.project === project) &&
      isSavedTable(f.name) &&
      !isWorkbook(f.name) &&
      !f.versions.some((v) => versions.includes(v.id)),
  )

export const MAX_ASK = 5
export function askProblem(files: Entry[]) {
  const pictures = files.filter((f) => isPicture(f.name)).length
  if (pictures && pictures < files.length) return 'Ask about pictures and other files in separate questions.'
  const papers = files.filter((f) => isPdf(f.name)).length
  if (papers && papers < files.length) return 'Ask about PDFs and other files in separate questions.'
  if (pictures > MOST) return 'One question can use up to ' + MOST + ' pictures.'
  if (files.length > MAX_ASK) return 'One question can use up to ' + MAX_ASK + ' files.'
  if (new Set(files.map((f) => f.project).filter(Boolean)).size > 1)
    return 'Choose files from one project.'
}

// The first rows of a sheet for a preview. It reads what it can and never fails.
export function firstRows(text: string, limit: number, delimiter = ',') {
  const rows: string[][] = [[]]
  let cell = ''
  let quoted = false
  for (let i = 0; i < text.length && rows.length <= limit; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch !== '"') cell += ch
      else if (text[i + 1] === '"') cell += text[i++]
      else quoted = false
    } else if (ch === '"') quoted = true
    else if (ch === delimiter || ch === '\n') {
      rows.at(-1)!.push(cell)
      cell = ''
      if (ch === '\n') rows.push([])
    } else if (ch !== '\r') cell += ch
  }
  if (rows.length <= limit && (cell || rows.at(-1)!.length)) rows.at(-1)!.push(cell)
  return rows.filter((r) => r.length > 1 || r[0]).slice(0, limit)
}
