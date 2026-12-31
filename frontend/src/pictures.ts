import type { Entry, Inventory } from './libraryInput'
import { conversationRoute } from './conversationRoute.ts'
import { reference, unscoped } from './fileReferences.ts'

// A picture in the library, as a question names it.
export type Picture = { version: string; name: string; number: number; project?: string | null }
// What the server found when it opened the picture.
export type ShownPicture = Picture & {
  sha256: string
  width: number
  height: number
  // The images in the file, and the size of the copy that the model gets.
  frames: number
  sent: [number, number]
  stretched?: boolean
}

export const MOST = 4
export const isPicture = (name: string) => /\.(?:png|jpe?g|gif|webp|tiff?|bmp)$/i.test(name)
// True while a message names a picture, before the library is loaded.
export const namesPicture = (text: string) =>
  /(?:^|[\s(])@[^\s@]+\.(?:png|jpe?g|gif|webp|tiff?|bmp)(?:#v\d+)?(?=$|[\s),;?!.:])/i.test(text)

const picture = (f: Entry): Picture => ({
  version: f.versions[0].id,
  name: f.name,
  number: f.versions[0].number,
  project: f.project,
})

// The files that a message names, in its order. An unknown name gives undefined.
function named(text: string, files: Entry[]) {
  return (text.match(/(?:^|(?<=[\s(]))@[^\s@/]*\/[^\s,;?!)]*/g) ?? []).map((token) =>
    reference(files, token.replace(/[.:]+$/, '')),
  )
}

export function picturesIn(text: string, files: Entry[]) {
  const found = named(text, files).flatMap((f) => (f && isPicture(f.name) ? [f] : []))
  return found.filter((f, i) => found.findIndex((o) => o.versions[0].id === f.versions[0].id) === i)
}

// The pictures that a message asks about. Without one, or with a name that isn't clear,
// the message goes the usual way, which explains what is missing.
export function pictureRequest(text: string, inventory: Inventory, project?: string, fresh = false) {
  const all = named(text, inventory.files)
  const files = picturesIn(text, inventory.files)
  if (!files.length || unscoped.test(text) || all.some((f) => !f)) return
  if (all.some((f) => f && !isPicture(f.name)))
    throw Error('Ask about pictures and other files in separate questions. Nothing was sent.')
  if (files.some((f) => f.project && f.project !== project) && !fresh)
    throw Error('Open a chat in the picture’s project to ask about it.')
  if (new Set(files.map((f) => f.project).filter(Boolean)).size > 1)
    throw Error('Choose pictures from one project.')
  if (files.length > MOST) throw Error('One question can use up to ' + MOST + ' pictures.')
  return files
}

const compares =
  /\b(?:compar\w*|both|versus|vs|than|differ\w*|similar\w*|same|unlike|earlier|previous|(?:first|last|other) (?:one|picture|image))\b/i

// The pictures of the next question. Those of the last one stay for a follow-up. A message that
// names a new picture replaces them, unless it compares.
export function picturesFor(text: string, files: Entry[], kept: Picture[] = []): Picture[] {
  const added = files.map(picture)
  if (!added.length) return kept
  if (!compares.test(text)) return added
  const before = kept.filter((k) => !added.some((a) => a.version === k.version))
  const room = MOST - added.length
  return [...(room > 0 ? before.slice(-room) : []), ...added]
}

// A follow-up is about the picture, unless it asks to look something up.
export function staysOnPicture(text: string, tools: string[]) {
  if (/^\s*\//.test(text)) return false
  const route = conversationRoute(text, tools)
  return !route.tools.length && !route.unavailable && route.mode !== 'papers' && route.mode !== 'trials'
}

export function listNames(pictures: Picture[]) {
  const names = pictures.map((p) => p.name)
  return names.length < 2 ? names.join() : names.slice(0, -1).join(', ') + ' and ' + names.at(-1)
}

// What the model did not see of the file.
export function limits(p: ShownPicture) {
  const [width, height] = p.sent
  return [
    ...(width < p.width
      ? ['Reduced from ' + p.width.toLocaleString() + ' × ' + p.height.toLocaleString() +
          ' to ' + width.toLocaleString() + ' × ' + height.toLocaleString() + ' pixels']
      : []),
    ...(p.frames > 1 ? ['First of ' + p.frames.toLocaleString() + ' images in this file'] : []),
    ...(p.stretched ? ['Brightness spread over the full range'] : []),
  ]
}
