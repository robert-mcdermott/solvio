import type { StoragePlan } from './storageSummary'
import type { Dataset } from './dataset'
import type { Entry } from './libraryInput'
import { dictionarySchema, dictionary } from './dictionaryReview.ts'
import { versionEntry } from './fileReferences.ts'
import { checkSchema, schemaFields, restricted, type SchemaField } from './schemaPlanning.ts'
import { queryText, type StudyGoal, type StudyOption } from './libraryStudy.ts'

export type Link = { files: Entry[]; key?: string; dictionaries: Entry[] }
export const pinned = (f: Entry) => versionEntry(f, f.versions[0]).mention
export const stem = (name: string) => name.replace(/\.(csv|tsv)$/i, '').toLowerCase()
const bookSuffix = /(?:^|[._ -])(?:code[ _-]?book|(?:data[ _-]?)?dict(?:ionary)?)$/i
export const owner = (book: Entry) => stem(book.name).replace(bookSuffix, '')
export const isBook = (f: Entry) => bookSuffix.test(stem(f.name))
const id = /^(?:(?:participant|patient|subject|person|donor)[_ -]?)?id$/i

// Headings establish candidates only. Never use row order to infer a join.
export function studyLinks(entries: Entry[]): Link[] {
  const books = entries.filter(isBook)
  const data = entries
    .filter((f) => !isBook(f) && /\.(csv|tsv)$/i.test(f.name) && f.columns?.length)
    .slice(0, 20)
  const links: Link[] = []
  function add(files: Entry[], key?: string) {
    const dictionaries = books.filter(
      (b) =>
        b.project === files[0].project &&
        (!owner(b) || files.some((f) => stem(f.name) === owner(b))),
    )
    if (key || (dictionaries.length && files[0].versions[0].size <= 1024 ** 2))
      links.push({ files, key, dictionaries })
  }
  for (const [i, a] of data.entries()) {
    for (const b of data.slice(i + 1)) {
      if (a.project !== b.project) continue
      const shared = a.columns!.filter(
        (k) =>
          b.columns!.includes(k) &&
          (/(?:^|[_ -])(?:id|key)$/i.test(k) || /Id$|ID$/.test(k) || id.test(k)),
      )
      if (shared.length === 1 && id.test(shared[0])) add([a, b], shared[0])
    }
    if (schemaFields(a).length >= 2) add([a])
  }
  return links.sort(
    (a, b) => Number(!!b.key) - Number(!!a.key) || b.dictionaries.length - a.dictionaries.length,
  )
}

const clean = (s: string) =>
  !restricted.test(s.replace(/[_\W]+/g, ' ')) && !/https?:|\d{7}|\.(?:csv|tsv)\b/i.test(s)
