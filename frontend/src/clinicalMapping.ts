import type { Entry } from './libraryInput'
import type { Dataset } from './dataset'
import { dictionary, dictionarySchema, scale } from './dictionaryReview.ts'
import { isBook, owner, stem } from './linkedSchema.ts'
import { matchMeasurement, queryText } from './libraryStudy.ts'
import { discoverClinical, type ClinicalGoal } from './clinicalDiscovery.ts'

// Names in the fit describe the virtual view. Each binding retains the exact
// source column and units for discovery, verification, refits and export.
export type FieldBinding = {
  source: number
  column: string
  field: string
  unit: string
  target: string
  unitColumn: string | null
}
type Book = { file: Entry; table: Dataset }
type Definition = ReturnType<typeof dictionary>[number] & { book: Entry; units: string | null }

export function clinicalBooks(files: Entry[], project?: string) {
  return files.filter(
    (f) =>
      isBook(f) &&
      f.project === (project ?? null) &&
      (!owner(f) ||
        files.some((data) => data.project === f.project && stem(data.name) === owner(f))) &&
      !!f.columns?.length &&
      !!dictionarySchema({ columns: f.columns }),
  )
}

function definitions(files: Entry[], books: Book[]) {
  const mapped = new Map<string, Map<string, Definition>>()
  for (const { file, table } of books) {
    if (!isBook(file) || !table.sha256 || table.sha256 !== file.versions[0].sha256)
      throw Error('The dictionary version changed. Ask the question again.')
    const schema = dictionarySchema(table)
    if (!schema || table.rows.length > 100)
      throw Error('Use up to 100 dictionary rows with a variable and label, definition or unit.')
    const index = (pattern: RegExp) => {
      const hits = table.columns.flatMap((c, i) => (pattern.test(queryText(c)) ? [i] : []))
      if (hits.length > 1)
        throw Error(
          'Use one table column and at most one unit column reference in each dictionary.',
        )
      return hits[0]
    }
    const source = index(/^(?:table|file|dataset|filename|table name|file name)$/)
    const units = index(/^(?:unit|units) (?:column|field)$/)
    for (const row of table.rows) {
      const d = dictionary({ ...table, rows: [row] }, schema.indices)[0]
      const name = row[source]?.trim().toLowerCase()
      const matches = files.filter(
        (f) =>
          file.project === f.project &&
          (!owner(file) || owner(file) === stem(f.name)) &&
          (!name || name === f.name.toLowerCase() || name === stem(f.name)) &&
          f.columns!.includes(d.field),
      )
      if (
        name &&
        !matches.length &&
        files.some(
          (f) =>
            file.project === f.project && (name === f.name.toLowerCase() || name === stem(f.name)),
        )
      )
        throw Error(
          'A dictionary entry for ' + name + ' has no matching column. Check the file version.',
        )
      for (const f of matches) {
        const fields = mapped.get(f.id) ?? new Map<string, Definition>()
        if (fields.has(d.field))
          throw Error(
            'Multiple definitions for ' +
              d.field +
              ' in ' +
              f.name +
              '. Resolve the dictionary conflict first.',
          )
        fields.set(d.field, { ...d, book: file, units: row[units]?.trim() || null })
        mapped.set(f.id, fields)
      }
    }
  }
  return mapped
}

const person =
  /^(?:pid|subjectid|patientid|personid|participantid|(?:participant|subject|patient|person) (?:id|identifier|number|key))$/
const time =
  /^(?:(?:lab|visit|draw|sample|specimen|collection|measurement|elapsed) )?(?:time|offset|days?|weeks?|hours?|minutes?)(?: since (?:baseline|enrollment|entry))?$/
const follow =
  /^(?:survival time|follow ?up|follow ?up (?:time|duration|days?|weeks?|hours?)|time to event)$/
