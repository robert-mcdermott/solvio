import type { Entry } from './libraryInput'
import { privateColumn } from './tableGuide.ts'
import { matchMeasurement, queryText, type StudyGoal, type StudyOption } from './libraryStudy.ts'

export type SchemaRoute = {
  model: string
  provider: string
  route: string
  modelVersion: string
  reasoning: string
}
export type SchemaField = {
  id: string
  label: string
  table?: 'A' | 'B'
  definition?: string
  unit?: string
}

export const restricted =
  /\b(?:initials?|first|last|full name|identifiers?|record|names?|date|dob|address|zip|postal|mrn|phone|contact|email|ssn|id|url|password|secret|token|accession|barcode|notes?|comments?|instructions?|prompt|ignore|system|assistant|execute|code|command|send|return)\b/i
export function schemaFields(file: Entry): SchemaField[] {
  return (file.columns ?? []).flatMap((label, i) => {
    const plain = label.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\W]+/g, ' ')
    if (
      privateColumn(label) ||
      privateColumn(plain) ||
      restricted.test(plain) ||
      /(?:ID|DOB|MRN|Email)$/.test(label) ||
      !/^[\p{L}\p{N}_ .()+%:/-]{1,60}$/u.test(label) ||
      /https?:|[0-9]{7}/i.test(label)
    )
      return []
    return [{ id: 'c' + (i + 1), label }]
  })
}

const norm = (s: string) => s.toLowerCase().trim().replace(/\s+/g, ' ')
const units =
  /\b(?:(?:mg|ug|ng|pg|g|mmol|umol|mol) (?:dl|l|kg|ml)|kg|g|mg|lbs?|cm|mm ?hg|years?|days?|weeks?|months?)\b/g
