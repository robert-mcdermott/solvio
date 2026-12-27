import { parseTable, type Dataset } from './dataset.ts'

export type MethodColumn = { name: string; about: string; type: string; values?: string[]; groups?: number }
export type MethodInput = { name: string; about: string; columns: MethodColumn[] }
export type LabMethod = {
  id: string
  name: string
  about: string
  question: string
  state: 'own' | 'proposed' | 'approved' | 'retired'
  label: string
  version: number
  author: string
  reviewer: string
  decided: string | null
  note: string
  created: string
  language: 'python' | 'r'
  inputs: MethodInput[]
  mine: boolean
  can: ('run' | 'edit' | 'share' | 'review' | 'retire' | 'delete')[]
}
export type MethodDetail = LabMethod & {
  program: string
  example: {
    files: { name: string; data: string }[]
    found: { name: string; planted: string; found: string }[]
  }
  origin: { model?: string; example?: string; checks?: { name: string; state: string }[] }
}
export type MethodTable = { columns: string[]; rows: string[][] }
// Which of the file's columns and entries stand for the ones the method knows.
export type Match = {
  columns: Record<string, string>
  values: Record<string, Record<string, string>>
}

export async function readColumns(file: File): Promise<MethodTable> {
  const bytes = await file.arrayBuffer()
  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    text = new TextDecoder('latin1').decode(bytes)
  }
  const first = text.replace(/^\uFEFF?[\r\n]*/, '').split(/[\r\n]/, 1)[0]
  const mark = /\.tsv$/i.test(file.name)
    ? '\t'
    : first.includes(',')
      ? ','
      : (';\t'.split('').find((m) => first.includes(m)) ?? ',')
  return parseTable(text, mark as Dataset['delimiter'], true)
}

const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')

export function sameEntry(a: string, b: string) {
  const [x, y] = [a.trim().toLowerCase(), b.trim().toLowerCase()]
  return x === y || (x !== '' && y !== '' && Number(x) === Number(y))
}

// The entry that stands for a value. “bb” and “Bb” can be different groups, so never guess
// between two spellings.
export function findEntry(known: string[], value: string) {
  const exact = known.find((k) => k.trim() === value.trim())
  const alike = known.filter((k) => sameEntry(k, value))
  return exact ?? (alike.length === 1 ? alike[0] : '')
}

// The distinct entries of one column, for choosing a stand-in. Long lists are not groups.
export function entries(table: MethodTable, column: string, limit = 50) {
  const at = table.columns.indexOf(column)
  const found = new Set<string>()
  if (at < 0) return []
  for (const row of table.rows) {
    if (row[at]) found.add(row[at])
    if (found.size > limit) break
  }
  return [...found].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }))
}

export function matchValues(column: MethodColumn, table: MethodTable, theirs: string) {
  const known = entries(table, theirs, 10_000)
  return Object.fromEntries(
    (column.values ?? []).map((v) => [v, findEntry(known, v)]),
  )
}

// An empty string marks what the researcher still has to choose.
export function match(input: MethodInput, table: MethodTable): Match {
  const taken = new Set<string>()
  const columns: Match['columns'] = {}
  for (const same of [(a: string, b: string) => a === b, (a: string, b: string) => plain(a) === plain(b)])
    for (const c of input.columns) {
      if (columns[c.name]) continue
      const hits = table.columns.filter((t) => !taken.has(t) && same(t, c.name))
      columns[c.name] = hits.length === 1 ? hits[0] : ''
      if (columns[c.name]) taken.add(columns[c.name])
    }
  return {
    columns,
    values: Object.fromEntries(
      input.columns
        .filter((c) => c.values?.length && columns[c.name])
        .map((c) => [c.name, matchValues(c, table, columns[c.name])]),
    ),
  }
}

export function complete(input: MethodInput, m: Match) {
  const used = Object.values(m.columns)
  return (
    input.columns.every((c) => {
      const chosen = (c.values ?? []).map((v) => m.values[c.name]?.[v])
      return m.columns[c.name] && chosen.every(Boolean) && new Set(chosen).size === chosen.length
    }) && new Set(used).size === used.length
  )
}

const missing = new Set(['', 'na', 'nan', 'null', 'n/a'])

// Among words, “none” names a group, such as a dose. Among numbers it is a blank.
function filled(found: string[]) {
  const held = found.filter((e) => !missing.has(e.trim().toLowerCase()))
  const others = held.filter((e) => e.trim().toLowerCase() !== 'none')
  return others.some((e) => !Number.isFinite(Number(e))) ? held : others
}

// What the file holds that the method was not tested with, in the words the server uses.
export function untested(input: MethodInput, m: Match, table: MethodTable) {
  return input.columns.flatMap((c) => {
    const theirs = m.columns[c.name]
    if (!theirs) return []
    const held = filled(entries(table, theirs, 10_000))
    if (!c.values?.length)
      return c.groups && held.length > c.groups ? [`${held.length} groups under ${theirs}`] : []
    const chosen = Object.values(m.values[c.name] ?? {}).filter(Boolean)
    const others = held.filter(
      (e) =>
        !chosen.some((k) => k.trim() === e.trim() || (Number(k) === Number(e) && k.trim() !== '')),
    )
    const more = others.length > 5 ? ` and ${others.length - 5} more` : ''
    return others.length ? [theirs + ': ' + others.slice(0, 5).join(', ') + more] : []
  })
}

const common = new Set(
  ('a an and any are as at be between by can compare did do does for from has have how in into is it ' +
    'its me my of on or please show test than that the their there these this to two use using was ' +
    'were what when which who will with').split(' '),
)

function topics(text: string) {
  return new Set(
    (text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [])
      .filter((w) => !common.has(w))
      .map((w) => (w.length > 4 ? w.replace(/(?:ing|ed|es|s)$/, '') : w)),
  )
}

// How much of the shorter text the two questions share.
export function relevance(question: string, method: LabMethod) {
  const asked = topics(question)
  const score = (text: string) => {
    const known = topics(text)
    const shared = [...asked].filter((w) => known.has(w)).length
    return shared < 2 ? 0 : shared / Math.min(asked.size, known.size)
  }
  return Math.max(score(method.question), score(method.name))
}

// Suggest a method only when the files fit it as they are and the question is about the same thing.
export function suggest(question: string, tables: MethodTable[], methods: LabMethod[]) {
  const order = { approved: 0, own: 1, proposed: 2, retired: 3 }
  return methods
    .filter((m) => m.can.includes('run') && m.inputs.length === tables.length)
    .filter((m) =>
      m.inputs.every((input, i) => {
        const found = match(input, tables[i])
        return complete(input, found) && !untested(input, found, tables[i]).length
      }),
    )
    .map((method) => ({ method, score: relevance(question, method) }))
    .filter((x) => x.score >= 0.5)
    .sort((a, b) => b.score - a.score || order[a.method.state] - order[b.method.state])[0]?.method
}

export const languageName = { python: 'Python', r: 'R' }
