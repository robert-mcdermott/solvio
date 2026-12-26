import { methodName, type StoragePlan } from './storageSummary.ts'

type Column = {
  name: string
  extreme?: number
  issue?: 'mixed_codes' | 'label_variants' | 'mixed_type' | null
  missing: number
  repeated?: boolean
  kind: 'identifier' | 'blocked_id' | 'numeric' | 'binary' | 'binary_numeric' | 'constant' | 'other'
}
type Table = {
  source: 0 | 1 | 2 | 3
  sheet: string | null
  rows: number
  columns: Column[]
  skipped?: 'label' | 'formula' | null
}
type Link = { left: number; right: number; key: string; matched: number }
export type Panel = {
  timing?: {
    lab: number
    anchor: number
    days: number
    prior: number
    distinct: number
    oldest: number
  } | null
  key: string
  visit: string
  many: number[]
  rows: number[]
  people: number[]
  common: number
  participants: number
  matched: number
  baseline: number
}
export type Discovery = { tables: Table[]; links: Link[]; panel?: Panel | null }
export type Suggestion = {
  plan: StoragePlan
  title: string
  reason: string
  context: string
  rows: number
  unmatched: [number, number]
  origins?: number[]
  panel?: Panel
}
const normalize = (name: string) => name.toLowerCase().replace(/[ _-]+/g, ' ')
const binary = (c: Column) => c.kind === 'binary' || c.kind === 'binary_numeric'
const describe = (method: keyof typeof methodName) => {
  if (method === 'investigation')
    return 'Compare observed and complete records, then check the exposure estimate under alternative adjustments and missing-data assumptions.'
  if (method === 'groups')
    return 'One numeric measure and two observed groups support a comparison of independent means.'
  if (method === 'regression')
    return 'The requested outcome and predictors are numeric. The model estimates conditional associations.'
  return 'Two numeric measures support a check for a linear association.'
}

// Reuse the same outcome and adjustment checks as a single table. Preserve
// ambiguous measurements, collapsing only the two verified keys.
export function panelColumns(data: Discovery) {
  const p = data.panel!
  return data.tables.flatMap((t) =>
    t.columns.filter((c) =>
      c.name === p.key
        ? t.source === 0
        : c.name !== p.visit || !p.many.includes(t.source) || t.source === p.many[0],
    ),
  )
}
function owner(data: Discovery, name: string) {
  return data.tables.find((t) => t.columns.some((c) => normalize(c.name) === normalize(name)))
    ?.source
}

export function normalizeTimeUnit(name: string) {
  return name.match(/(?:^|[ ._-])(day|week|month|year)s?$/i)?.[1].toLowerCase()
}

export function codingWarning(data: Discovery, selected: string[]) {
  const names = new Set(selected.map(normalize))
  const warnings = data.tables.flatMap((t) =>
    t.columns.flatMap((c) => {
      if (!c.issue || !names.has(normalize(c.name))) return []
      const reason = {
        mixed_codes:
          'uses multiple binary coding schemes. Check what each code means and use one scheme',
        label_variants:
          'contains labels that differ only in case, spacing or numeric formatting. Confirm the intended groups',
        mixed_type:
          'mixes numbers with text. Check for missing-value codes, reporting limits or units stored alongside numbers',
      }[c.issue]
      return 'File ' + (t.source + 1) + ' · ' + c.name + ' ' + reason + '.'
    }),
  )
  return warnings.length
    ? warnings.join(' ') + ' No values were recoded. Correct the file and retry.'
    : ''
}