function checkMeaning(phrase: string, field: SchemaField, fields: SchemaField[]) {
  const { label, definition, unit } = field
  const requested = queryText(phrase),
    actual = queryText([label, definition, unit].filter(Boolean).join(' '))
  const required = requested.match(units) ?? []
  const concept = (text: string) =>
    text
      .replace(units, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .replace(/ (?:in|at)$/, '')
  const term = concept(requested)
  const known = fields.filter((f) =>
    [f.label, f.definition].some(
      (s) =>
        s &&
        (matchMeasurement(requested, queryText(s)) === 'direct' ||
          (f.table &&
            term &&
            concept(queryText(s)) === term &&
            required.every((u) => queryText([s, f.unit].join(' ')).match(units)?.includes(u)))),
    ),
  )
  if (field.table && !known.length && term) {
    const related = fields.filter(
      (f) => f.definition && (' ' + queryText(f.definition) + ' ').includes(' ' + term + ' '),
    )
    if (related.length > 1)
      throw Error(
        'Several definitions mention ' + phrase + '. Specify the measurement, visit or units.',
      )
  }
  if (known.length && (known.length !== 1 || known[0].label !== label))
    throw Error('The mapping conflicts with a named field. Check ' + phrase + '.')
  if (
    /\bbaseline\b/.test(requested) &&
    (!/\b(?:baseline|bl|t0)\b/.test(actual) ||
      /\b(?:post|after|change|follow up|followup)\b/.test(actual))
  )
    throw Error('I could not verify baseline timing for ' + label + '.')
  const observed: string[] = actual.match(units) ?? []
  if (unit) {
    const declared = queryText(unit)
    const stated = queryText([label, definition].filter(Boolean).join(' ')).match(units) ?? []
    const scale = (u: string) =>
      u.replace(/^(years?|months?|weeks?|days?|lbs?)$/, (s) => s.replace(/s$/, ''))
    if (
      [...required, ...stated].some(
        (u) =>
          scale(u) !== scale(declared) &&
          !new RegExp('(?:^| )' + u + ' [0-9]+(?: |$)').test(actual),
      )
    )
      throw Error('The dictionary units conflict with the question or heading for ' + label + '.')
  }
  if (required.some((u) => !observed.includes(u)))
    throw Error('Check the units or timing for ' + label + ' before fitting.')
  const time = requested.match(/\b(?:week|month|day|visit) \d+\b/)
  if (time && actual.match(/\b(?:week|month|day|visit) \d+\b/g)?.some((t) => t !== time[0]))
    throw Error('Conflicting visit descriptions for ' + label + '.')
  if (time && !(' ' + actual + ' ').includes(' ' + time[0] + ' '))
    throw Error('Check the visit for ' + label + '.')
}

function object(raw: unknown, keys: string[]) {
  if (
    !raw ||
    typeof raw !== 'object' ||
    Array.isArray(raw) ||
    Object.keys(raw).length !== keys.length ||
    keys.some((k) => !Object.hasOwn(raw, k))
  )
    throw Error('The proposed mapping has an unexpected format.')
  return raw as Record<string, unknown>
}

// No executable expressions, model choices, events, values or filters are accepted.
// Unknown abbreviations still require review of the actual field assignments.
export function checkSchema(
  raw: unknown,
  file: Entry,
  question: string,
  goal: StudyGoal,
  model: string,
  fields = schemaFields(file),
): StudyOption {
  const plan = object(raw, ['exposure', 'outcome', 'adjustments'])
  if (!Array.isArray(plan.adjustments) || plan.adjustments.length > 4)
    throw Error('Check the proposed adjustment list.')
  const roles = [plan.exposure, plan.outcome, ...plan.adjustments].map((v) =>
    object(v, ['phrase', 'column']),
  )
  const phrases = roles.map(({ phrase }) => {
    if (
      typeof phrase !== 'string' ||
      !phrase.trim() ||
      phrase.length > 100 ||
      !norm(question).includes(norm(phrase))
    )
      throw Error('A proposed measurement was absent from your question.')
    return phrase
  })
  // A shortened phrase must not discard an explicit unit or visit. In
  // familiar sentence forms the parser also checks these per field below.
  const qualifiers = (s: string) => {
    const name = queryText(s)
    return [
      ...(name.match(units) ?? []),
      ...(name.match(/\b(?:baseline|(?:week|month|day|visit) \d+)\b/g) ?? []),
    ].sort()
  }
  if (
    !goal.terms.length &&
    qualifiers(question).join() !== phrases.flatMap(qualifiers).sort().join()
  )
    throw Error('The proposed fields omit requested units or timing. Name the exact headings.')
  const primary = norm(question).split(/\b(?:adjust\w*|control\w*|account\w*|correct\w*) for /)[0]
  const x = primary.indexOf(norm(phrases[0])),
    y = primary.indexOf(norm(phrases[1]))
  if (
    x < 0 ||
    y < 0 ||
    (x < y &&
      /\b(?:var(?:y|ies) with|differ(?:s)? by|depend(?:s)? on)\b/.test(primary.slice(x, y))) ||
    (y < x && /\b(?:predicts?|helps? explain)\b/.test(primary.slice(y, x)))
  )
    throw Error('Check the proposed predictor and outcome direction.')
  const adjustments = question
    .replace(/[.!?]+$/, '')
    .replace(
      / (?:from|using|in|with) (?:my|our|the project|this project) (?:saved |uploaded |library )?(?:data|files?|datasets?|library)$/i,
      '',
    )
    .split(
      /,? (?:after )?(?:adjust(?:ed|ing)?|controll?ing|control(?:led)?|account(?:ing)?|correct(?:ing|ed)?) for /i,
    )
  const expected = goal.terms.length
    ? goal.terms.slice(2)
    : (adjustments[1]?.split(/,\s*(?:and )?| and /i) ?? [])
  if (
    adjustments.length > 2 ||
    expected.length !== plan.adjustments.length ||
    expected.some((a, i) => queryText(a) !== queryText(phrases[i + 2])) ||
    (!expected.length &&
      /\b(?:adjust\w*|control\w* for|account\w* for|covariates?|holding \w+ constant)\b/i.test(
        question,
      ))
  )
    throw Error(
      'The proposed adjustments differ from your question. Name all adjustments after “adjusting for”.',
    )
  if (
    goal.terms.length &&
    goal.terms
      .slice(0, 2)
      .some((term, i) => !(' ' + queryText(term) + ' ').includes(' ' + queryText(phrases[i]) + ' '))
  )
    throw Error(
      'The predictor or outcome differs from your question. Check the direction of the association.',
    )
  if (new Set(phrases.map(queryText)).size !== phrases.length)
    throw Error('Use distinct measurements for each role.')
  const missing = phrases.filter((_, i) => roles[i].column === null)
  if (missing.length)
    throw Error(
      'No clear match for ' +
        missing.join(', ') +
        '. Check the headings or supply the missing measurements.',
    )
  const labels = roles.map(({ column }, i) => {
    const field = fields.find((f) => f.id === column)
    if (!field) throw Error('A proposed column is unavailable for analysis.')
    checkMeaning(goal.terms[i] ?? phrases[i], field, fields)
    if (goal.terms[i] && queryText(goal.terms[i]) !== queryText(phrases[i]))
      checkMeaning(phrases[i], field, fields)
    return field.label
  })
  if (new Set(labels).size !== labels.length) throw Error('The same column cannot fill two roles.')
  return { files: [file], fields: labels, proxy: true, mapping: { model, phrases } }
}
