import type { Dataset } from './dataset.ts'
import { selectedPairs, pairCounts } from './measurementData.ts'
import { contrast, visitGrid } from './longitudinal.ts'
import type { Mapping } from './measurementPlan.ts'

// Label checks use original headers, even when the model saw aliases.
// These guard against common conflicts. Only the researcher can confirm equivalence.
const normalize = (s: string) => s.toLowerCase().replace(/[_-]/g, ' ').trim()
const identifier = /\b(?:id|identifier|mrn|uuid|participant number|subject number)\b/i
const day = /\b(?:day|days|studyday)\b/i
const otherTime =
  /\b(?:seconds?|minutes?|mins?|hours?|hrs?|weeks?|months?|years?|age|date|timestamp|visit number|visit index)\b/i
const units = /(?:\s*[(\[]\s*([^()[\]]+)\s*[)\]])$/
const timepoint = /\b(?:week|day|month|year|visit)\s*(\d+)\b/i

export function headerUnit(label: string) {
  return label.match(units)?.[1].trim()
}

function endpoint(label: string) {
  return normalize(label.replace(units, ''))
    .replace(/\b(?:day|week|month|year|visit)\s*\d+\b/g, '')
    .replace(
      /\b(?:baseline|pre|post|before|after|follow ?up|enrollment|start|end|final|treatment)\b/g,
      '',
    )
    .replace(/\s+/g, ' ')
    .trim()
}

export function checkMapping(mapping: Mapping, table: Dataset, question: string) {
  const { participant, first, second, operation, schedule } = mapping
  if (
    /\b(?:percent(?:age)? change|relative change|fold change|median change|p[ -]?values?|paired t[ -]?test|adjust(?:ed)? for|impute|imputation|regression|independent groups?)\b|%\s*change/i.test(
      question,
    )
  )
    throw Error(
      'The proposed mean change does not cover the requested method. Review the question before proceeding.',
    )
  const headers = table.columns.map(normalize)
  const a = normalize(first),
    b = normalize(second)
  if (
    identifier.test(a) ||
    identifier.test(b) ||
    (participant &&
      !identifier.test(normalize(participant)) &&
      headers.some((h) => identifier.test(h)))
  )
    throw Error(
      'Check the participant identifier. An ID may have been used as a measurement or assigned to the wrong role.',
    )
  if (operation === 'visits') {
    if (
      (first && (otherTime.test(a) || (!day.test(a) && headers.some((h) => day.test(h))))) ||
      (day.test(b) && !day.test(a))
    )
      throw Error(
        'The proposed time column must contain elapsed study days. Check the units and score column.',
      )
    if (
      first &&
      table.rows.some((row) => !/^[+-]?\d+$/.test(row[table.columns.indexOf(first)].trim()))
    )
      throw Error('The proposed study day column contains missing or non-integer days.')
  } else {
    const start = a.match(timepoint),
      end = b.match(timepoint)
    if (
      start &&
      end &&
      normalize(start[0]).replace(/\d+/, '').trim() ===
        normalize(end[0]).replace(/\d+/, '').trim() &&
      Number(start[1]) >= Number(end[1])
    )
      throw Error('The proposed visits are out of order. Verify baseline and follow-up.')
    if (
      start &&
      Number(start[1]) !== 0 &&
      /\bbaseline\b/i.test(question) &&
      headers.some((h) => /\bbaseline\b/.test(h))
    )
      throw Error(
        'A later visit was selected despite an available baseline. Check the visit order.',
      )
    const u = headerUnit(first),
      v = headerUnit(second)
    if (u && v && u !== v)
      throw Error(
        'The two headers indicate different units or annotations. Confirm compatible measurements manually.',
      )
    if (endpoint(first) && endpoint(second) && endpoint(first) !== endpoint(second))
      throw Error(
        'The two visit headers appear to describe different endpoints. Check the measurements manually.',
      )
  }
  const outcome = endpoint(second)
  const request = ' ' + normalize(question).replace(/[.,?!]/g, ' ') + ' '
  if (
    outcome &&
    !request.includes(' ' + outcome + ' ') &&
    table.columns.some((label) => {
      const alternative = endpoint(label)
      return (
        label !== participant &&
        label !== first &&
        alternative.length >= 3 &&
        alternative !== outcome &&
        !identifier.test(alternative) &&
        !day.test(alternative) &&
        request.includes(' ' + alternative + ' ')
      )
    })
  )
    throw Error(
      'A different column matches the requested outcome. Verify the endpoint before applying.',
    )
  if (operation === 'paired' && outcome && !request.includes(' ' + outcome + ' ')) {
    // Two endpoints measured on the same visits can both yield valid-looking pairs.
    const baselines = new Set(
      table.columns.filter((label) => /\bbaseline\b/.test(normalize(label))).map(endpoint),
    )
    const followups = new Set(
      table.columns.filter((label) => timepoint.test(normalize(label))).map(endpoint),
    )
    if ([...baselines].filter((label) => label && followups.has(label)).length > 1)
      throw Error(
        'More than one outcome has baseline and follow-up columns. Name the outcome in the question or map it manually.',
      )
  }
  if (!participant || !first || !second || (operation === 'visits' && !schedule)) return
  const grid = schedule
    ? visitGrid(table, participant, first, { ...schedule, endpoint: second })
    : undefined
  const pairs = grid ? contrast(grid) : selectedPairs(table, participant, first, second)
  const { included } = pairCounts(pairs)
  if (included < 2)
    throw Error(
      'The proposal leaves fewer than two complete pairs. Check the columns and visit windows.',
    )
  return { included, total: pairs.length, outside: grid?.outside }
}
