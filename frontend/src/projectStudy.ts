export type StudyFile = { name: string; size: number }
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
    e.files.map((f) => f.name).join(', '),
  ]
    .filter(Boolean)
    .join(' · ')
}

export const again = (r: Pick<StudyTest, 'again'>) =>
  r.again.length === 1
    ? 'Asked again in another chat.'
    : `Asked again in ${r.again.length} other chats.`