export function suggestions(data: Discovery, request: StoragePlan) {
  const p = data.panel
  if (!p || request.method !== 'investigation') return flatSuggestions(data, request)
  const stop = (guidance: string) => ({
    options: [] as Suggestion[],
    automatic: undefined,
    guidance,
    limited: false,
  })
  const outcome = request.event ?? request.field
  if (!outcome) return stop('Identify one clinical outcome or repeated measurement.')
  if (request.previous && (request.key !== p.key || request.visit !== p.visit))
    return stop('The participant or visit key changed. Reopen the original investigation.')
  const warning = codingWarning(data, [
    outcome,
    ...(request.predictors ?? []),
    ...(request.field ? [request.field] : []),
  ])
  if (warning) return stop(warning)
  const repeated = p.many.includes(owner(data, outcome) ?? -1)
  if (
    request.longitudinal &&
    (!repeated || !/^(?:visit )?(?:days?|weeks?|months?|years?)$/i.test(normalize(p.visit)))
  )
    return stop(
      'Use a continuous visit-level outcome with elapsed days, weeks, months or years for a linked mixed model.',
    )
  const updated = request.unit === 'updated'
  if (updated && (repeated || !request.event || p.many.length !== 1 || !normalizeTimeUnit(p.visit)))
    return stop(
      'Use one repeated exposure table with elapsed time and a separate participant table with duration and event.',
    )
  const unit = repeated ? 'visit' : updated ? 'updated' : 'baseline'
  if ((request.unit && request.unit !== unit) || outcome === p.visit || (repeated && request.event))
    return stop('Use a continuous visit outcome or a single clinical outcome for each participant.')
  if (!repeated && !p.baseline)
    return stop(
      'A participant outcome needs a verified baseline. Supply a day, week, month or year offset of 0, or prepare a participant-level table.',
    )
  const rows = repeated ? p.matched : p.baseline
  if (rows < 12 || (repeated && p.participants < 12))
    return stop('At least 12 matched participants are needed for this analysis.')
  const columns = panelColumns(data).map((c) =>
    c.name === p.key
      ? { ...c, kind: 'identifier' as const, repeated }
      : c.name === p.visit &&
          c.kind === 'binary_numeric' &&
          /^(?:visit )?(?:days?|weeks?|months?|years?)$/i.test(normalize(p.visit))
        ? { ...c, kind: 'numeric' as const }
        : c.kind === 'blocked_id'
          ? { ...c, kind: 'identifier' as const }
          : c,
  )
  const result = flatSuggestions(
    { tables: [{ source: 0, columns, sheet: null, rows: Math.max(...p.rows) }], links: [] },
    { ...request, key: undefined, participant: repeated ? p.key : undefined },
  )
  const choice = result.automatic
  if (!choice) return stop(result.guidance)
  const plan = choice.plan
  const fields = [plan.field!, ...plan.predictors!, ...(plan.event ? [plan.event] : [])]
  const origins = fields.map((c) => (p.timing && c === p.visit ? p.timing.anchor : owner(data, c)!))
  if (
    p.many.includes(origins[0]) !== repeated ||
    (!repeated && (fields.includes(p.visit) || !origins.some((i) => p.many.includes(i))))
  )
    return stop(
      'Use a participant-level endpoint and at least one baseline measurement from the visit records.',
    )
  if (!request.previous && data.tables.some((t) => !origins.includes(t.source)))
    return stop(
      'A file has no selected measurement. Reference just the files needed for this question or include a field from each.',
    )
  if (
    updated &&
    (normalizeTimeUnit(p.visit) !== normalizeTimeUnit(plan.field!) ||
      !p.many.includes(origins[1]) ||
      origins.slice(2).some((i) => p.many.includes(i)) ||
      plan.categorical?.includes(plan.predictors![0]) ||
      plan.previous)
  )
    return stop(
      'Ask a new time-to-event question with one numeric changing exposure, baseline adjustments and matching units in the visit and duration headers.',
    )
  const timing = p.timing
  if (
    timing?.days !== request.window?.days ||
    (timing &&
      (!repeated ||
        timing.anchor !== origins[0] ||
        timing.lab !== origins[1] ||
        normalize(request.window!.exposure) !== normalize(plan.predictors![0])))
  )
    return stop(
      'Use an exposure from the laboratory table and an outcome from a separate visit table. Restate the exposure and time window together.',
    )
  if (timing) plan.window = { exposure: plan.predictors![0], days: timing.days }
  if (request.bindings) plan.bindings = request.bindings
  Object.assign(plan, { unit, visit: p.visit, key: p.key })
  choice.panel = p
  choice.origins = origins
  choice.rows = rows
  choice.reason =
    (repeated
      ? 'One row per matched visit. ' +
        p.matched +
        ' visits from ' +
        p.participants +
        ' participants before exclusions. '
      : updated
        ? 'Time-updated Cox model from time zero with the last known exposure before each event. Compare the same participants at baseline. '
        : 'One row per participant. ' +
          p.baseline +
          ' participants have a matched ' +
          p.visit +
          ' 0 visit. No later visits are substituted. ') +
    (timing
      ? 'Latest record on or before each outcome within ' +
        timing.days +
        ' days. ' +
        timing.prior +
        ' earlier matches, ' +
        timing.distinct +
        ' distinct lab records. All measures from the lab file follow this rule. '
      : '') +
    p.rows
      .map(
        (n, i) =>
          'File ' +
          (i + 1) +
          ' · ' +
          (n -
            (i === timing?.lab
              ? timing.distinct
              : p.many.includes(i)
                ? p.matched
                : p.participants)) +
          ' unmatched ' +
          (p.many.includes(i) ? 'visits' : 'participants'),
      )
      .join(', ') +
    '. ' +
    choice.reason
  return result
}

