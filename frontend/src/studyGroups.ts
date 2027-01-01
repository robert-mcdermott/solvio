// The samples of a public study that a question compares: what the server proposes, what the
// researcher changes on the card, and how it is said.
export type Rule = { fact: string; test: string; values: string[] }
export type Rules = {
  groups: { name: string; all: Rule[] }[]
  every: Rule[]
  // The position of the group that the others are compared with.
  compare: number
  person: { fact: string; after: string; take: string } | null
  beside: string[]
  // Kinds of samples that the researcher moved: to a group, or out of all with -1.
  moves: Record<string, number>
  // Samples that are also in the data of a finding that this study repeats.
  shared?: string[]
}
// Samples with the same recorded facts. They move together.
export type Kind = {
  id: string
  has: { fact: string; value: string | null }[]
  samples: number
  titles: string[]
  moved?: boolean
  was?: number
  // The table has no values for these.
  unusable?: boolean
  // These are also in the first data of a repeat.
  shared?: boolean
}
export type Group = {
  name: string
  rule: string
  samples: number
  // Unknown if the study doesn't say it for every sample.
  people: number | null
  // Samples of people who have another one in the group.
  repeated?: number
  kinds: Kind[]
}
export type People = { known: boolean; blank: number; count: number; several: number; how: string }
// The groups have no value in common if a fact sets them apart.
export type Beside = { fact: string; groups: string[]; chosen: boolean; apart: boolean; warn: boolean }
export type GroupCard = {
  accession: string
  title: string
  total: number
  rules: Rules
  groups: Group[]
  every: string
  left: Kind[]
  person: People
  beside: Beside[]
  // The version of the table that these samples come from.
  samples: string
  scale: string
  // Tables of the study that the question didn't name.
  add: { name: string; size: number; version: string }[]
  note?: string
}
export type GroupAnswer = {
  // same: the study can't repeat the finding, because it has the same samples.
  // genes: a tumor study was saved without a gene that the question names.
  kind: 'groups' | 'samples' | 'none' | 'missing' | 'unclear' | 'several' | 'same' | 'genes'
  why: string
  groups: GroupCard | null
  // For a repeat: what the comparison with the first data found, and why these groups are too small for it.
  same?: string
  few?: string
  genes?: string[]
  study?: string
  place?: { project: string | null; folder: string }
}
/** The wish that goes to the model with a change. The question holds all of a long one. */
export const wishOf = (change: string) =>
  change.length > 1000 ? 'Choose the samples that the changed question needs.' : change

// What the server keeps with a question.
export type Grouping = {
  study: string
  title: string
  groups: { name: string; rule: string; samples: number; people: number | null; repeated?: number; added?: string[]; removed?: string[] }[]
  compare: number
  every: string
  left: number
  shared?: number
  total: number
  person: People
  scale: string
  rules: Rules
}

const amount = (n: number, word: string) => n.toLocaleString('en-US') + ' ' + word + (n === 1 ? '' : 's')
const joined = (names: string[]) =>
  names.length < 2 ? names.join() : names.slice(0, -1).join(', ') + ' and ' + names.at(-1)
const inQuotes = (names: string[]) => joined(names.map((n) => '“' + n + '”'))

// What the samples of one kind have in common. A bare code or a blank needs the name of its fact.
export function kindText(kind: Kind) {
  const said = kind.has.map(({ fact, value }) =>
    value === null ? fact + ' not recorded' : /[a-z]{3}/i.test(value) ? value : fact + ' ' + value,
  )
  return (said.join(' · ') || 'Every other sample') + (kind.unusable ? ' · no values in the table' : '') +
    (kind.shared ? ' · also in the first data' : '')
}

// Titles help to see what a kind is, unless they only repeat it.
export function titlesText(kind: Kind) {
  const said = kindText(kind).toLowerCase()
  const titles = [...new Set(kind.titles)].filter((t) => !said.includes(t.toLowerCase()))
  if (!titles.length) return ''
  return titles.slice(0, 2).map((t) => '“' + t + '”').join(', ') + (kind.samples > 2 ? ' …' : '')
}