const concentration = /^(?:kg|g|mg|[uµμ]g|ng|pg|mol|mmol|[uµμ]mol|nmol)\/(?:L|dL|mL|[uµμ]L)$/
const clocks: Record<string, string> = {
  d: 'days',
  day: 'days',
  days: 'days',
  week: 'weeks',
  weeks: 'weeks',
  wk: 'weeks',
  h: 'hours',
  hr: 'hours',
  hour: 'hours',
  hours: 'hours',
  min: 'minutes',
  minute: 'minutes',
  minutes: 'minutes',
}
function clock(raw: string) {
  return Object.hasOwn(clocks, raw) ? clocks[raw] : undefined
}
function requested(term: string) {
  const hit = term.match(/^(.+?) in ([^ ]+\/[^ ]+)$/i)
  if (hit && !concentration.test(hit[2]))
    throw Error('Check the requested concentration unit and capitalization.')
  return { name: hit?.[1] ?? term, target: hit?.[2] ?? '' }
}
function unitInHeader(column: string) {
  const m = column.match(
    /(?:[ _.-]|\()((?:kg|g|mg|[uµμ]g|ng|pg|mol|mmol|[uµμ]mol|nmol))[/_]([dumµμ]?L)\)?$/i,
  )
  return m
    ? { base: column.slice(0, m.index).trim(), unit: m[1] + '/' + m[2].replace(/l$/, 'L') }
    : undefined
}

function bind(
  file: Entry,
  column: string,
  d: Definition | undefined,
  measures: ReturnType<typeof requested>[],
  goal: ClinicalGoal,
) {
  const header = unitInHeader(column)
  const label = queryText(d?.label || d?.definition || header?.base || column)
  const raw = queryText(header?.base || column)
  const role = person.test(label) || person.test(raw)
  // Do not turn an explicitly declared alternative identifier into a participant key.
  if (person.test(raw) && d?.label && !person.test(label))
    throw Error('Confirm that ' + column + ' is a participant identifier in the dictionary.')
  const duration = goal.event && (follow.test(label) || follow.test(raw))
  const offset = time.test(label) || time.test(raw)
  const hits = measures.filter(({ name }, i) => {
    if (!i && goal.trend) return false
    const term = queryText(name).replace(/^baseline /, '')
    return [label, raw, queryText(d?.definition || '')].some(
      (s) => s && matchMeasurement(term, s) === 'direct',
    )
  })
  if (!role && !duration && !offset && !hits.length) return
  if (d && (d.transform || d.missing))
    throw Error('Resolve missing codes or transformations for ' + column + ' before linking.')
  let field = column,
    unit = '',
    target = ''
  const unitColumn = d?.units ?? null
  if (d?.coding && (role || duration || offset || unitColumn || d.unit))
    throw Error(
      'Resolve coding for ' +
        column +
        ' before treating the field as an identifier or continuous measurement.',
    )
  if (role) {
    if (unitColumn || d?.unit) throw Error('Check the identifier definition for ' + column + '.')
    field = 'participant_id'
  } else if (duration || offset) {
    const inferred = [raw, label]
      .map((n) => clock(n.split(' since ')[0].split(' ').at(-1)!))
      .filter(Boolean)
    const declared = clock(d?.unit || '')
    if (
      new Set([...inferred, ...(declared ? [declared] : [])]).size > 1 ||
      (d?.unit && !declared) ||
      unitColumn
    )
      throw Error(
        'Check conflicting or unsupported time units for ' +
          column +
          '. Use a single elapsed clock per table.',
      )
    unit = declared ?? inferred[0] ?? ''
    if (!unit) {
      if (d && offset && !duration)
        throw Error('Specify an elapsed time unit for ' + column + ' in the dictionary.')
      return
    }
    field = duration ? 'follow_up_days' : 'day'
    target = 'days'
  } else {
    if (hits.length !== 1)
      throw Error('Check competing meanings for ' + column + '. Name distinct measurements.')
    const hit = hits[0]
    if (
      d?.label &&
      !matchMeasurement(queryText(hit.name).replace(/^baseline /, ''), label) &&
      !matchMeasurement(queryText(hit.name).replace(/^baseline /, ''), queryText(d.definition))
    )
      throw Error('Check the dictionary label for ' + column + ' before using this measurement.')
    if (header && d?.unit && header.unit !== d.unit)
      throw Error('The heading and dictionary disagree on units for ' + column + '.')
    if (unitColumn && (!file.columns!.includes(unitColumn) || unitColumn === column || header))
      throw Error('Check the row-level unit field for ' + column + '.')
    unit = unitColumn ? '' : d?.unit || header?.unit || ''
    target = hit.target || d?.unit || unit
    if (
      (unitColumn && !concentration.test(target)) ||
      (hit.target &&
        !unitColumn &&
        (!concentration.test(unit) || scale(unit)?.[0] !== scale(target)?.[0]))
    )
      throw Error(
        'Cannot convert ' +
          column +
          ' from ' +
          (unit || 'unknown units') +
          ' to ' +
          target +
          '. Check the measurement and unit in the dictionary.',
      )
    if (!/^[a-zA-Zµμ%/0-9 ._-]{0,24}$/.test(unit)) throw Error('Check the unit for ' + column + '.')
    field = queryText(hit.name)
      .replace(/^baseline /, '')
      .replaceAll(' ', '_')
    if (/^baseline /.test(label) || /^baseline /.test(raw)) field = 'baseline_' + field
  }
  if (field === column && !d && unit === target && !unitColumn) return
  return { column, field, unit, target, unitColumn }
}