function flatSuggestions(data: Discovery, request: StoragePlan) {
  const { tables, links } = data
  const paired = tables.some((t) => t.source === 1)
  const investigation = request.method === 'investigation'
  const suggest =
    investigation &&
    ((!request.direct &&
      !request.previous &&
      !request.compareSites &&
      request.predictors?.length === 1) ||
      request.suggestGroup ||
      request.suggestAdjust)
  const broad = request.discover === 'explore'
  const options: Suggestion[] = []
  let candidates = 0
  let limited = false
  let designIssue = ''
  function consider(left: Table, right?: Table, link?: Link) {
    if (request.key && link?.key !== request.key) return
    if (
      request.previous &&
      (left.sheet !== (request.sheet ?? null) ||
        (right?.sheet ?? null) !== (request.otherSheet ?? null))
    )
      return
    if (
      !request.previous &&
      request.sheet &&
      ![left, right].every((t) => !t?.sheet || t.sheet === request.sheet)
    )
      return
    const rows = link?.matched ?? left.rows
    if (left.skipped || right?.skipped || rows < 4) return
    const fields = [...left.columns, ...(right?.columns ?? [])]
    const distinct = (c: Column) =>
      fields.filter((f) => normalize(f.name) === normalize(c.name)).length === 1
    const spans = (cols: Column[]) =>
      !right ||
      (cols.some((c) => left.columns.includes(c)) && cols.some((c) => right.columns.includes(c)))
    let site: Column | undefined
    if (request.compareSites || request.site) {
      const choices = fields.filter((c) =>
        request.site
          ? normalize(c.name) === normalize(request.site)
          : /^(?:(?:study|research|recruiting|enrollment) )?(?:site|institution|hospital|center|centre|clinic)(?: id| code| name)?$/i.test(
              normalize(c.name),
            ),
      )
      if (choices.length !== 1 || !distinct(choices[0]) || choices[0].name === link?.key) {
        designIssue =
          'Name one grouping field with “compare across sites using” followed by its column name. Keep the join key separate.'
        return
      }
      site = choices[0]
    }
    const durationName =
      /^(?:survival|follow up|followup|time to event|time)(?: time| days| weeks| months| years)?$/i
    function offer(cols: Column[]) {
      let [y, ...x] = cols
      const clusters = fields.filter((c) => c.repeated)
      const duration = durationName.test(normalize(y.name))
      if (clusters.length && !investigation) {
        designIssue =
          'Repeated participant IDs detected. Ask to investigate a continuous outcome with an exposure and adjustment fields.'
        return
      }
      if (clusters.length && duration && !request.family) {
        designIssue =
          'Both follow-up time and repeated participants are present. Identify a continuous repeated outcome or provide one time-to-event record per participant.'
        return
      }
      const simple =
        investigation &&
        !request.family &&
        !site &&
        !request.subgroup &&
        !suggest &&
        request.simpleAssociation &&
        !duration &&
        !clusters.length &&
        y.kind === 'numeric' &&
        x.every((c) => c.kind === 'numeric' || c.kind === 'binary_numeric')
      const family = investigation
        ? (request.family ??
          (clusters.length ? 'repeated' : duration ? 'cox' : binary(y) ? 'logistic' : undefined))
        : undefined
      let auxiliary: Column | undefined
      if (family === 'cox' || family === 'repeated') {
        const name = family === 'cox' ? request.event : request.participant
        const choices = name
          ? fields.filter((c) => normalize(c.name) === normalize(name))
          : family === 'cox'
            ? fields.filter((c) => /^event$/i.test(c.name) && binary(c))
            : clusters
        if (
          choices.length !== 1 ||
          !distinct(choices[0]) ||
          cols.includes(choices[0]) ||
          (family === 'cox' && (!binary(choices[0]) || !!clusters.length)) ||
          (family === 'repeated' &&
            ['constant', 'binary', 'binary_numeric'].includes(choices[0].kind))
        ) {
          designIssue =
            family === 'cox'
              ? 'Use a duration and a separate binary event field. Name it with “using event indicator” followed by its column name. Use one row per participant.'
              : 'Name the participant ID with “repeated visits per” followed by its column name. Use a continuous outcome.'
          return
        }
        auxiliary = choices[0]
      }
      if (family === 'logistic' && (!binary(y) || clusters.length)) {
        designIssue =
          'Logistic investigations require a binary outcome and one independent record per participant.'
        return
      }
      if (family === 'repeated' && binary(y)) {
        designIssue =
          'These records appear clustered. Repeated binary outcomes are unsupported. Check participant IDs and the unit of analysis.'
        return
      }
      const inputs = auxiliary ? [...cols, auxiliary] : [...cols]
      if (site) {
        if (inputs.includes(site)) {
          designIssue = 'Keep the site column separate from the model variables and participant ID.'
          return
        }
        inputs.push(site)
      }
      if ((!request.previous && !spans(inputs)) || inputs.some((c) => !distinct(c))) return
      candidates++
      const method = simple
        ? 'regression'
        : (request.method ?? (cols.some(binary) ? 'groups' : 'correlation'))
      if (!request.method && method === 'groups' && binary(y)) [y, x[0]] = [x[0], y]
      if (
        investigation &&
        !simple &&
        (rows < 12 ||
          rows > 100000 ||
          x.length < (request.previous || site || request.direct ? 1 : 2) ||
          x.length > 5 ||
          ((request.subgroup || request.suggestGroup) && !binary(x[x.length - 1])))
      )
        return
      if (
        (family !== 'logistic' && y.kind !== 'numeric') ||
        x.some((c) =>
          investigation
            ? c.kind !== 'numeric' && !binary(c)
            : method === 'groups'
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
      if (investigation && !simple) {
        if (site) plan.site = site.name
        if (request.previous) plan.previous = request.previous
        if (family) plan.family = family
        if (family === 'cox') plan.event = auxiliary!.name
        if (family === 'repeated') plan.participant = auxiliary!.name
        plan.categorical = x.filter(binary).map((c) => c.name)
        if (request.subgroup || request.suggestGroup) plan.subgroup = predictors.at(-1)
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
        (suggest
          ? 'These are candidate fields based on their names and types. Confirm their timing and scientific relevance. '
          : '') +
        (plan.site ? 'Compare sites and refit leaving each out using ' + plan.site + '. ' : '') +
        (plan.subgroup ? 'Interaction by ' + plan.subgroup + '. ' : '') +
        (family === 'logistic'
          ? 'Two outcome levels suggest logistic regression. Verify that 1, yes or true means the event. '
          : family === 'cox'
            ? 'Cox regression uses ' +
              y.name +
              ' as follow-up time and ' +
              plan.event +
              ' as the event indicator. '
            : family === 'repeated'
              ? 'Cluster uncertainty by ' + plan.participant + ' for repeated measurements. '
              : '') +
        describe(method) +
        ' ' +
        (link ? 'Both files have complete, unique ' + link.key + ' values. ' : '') +
        'Missing by field before matching or exclusions — ' +
        inputs.map((c) => c.name + ' ' + c.missing).join(', ') +
        '.'
      options.push({
        plan,
        context,
        reason,
        rows,
        ...(link && method === 'investigation'
          ? {
              origins: [...cols, ...(family === 'cox' ? [auxiliary!] : [])].map((c) =>
                left.columns.includes(c) ? 0 : 1,
              ),
            }
          : {}),
        unmatched: [left.rows - rows, right ? right.rows - rows : 0],
        title:
          (family === 'logistic'
            ? 'Logistic regression'
            : family === 'cox'
              ? 'Cox regression'
              : family === 'repeated'
                ? 'Repeated measurements'
                : methodName[method]) +
          ' · ' +
          y.name +
          (method === 'groups' ? ' by ' : method === 'correlation' ? ' with ' : ' on ') +
          predictors.join(', ') +
          (site ? ' · Compare by ' + site.name : ''),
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
    } else if (request.predictors) {
      let outcome = request.field
      if (!outcome && request.family === 'cox' && request.event) {
        const times = fields.filter(
          (c) => c.kind === 'numeric' && durationName.test(normalize(c.name)),
        )
        if (times.length !== 1) {
          designIssue =
            'Name one follow-up duration and specify the event with “using event indicator” followed by its column name.'
          return
        }
        outcome = times[0].name
      }
      if (!outcome) return
      const names = [outcome, ...request.predictors]
      const selected = names
        .map((n) => fields.find((c) => normalize(c.name) === normalize(n)))
        .filter((c): c is Column => !!c)
      if (selected.length !== names.length || new Set(selected).size !== names.length) return
      if (!suggest) {
        offer(selected)
        return
      }
      // Never select adjustment variables by testing associations or ranking p-values.
      const reserved = (c: Column) =>
        [request.event, request.participant].some(
          (name) => name && normalize(name) === normalize(c.name),
        ) ||
        (!request.event && /^event$/i.test(c.name))
      const extras = fields.filter(
        (c) =>
          c !== site &&
          !reserved(c) &&
          distinct(c) &&
          !selected.includes(c) &&
          (binary(c) || c.kind === 'numeric'),
      )
      const strata = request.suggestGroup
        ? fields.filter(
            (c) =>
              c !== site &&
              !reserved(c) &&
              distinct(c) &&
              binary(c) &&
              !selected.slice(0, 2).includes(c),
          )
        : [request.subgroup ? selected.at(-1) : undefined]
      for (const group of strata) {
        const set = selected.filter((c) => c !== group)
        const baseline = extras.filter(
          (c) =>
            c !== group &&
            /^(?:age|sex|bmi|baseline(?: .+)?|pre treatment .+|site|center|centre)$/i.test(
              normalize(c.name),
            ),
        )
        if (set.length === 2 && baseline.length) {
          for (const c of baseline) offer([...set, c, ...(group ? [group] : [])])
        } else if (group) offer([...set, group])
        else for (const c of extras.slice(0, 12)) offer([...set, c])
      }
    }
  }
  if (paired) for (const link of links) consider(tables[link.left], tables[link.right], link)
  else for (const table of tables) consider(table)
  const blocked = tables.some((t) => t.columns.some((c) => c.kind === 'blocked_id'))
  const skipped = tables.some((t) => t.skipped)
  const automatic =
    !designIssue &&
    !broad &&
    !suggest &&
    candidates === 1 &&
    options.length === 1 &&
    !skipped &&
    (!blocked || !!request.key) &&
    (request.key || options[0].unmatched.every((n) => !n))
      ? options[0]
      : undefined
  const guidance = options.length
    ? suggest
      ? 'Which adjustment set fits the study design? Check for variables measured after exposure.'
      : broad
        ? 'Choose a question to investigate. Recommendations use field types, without testing for significance.'
        : 'Check which worksheet and records you intend to analyze.'
    : paired && !links.some((l) => !request.key || request.key === l.key)
      ? blocked
        ? 'A candidate ID has missing or repeated values. Check the unit of observation before matching.'
        : 'No shared unique ID with overlapping values was found. Name a common key explicitly or check the source files.'
      : designIssue ||
        (request.direct
          ? 'Check that the fields vary, have enough observed values and fit the study design. Investigations require 12 to 100,000 rows.'
          : investigation
            ? 'Name an outcome, an exposure and at least one adjustment field. Use 12 to 100,000 rows, distinct fields and two levels for a subgroup. Check the available columns below.'
            : 'Check the field names and types below. Use at least four rows and select distinct measurements from each file. Binary outcomes and repeated observations need a different analysis.')
  return { options, automatic, guidance, limited }
}

export function verifyMatch(option: Suggestion, fit?: import('./storageSummary').Fit | null) {
  if (
    !fit ||
    fit.used + fit.missing !== option.rows ||
    fit.left_only !== option.unmatched[0] ||
    fit.right_only !== option.unmatched[1] ||
    !!option.panel !== !!fit.panel ||
    (option.panel &&
      (Object.entries(option.panel).some(
        ([key, value]) => JSON.stringify(fit.panel![key as keyof Panel]) !== JSON.stringify(value),
      ) ||
        JSON.stringify(option.origins) !== JSON.stringify(fit.panel?.origins))) ||
    (!option.panel &&
      option.origins &&
      (option.origins.length !== fit.linkage?.length ||
        option.origins.some((source, i) => source !== fit.linkage?.[i].source)))
  )
    throw Error('The matched population changed between inspection and analysis. No result saved.')
}