export function linkedFields(link: Link, tables: Dataset[]) {
  const fields: SchemaField[] = []
  for (const [i, file] of link.files.entries()) {
    const eligible = schemaFields(file).filter((f) => f.label !== link.key)
    if (!eligible.length) throw Error('Each table needs at least one eligible measurement.')
    for (const f of eligible) {
      if (fields.some((c) => queryText(c.label) === queryText(f.label)))
        throw Error('Use distinct measurement headings across tables. Check ' + f.label + '.')
      fields.push({ id: 'c' + (fields.length + 1), table: i ? 'B' : 'A', label: f.label })
    }
  }
  if (fields.length > 100 || fields.length < 2)
    throw Error('Choose 2 to 100 eligible measurements in total.')
  if (tables.length !== link.dictionaries.length) throw Error('Check the dictionary versions.')
  const assigned = new Set<string>()
  for (const [i, table] of tables.entries()) {
    const book = link.dictionaries[i]
    if (
      !table.sha256 ||
      table.sha256 !== book.versions[0].sha256 ||
      book.project !== link.files[0].project
    )
      throw Error('The dictionary changed. Ask again.')
    const schema = dictionarySchema(table)
    if (!schema)
      throw Error('Use a dictionary with a variable column and a definition, label or unit.')
    const sources = table.columns.flatMap((c, i) =>
      /^(?:table|file|dataset|filename|table_name|file_name)$/i.test(c) ? [i] : [],
    )
    if (sources.length > 1) throw Error('Use one table column per dictionary.')
    let matched = 0
    // Combined codebooks often repeat the participant key for every source.
    // Its descriptions are never needed for measurement interpretation.
    if (table.rows.length > 100) throw Error('Use up to 100 rows per dictionary.')
    const rows = table.rows.filter((row) => row[schema.indices[0]] !== link.key)
    for (const [j, d] of dictionary({ ...table, rows }, schema.indices).entries()) {
      const f = fields.find((c) => c.label === d.field)
      if (!f) continue
      const file = link.files[f.table === 'A' ? 0 : 1]
      const name = rows[j][sources[0]]?.trim()
      if (owner(book) && owner(book) !== stem(file.name))
        throw Error('Check the dictionary file for ' + f.label + '.')
      if (
        sources.length &&
        (!name || ![file.name.toLowerCase(), stem(file.name)].includes(name.toLowerCase()))
      )
        throw Error('The dictionary table name does not match ' + f.label + '.')
      if (assigned.has(f.id))
        throw Error(
          'More than one definition for ' + f.label + '. Resolve competing dictionaries first.',
        )
      assigned.add(f.id)
      if (d.missing || d.transform)
        throw Error(
          'Review missing codes and transformations for ' +
            f.label +
            ' before planning. Supply analysis-ready data.',
        )
      const definition = [...new Set([d.label, d.definition, d.time].filter(Boolean))].join(', ')
      if (
        (definition &&
          (!clean(definition) || !/^[\p{L}\p{N}_ .()+%:/,-]{1,160}$/u.test(definition))) ||
        (d.unit && (!clean(d.unit) || !/^[\p{L}\p{N}_ .()+%:/-]{1,32}$/u.test(d.unit)))
      )
        throw Error('Use a short, plain measurement definition and unit for ' + f.label + '.')
      if (definition) f.definition = definition
      if (d.unit) f.unit = d.unit
      if (definition || d.unit) matched++
    }
    if (!matched)
      throw Error('No eligible definitions or units in ' + book.name + ' matched these headings.')
  }
  if (fields.reduce((n, c) => n + (c.definition?.length ?? 0) + (c.unit?.length ?? 0), 0) > 4000)
    throw Error('Shorten definitions and units to 4,000 characters total.')
  return fields
}

export const fieldText = (c: SchemaField) =>
  [c.table + ' · ' + c.label, c.definition, c.unit].filter(Boolean).join(' · ')
export function linkedStudy(
  raw: unknown,
  link: Link,
  fields: SchemaField[],
  question: string,
  goal: StudyGoal,
  model: string,
): StudyOption {
  const option = checkSchema(raw, link.files[0], question, goal, model, fields)
  const selected = option.fields.map((name) => fields.find((f) => f.label === name)!)
  if (new Set(selected.map((f) => f.table)).size !== link.files.length)
    throw Error('The proposed measurements do not use both tables. Check each file separately.')
  return {
    ...option,
    ...link,
    mapping: {
      ...option.mapping!,
      details: selected.map(fieldText),
      labels: selected.map(
        (f, i) =>
          option.mapping!.phrases[i] + ' (' + [f.label, f.unit].filter(Boolean).join(', ') + ')',
      ),
    },
  }
}

// Check the runner's proposed fit before submitting it. A follow-up or an
// unexpected panel must not silently change the reviewed analysis.
export function verifyReviewedFit(
  reviewed: NonNullable<StoragePlan['reviewed']>,
  plan?: StoragePlan,
) {
  const [x, y, ...adjustments] = reviewed.fields
  const predictors = [x, ...adjustments]
  if (
    !plan ||
    plan.method !== 'investigation' ||
    plan.key !== reviewed.key ||
    plan.field !== y ||
    plan.unit ||
    plan.event ||
    (plan.family && plan.family !== 'logistic') ||
    plan.predictors?.length !== predictors.length ||
    plan.predictors.some((value, i) => value !== predictors[i])
  )
    throw Error(
      'The runner could not reproduce the reviewed link and measurements. Check the identifier and field names. No model was fitted.',
    )
}

export function mappingRecord(option: StudyOption) {
  const m = option.mapping
  if (!m) return ''
  const books = option.dictionaries?.map(pinned).join(', ')
  return (
    'Mapping reviewed · ' +
    m.model +
    ' · ' +
    m.phrases.map((p, i) => p + ' → ' + (m.details?.[i] ?? option.fields[i])).join(', ') +
    (books ? '\nDictionary · ' + books : '') +
    '\n'
  )
}
