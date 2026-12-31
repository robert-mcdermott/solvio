import type { Entry, Inventory } from './libraryInput'
import { foldersIn } from './fileSpaces.ts'

// The folder that Solvio suggests for results.
export const RESULTS = 'Results'

// A result of a chat: the question that has it, and its name there.
export type ResultFile = { turn: string; file: string }
export type Place = { project: string | null; folder: string; label: string }

const ending = (name: string) => (/\.[a-z0-9]{1,16}$/i.exec(name) ?? [''])[0]

// A name that the library accepts. A title can hold other characters, such as a colon.
export function fileName(text: string, end = ending(text)) {
  const base = end && text.toLowerCase().endsWith(end.toLowerCase()) ? text.slice(0, -end.length) : text
  const plain = base
    .replace(/[^\p{L}\p{N}_ .()-]+/gu, ' ')
    .replace(/ +/g, ' ')
    .replace(/^[^\p{L}\p{N}_]+|[ .]+$/gu, '')
    .slice(0, 80)
    .replace(/[ .]+$/, '')
  return (plain || 'result') + end
}

// The person's or lab's own files first, or the project of the chat. Each space starts with its results.
export function placesFor(
  data: Inventory,
  spaces: { project: string | null; title: string }[],
  first: string | null,
): Place[] {
  const order = [...spaces].sort((a, b) => +(b.project === first) - +(a.project === first))
  return order.flatMap(({ project, title }) =>
    [RESULTS, '', ...foldersIn(data, project).filter((f) => f !== RESULTS)].map((folder) => ({
      project,
      folder,
      label: [title, ...folder.split('/')].filter(Boolean).join(' / '),
    })),
  )
}

export const fileAt = (data: Inventory, place: Pick<Place, 'project' | 'folder'>, name: string) =>
  data.files.find(
    (f) => f.project === place.project && (f.folder ?? '') === place.folder && f.name === name,
  )

// Results of different questions are often called the same, so a free name goes first.
export function freeName(data: Inventory, place: Pick<Place, 'project' | 'folder'>, name: string) {
  const end = ending(name)
  const base = end ? name.slice(0, -end.length) : name
  for (let n = 1; ; n++) {
    const next = n === 1 ? name : base + ' ' + n + end
    if (!fileAt(data, place, next)) return next
  }
}

// Files that hold this very result, for example because it was saved before.
export const savedAs = (data: Inventory, { turn, file }: ResultFile): Entry[] =>
  data.files.filter((f) => f.versions.some((v) => v.made?.turn === turn && v.made.file === file))

export type OriginInput = {
  name: string
  read_as?: string
  sha256: string
  // The version in Files that it read, if the file was there.
  version?: string
  number?: number
  // A table that a program of an earlier step made.
  made?: ResultFile
  // Only for people who can open the file.
  file?: string
  mention?: string
  newest?: number
}
export type OriginProgram = {
  turn: string
  asked: string
  model: string
  label: string
  warnings: string[]
  ran: string
  language: 'python' | 'r'
  program: string
  inputs: OriginInput[]
  method?: { name: string; version: number }
  tested?: string[]
}
export type Origin = {
  kind: 'result' | 'report'
  asked: string
  // The question of the research task that the result was a step of.
  goal?: string
  turn: string
  file: string
  // Only for the person whose chat it is.
  thread?: string
  planner?: string
  model?: string
  programs: OriginProgram[]
}

// The files that everything started from, without the tables made on the way.
export function sources(programs: OriginProgram[]) {
  const found = new Map<string, OriginInput>()
  for (const p of programs)
    for (const i of p.inputs) if (!i.made) found.set(i.version ?? i.name + i.sha256, i)
  return [...found.values()]
}
