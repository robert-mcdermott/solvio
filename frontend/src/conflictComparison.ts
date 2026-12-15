export const actions = {
  separate: 'Keep screenings separate',
  rescreen: 'Screen again under common criteria',
  verify: 'Verify the published record',
  open: 'Leave unresolved',
}
export type ConflictNote = {
  action: keyof typeof actions
  reviewer: string
  revision: number
  created: string
  rationale: string
}
export type ScreeningCopy = { round: number; choice: string; title: string; excerpt: string }
export type ScreeningConflict = {
  pmid: string
  fingerprint: string
  decisions: boolean
  texts: boolean
  copies: ScreeningCopy[]
  reviews: ConflictNote[]
}
export type ScreeningInfo = {
  id: string
  question: string
  sharedCriteria: string
  finalized: string
}

export function initialPair(copies: ScreeningCopy[]) {
  const first = copies[0]
  const index = copies.findIndex(
    (c) => c.choice !== first.choice || c.title !== first.title || c.excerpt !== first.excerpt,
  )
  return [0, index > 0 ? index : 1]
}

export function changePair(pair: number[], side: number, index: number) {
  if (pair[1 - side] === index) return [pair[1], pair[0]]
  return side === 0 ? [index, pair[1]] : [pair[0], index]
}

type Part = { text: string; changed: boolean }
function tokens(text: string) {
  return text.match(/[\p{L}\p{M}\p{N}]+|\s+|[^\s]/gu) ?? []
}

// Preserve both source strings exactly. Bound the alignment matrix for long
// excerpts and highlight the entire unmatched middle when it would be too large.
export function differences(left: string, right: string): Part[][] {
  const a = tokens(left),
    b = tokens(right)
  const sides: Part[][] = [[], []]
  function add(side: number, text: string, changed: boolean) {
    if (!text) return
    const prev = sides[side].at(-1)
    if (prev?.changed === changed) prev.text += text
    else sides[side].push({ text, changed })
  }
  let i = 0,
    j = 0,
    endA = a.length,
    endB = b.length
  while (i < endA && j < endB && a[i] === b[j]) {
    i++
    j++
  }
  const start = i
  add(0, a.slice(0, start).join(''), false)
  add(1, b.slice(0, start).join(''), false)
  while (i < endA && j < endB && a[endA - 1] === b[endB - 1]) {
    endA--
    endB--
  }
  const width = endB - start + 1
  const size = (endA - start + 1) * width
  if (size > 200000 || i === endA || j === endB) {
    add(0, a.slice(i, endA).join(''), true)
    add(1, b.slice(j, endB).join(''), true)
  } else {
    const lengths = new Uint16Array(size)
    const at = (x: number, y: number) => (x - start) * width + y - start
    for (let x = endA - 1; x >= start; x--) {
      for (let y = endB - 1; y >= start; y--) {
        const k = at(x, y)
        lengths[k] =
          a[x] === b[y] ? 1 + lengths[k + width + 1] : Math.max(lengths[k + 1], lengths[k + width])
      }
    }
    while (i < endA || j < endB) {
      if (i < endA && j < endB && a[i] === b[j]) {
        add(0, a[i++], false)
        add(1, b[j++], false)
      } else if (j === endB || (i < endA && lengths[at(i + 1, j)] >= lengths[at(i, j + 1)])) {
        add(0, a[i++], true)
      } else add(1, b[j++], true)
    }
  }
  add(0, a.slice(endA).join(''), false)
  add(1, b.slice(endB).join(''), false)
  return sides
}