// The rules after one kind went to another place. Going back leaves no trace.
export function moveKind(rules: Rules, kind: Kind, from: number, to: number): Rules {
  const moves = { ...rules.moves }
  if (to === (kind.was ?? from)) delete moves[kind.id]
  else moves[kind.id] = to
  return { ...rules, moves }
}

export const confirmedOf = (card: GroupCard) => ({
  samples: card.samples,
  rules: card.rules,
  sizes: card.groups.map((g) => g.samples),
  add: card.add.map((f) => f.version),
})

export function sizeOf(group: Pick<Group, 'samples' | 'people'>) {
  const size = amount(group.samples, 'sample')
  return group.people && group.people !== group.samples
    ? size + ' from ' + (group.people === 1 ? 'one person' : group.people.toLocaleString('en-US') + ' people')
    : size
}

/** The range of the measured values. An answer about survival has to show that genes are meant. */
export const geneValues = (scale: string) =>
  'The study’s gene values ' + (scale.startsWith('whole') ? 'are ' : 'go ') + scale + '.'

export function peopleText(person: People, groups: Pick<Group, 'samples' | 'people' | 'repeated'>[]) {
  if (!person.known)
    return 'The study doesn’t record whether one person gave several samples. Each sample counts as a separate person.'
  const said = []
  if (person.several)
    said.push(
      (person.several === 1 ? 'One person has' : person.several.toLocaleString('en-US') + ' people have') +
        ' samples in more than one group. ' +
        (person.several < person.count / 4
          ? 'That is too few to compare each person with themselves, so their samples count as separate.'
          : 'The analysis has to compare each person with themselves.'),
    )
  if (groups.some((g) => g.repeated || (g.people && g.people < g.samples)))
    said.push('Some people gave several samples to one group. Each person counts once.')
  if (person.blank)
    said.push('For ' + amount(person.blank, 'sample') + ', the study doesn’t say whose ' + (person.blank === 1 ? 'it is.' : 'they are.'))
  return said.join(' ') || 'Every sample comes from a different person.'
}

// What to look at before confirming.
export function groupWarnings(card: Pick<GroupCard, 'groups' | 'beside'>) {
  const said = []
  const small = card.groups.filter((g) => g.samples < 3).map((g) => g.name)
  if (small.length)
    said.push(inQuotes(small) + (small.length === 1 ? ' has' : ' have') + ' fewer than three samples, so little can be concluded.')
  for (const b of card.beside.filter((b) => b.warn).slice(0, 3))
    said.push(
      'The groups also differ completely in ' + b.fact + ' (' +
        card.groups.map((g, i) => g.name + ': ' + b.groups[i]).join('; ') +
        '). The analysis can’t tell these two differences apart.',
    )
  return said
}

// Other facts without a value in common. Most are signs of the same condition, so this is no warning.
export function alsoApart(card: Pick<GroupCard, 'beside'>) {
  const facts = card.beside.filter((b) => b.apart && !b.warn).map((b) => b.fact)
  if (!facts.length) return ''
  const named = facts.length > 4 ? [...facts.slice(0, 3), facts.length - 3 + ' other facts'] : facts
  return 'The groups also have no value in common for ' + joined(named) + '. The analysis can’t tell such a difference from the one you ask about.'
}

// The same text for the approval card and for a finished answer.
export function groupingLines(made: Grouping) {
  const several = made.groups.length > 1
  const lines = made.groups.map((g, i) => ({
    name: g.name,
    text:
      sizeOf(g) + (several && i === made.compare ? ', which the others are compared with' : '') + '. Rule: ' + g.rule + '.' +
      (g.added ? ' You added ' + joined(g.added) + '.' : '') +
      (g.removed ? ' You left out ' + joined(g.removed) + '.' : ''),
  }))
  if (made.every) lines.push({ name: 'Every sample', text: made.every + '.' })
  lines.push({ name: 'Left out', text: made.left.toLocaleString('en-US') + ' of ' + amount(made.total, 'sample') +
    (made.shared ? ', ' + made.shared.toLocaleString('en-US') + ' of them because the first data have them too' : '') + '.' })
  return lines
}
