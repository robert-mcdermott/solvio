import { methodName, type StoragePlan } from './storageSummary.ts'

type Column = {
  name: string
  missing: number
  kind: 'identifier' | 'blocked_id' | 'numeric' | 'binary' | 'binary_numeric' | 'constant' | 'other'
}
type Table = {
  source: 0 | 1
  sheet: string | null
  rows: number
  columns: Column[]
  skipped?: 'label' | 'formula' | null
}
type Link = { left: number; right: number; key: string; matched: number }
export type Discovery = { tables: Table[]; links: Link[] }
export type Suggestion = {
  plan: StoragePlan
  title: string
  reason: string
  context: string
  rows: number
  unmatched: [number, number]
}
const normalize = (name: string) => name.toLowerCase().replace(/[ _-]+/g, ' ')
const binary = (c: Column) => c.kind === 'binary' || c.kind === 'binary_numeric'
const describe = (method: keyof typeof methodName) => {
  if (method === 'groups')
    return 'One numeric measure and two observed groups support a comparison of independent means.'
  if (method === 'regression')
    return 'The requested outcome and predictors are numeric. The model estimates conditional associations.'
  return 'Two numeric measures support a check for a linear association.'
}

export function suggestions(data: Discovery, request: StoragePlan) {
  const { tables, links } = data
  const paired = tables.some((t) => t.source === 1)
  const broad = request.discover === 'explore'
  const options: Suggestion[] = []
  let candidates = 0
  let limited = false
  function consider(left: Table, right?: Table, link?: Link) {
    if (request.key && link?.key !== request.key) return
    if (request.sheet && ![left, right].every((t) => !t?.sheet || t.sheet === request.sheet)) return
    const rows = link?.matched ?? left.rows
    if (left.skipped || right?.skipped || rows < 4) return
    const fields = [...left.columns, ...(right?.columns ?? [])]
    const distinct = (c: Column) =>
      fields.filter((f) => normalize(f.name) === normalize(c.name)).length === 1
    const spans = (cols: Column[]) =>
      !right ||
      (cols.some((c) => left.columns.includes(c)) && cols.some((c) => right.columns.includes(c)))
    function offer(cols: Column[]) {
      if (!spans(cols) || cols.some((c) => !distinct(c))) return
      candidates++
      let [y, ...x] = cols
      const method = request.method ?? (cols.some(binary) ? 'groups' : 'correlation')
      if (!request.method && method === 'groups' && binary(y)) [y, x[0]] = [x[0], y]
      if (
        y.kind !== 'numeric' ||
        x.some((c) =>
          method === 'groups'
            ? !binary(c)
            : c.kind !== 'numeric' && !(method === 'regression' && c.kind === 'binary_numeric'),
        ) ||
        cols.some(
          (c) =>
            Math.min(rows, (left.columns.includes(c) ? left.rows : right!.rows) - c.missing) <
            Math.max(4, cols.length + 1),
        )
      )
        return
      if (options.length >= 12) {
        limited = true
        return
      }
      const predictors = x.map((c) => c.name)
      const plan: StoragePlan = {
        format: request.format,
        field: y.name,
        predictors,
        method,
        key: link?.key,
        sheet: left.sheet ?? undefined,
        otherSheet: right?.sheet ?? undefined,
      }
      const context = [
        left.sheet,
        right?.sheet,
        link &&
          link.matched +
            ' matched on ' +
            link.key +
            ' out of ' +
            left.rows +
            ' and ' +
            right!.rows +
            ' rows',
      ]
        .filter(Boolean)
        .join(' · ')
      const reason =
        describe(method) +
        ' ' +
        (link ? 'Both files have complete, unique ' + link.key + ' values. ' : '') +
        'Missing by field before matching or exclusions — ' +
        cols.map((c) => c.name + ' ' + c.missing).join(', ') +
        '.'
      options.push({
        plan,
        context,
        reason,
        rows,
        unmatched: [left.rows - rows, right ? right.rows - rows : 0],
        title:
          methodName[method] +
          ' · ' +
          y.name +
          (method === 'groups' ? ' by ' : method === 'correlation' ? ' with ' : ' on ') +
          predictors.join(', '),
      })
    }
    if (broad) {
      const usable = fields.filter((c) => (c.kind === 'numeric' || binary(c)) && distinct(c))
      for (let i = 0; i < usable.length; i++) {
        for (const b of usable.slice(i + 1)) {
          if (options.length >= 12) {
            limited = true
            return
          }
          offer([usable[i], b])
        }
      }
    } else if (request.field && request.predictors) {
      const names = [request.field, ...request.predictors]
      const selected = names
        .map((n) => fields.find((c) => normalize(c.name) === normalize(n)))
        .filter((c): c is Column => !!c)
      if (selected.length === names.length && new Set(selected).size === names.length)
        offer(selected)
    }
  }
  if (paired) for (const link of links) consider(tables[link.left], tables[link.right], link)
  else for (const table of tables) consider(table)
  const blocked = tables.some((t) => t.columns.some((c) => c.kind === 'blocked_id'))
  const skipped = tables.some((t) => t.skipped)
  const automatic =
    !broad &&
    candidates === 1 &&
    options.length === 1 &&
    !skipped &&
    (!blocked || !!request.key) &&
    (request.key || options[0].unmatched.every((n) => !n))
      ? options[0]
      : undefined
  const guidance = options.length
    ? broad
      ? 'Choose a question to investigate. Recommendations use field types, without testing for significance.'
      : 'Check which worksheet and records you intend to analyze.'
    : paired && !links.some((l) => !request.key || request.key === l.key)
      ? blocked
        ? 'A candidate ID has missing or repeated values. Check the unit of observation before matching.'
        : 'No shared unique ID with overlapping values was found. Name a common key explicitly or check the source files.'
      : 'Check the field names and types below. Use at least four rows and select distinct measurements from each file. Binary outcomes and repeated observations need a different analysis.'
  return { options, automatic, guidance, limited }
}

export function verifyMatch(option: Suggestion, fit?: import('./storageSummary').Fit | null) {
  if (
    !fit ||
    fit.used + fit.missing !== option.rows ||
    fit.left_only !== option.unmatched[0] ||
    fit.right_only !== option.unmatched[1]
  )
    throw Error('The matched population changed between inspection and analysis. No result saved.')
}
