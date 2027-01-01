import { collectionOf } from './geoStudies.ts'

export type StudyFile = { name: string; size: number; study?: string }
export type StudyEntry = {
  id: string
  kind: 'task' | 'analysis'
  thread: string
  asked: string
  answer: string
  started: string
  files: StudyFile[]
  certainty?: 'low' | 'moderate' | 'high'
  // What the checks of a single analysis said.
  label?: string
  // The reason, if the person set this answer aside. It can be empty.
  aside?: string
  // Clear results that can be repeated on other data, the main ones first.
  findings?: StudyFinding[]
  // How its findings fared on other data.
  repeats?: { entry: string; thread: string; verdict: Verdict; label: string; name: string; files: string[] }[]
}
export type StudyFinding = { step: number; estimate: string; shown: string; main: boolean }
export type Verdict = 'repeated' | 'weak' | 'smaller' | 'opposite' | 'unclear' | 'none'
// An answer whose finding is to be repeated.
export type RepeatRequest = {
  project: string
  entry: string
  asked: string
  files: string[]
  findings: StudyFinding[]
  // The numbers of the public studies that the finding came from.
  studies: string[]
  // Look for a public study instead of using data that are here.
  search?: boolean
  // A public study in Files that was chosen already, and the finding, by its place in the list.
  study?: string
  chosen?: number
}
// What files are called for a reader. The tables of a public study go by its number.
export const fileNames = (files: Pick<StudyFile, 'name' | 'study'>[]) => [
  ...new Set(files.map((f) => (f.study && collectionOf(f.study) !== 'CELLxGENE' ? f.study : f.name))),
]
export const repeatRequest = (project: string, e: StudyEntry): RepeatRequest => ({
  project,
  entry: e.id,
  asked: e.asked,
  files: fileNames(e.files),
  findings: e.findings ?? [],
  studies: [...new Set(e.files.flatMap((f) => f.study ?? []))],
})

// What to look for in GEO. The names of files are of no use there and stay here.
export function searchQuestion(asked: string, finding: string, files: string[]) {
  let text = asked.replace(/@(?:[\w-]+|"[^"]*")\/(?:"[^"]*"|[^\s,;:?!)]+)|@"[^"]*"/g, ' ')
  for (const name of files) text = text.replaceAll('@' + name, ' ').replaceAll(name, ' ')
  text = text.replace(/\s+/g, ' ').replace(/\s+([,.;:?!)])/g, '$1').replace(/(?:\s*\b(?:in|from|with|using|of|and))+\s*([,.;:?!]|$)/gi, '$1')
  text = text.replace(/^[\s,;:.]+|[\s,;:]+$/g, '').replace(/^\p{Ll}/u, (c) => c.toUpperCase())
  return [
    'Which other public dataset could show whether this finding holds in other people?',
    'The finding: ' + finding.replace(/[\s.]+$/, '') + '.',
    text && 'It answered this question: ' + text,
  ].filter(Boolean).join('\n')
}
export type StudyQuestion = {
  text: string
  own: boolean
  // The report that suggested it, whose files it can use again.
  entry?: string
  thread?: string
  files?: StudyFile[]
}
export type StudyTest = {
  key: string
  entry: string
  asks: string
  main: boolean
  again: string[]
  result: 'holds' | 'lost' | 'split' | 'none'
  verdict: string
  shown: [string, string]
}
export type Study = {
  entries: StudyEntry[]
  open: StudyQuestion[]
  tests: { files: string[]; summary: string; left: number; rows: StudyTest[] }[]
}

// Where an answer comes from, in one line.
export function foundIn(e: StudyEntry) {
  const date = new Date(e.started).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
  return [
    date,
    e.kind === 'task' ? 'Research report' : 'One analysis',
    e.certainty ? 'Certainty: ' + e.certainty : e.label,
    fileNames(e.files).join(', '),
  ]
    .filter(Boolean)
    .join(' · ')
}

export const again = (r: Pick<StudyTest, 'again'>) =>
  r.again.length === 1
    ? 'Asked again in another chat.'
    : `Asked again in ${r.again.length} other chats.`