export function mappedClinical(goal: ClinicalGoal, entries: Entry[], books: Book[]) {
  if (goal.requireDictionary && !books.length)
    throw Error(
      'Add a dictionary.csv with indexed variable and label or unit headings in this folder.',
    )
  const files = entries.filter(
    (f) => !isBook(f) && f.columns?.length && /\.(csv|tsv)$/i.test(f.name),
  )
  const metadata = definitions(files, books)
  const measures = goal.terms.map(requested)
  const views = files
    .filter((file) =>
      file.columns!.some((c) => {
        const d = metadata.get(file.id)?.get(c)
        return person.test(queryText(c)) || person.test(queryText(d?.label || d?.definition || ''))
      }),
    )
    .map((file) => {
      const fields = metadata.get(file.id)
      const bindings = file.columns!.flatMap(
        (c) => bind(file, c, fields?.get(c), measures, goal) ?? [],
      )
      const columns = file.columns!.map((c) => bindings.find((b) => b.column === c)?.field ?? c)
      if (new Set(columns).size !== columns.length && bindings.length)
        throw Error(
          'More than one column maps to the same role in ' +
            file.name +
            '. Name distinct measurements or check the dictionary.',
        )
      return { file, view: { ...file, columns }, fields, bindings }
    })
  const found = discoverClinical(
    { ...goal, terms: measures.map((m) => m.name) },
    views.map((v) => v.view),
  )
  for (const option of found.choices) {
    const selected = option.files.map((f) => views.find((v) => v.file.id === f.id)!)
    const dictionaries = new Set<Entry>()
    const bindings = selected.flatMap(({ bindings, fields }, source) =>
      bindings.map((b) => {
        const d = fields?.get(b.column)
        if (d) dictionaries.add(d.book)
        return { ...b, source }
      }),
    )
    option.files = selected.map((v) => v.file)
    const origins = new Set(
      selected.flatMap(({ bindings, fields }) =>
        bindings
          .filter((b) => b.field === 'day' || b.field === 'follow_up_days')
          .flatMap((b) => {
            const def = fields?.get(b.column)
            const origin =
              def?.time ||
              [def?.label, def?.definition, b.column]
                .map((s) => queryText(s || '').match(/ since (.+)$/)?.[1])
                .find(Boolean)
            return origin ? [queryText(origin).replace(/^since /, '')] : []
          }),
      ),
    )
    if (origins.size > 1)
      throw Error(
        'Visit and follow-up clocks have different time origins. Align the start dates before linking.',
      )
    if (bindings.length) {
      option.clinical!.bindings = bindings
      option.dictionaries = [...dictionaries]
    }
  }
  if (goal.requireDictionary) {
    found.choices = found.choices.filter((o) => o.dictionaries?.length)
    if (!found.choices.length)
      found.gap =
        'No linked plan matched the dictionary. Check the table names, variables and units. ' +
        found.gap
  }
  return found
}
export function bindingText(b: FieldBinding) {
  const unit = b.unitColumn ? 'units from ' + b.unitColumn : b.unit
  return (
    'File ' +
    (b.source + 1) +
    ' · ' +
    b.column +
    (unit ? ' (' + unit + ')' : '') +
    ' → ' +
    b.field +
    (b.target ? ' (' + b.target + ')' : '')
  )
}
