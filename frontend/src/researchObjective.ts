import type { Discovery } from './storedDiscovery'
import { codingWarning, suggestions, panelColumns, normalizeTimeUnit } from './storedDiscovery.ts'
import type { StoragePlan } from './storageSummary'

export type Roles = {
  outcome: string
  exposure: string
  adjustments: string[]
  time_to_event: boolean
}

const unsupported =
  /\b(?:exclude|among|filter|where|only|except|without|not|never|don't|do not|subset|matched|paired|weighted|stratif\w+|subgroup|interaction|caus\w+|imput\w+|predictive performance|forecast|risk score|mediation|competing risk\w*|random effects?|python|docker|browser|slurm|nextflow|literature|pubmed|papers?|articles?|guidelines?)\b|[<>=]/i
const broad =
  /^(?:(?:what|which) (?:baseline |risk )?(?:factors|variables|predictors|features|characteristics) (?:are |might be |could be )?(?:associated with|linked to|related to|predict|explain|drive|influence)|what (?:predicts|drives|explains|influences|is associated with)|(?:identify|find|explore|investigate) (?:the )?(?:risk )?(?:factors|predictors) (?:for|of|associated with)) (.+)$/i

// Keep explicit join commands, quick comparisons and validation cohorts on their
// existing paths. Only adjacent references denote tables from the same study.
export function linkedObjective(goal: string, formats: (string | undefined)[]) {
  if (
    formats.length < 2 ||
    formats.length > 4 ||
    formats.some((f) => !f || f === 'hdf5') ||
    /\b(?:independent|replicat\w+|external|validate|validation|cohorts|pool|compare(?! (?:participant[ -]specific )?(?:random slopes?|nonlinear)| (?:alternative |different )?(?:lab(?:oratory)?|measurement|lookback) windows\b)|separately|versus|vs|by site|different sites)\b/i.test(
      goal,
    )
  )
    return
  const pair = /\bthis table(?:(?:,? (?:and|with|\+|&) |, | )this table){1,3}\b/i
  if (goal.match(pair)?.[0].match(/this table/gi)?.length !== formats.length) return
  const normalized = goal.replace(pair, 'this table')
  if (
    /^(?:can you |please )?(?:check|assess|audit|investigate|review) (?:the )?data quality (?:in|across|for|of) this table[.?!]*$/i.test(
      normalized,
    ) ||
    /^(?:using )?this table,? (?:check|assess|audit|investigate|review) (?:the )?data quality[.?!]*$/i.test(
      normalized,
    ) ||
    /^(?:(?:can (?:you|we) |please )?(?:link|match|connect|join|merge|combine) this table|how (?:do|can|are) this table (?:fit together|relate|connect|linked|related|matched)|(?:can|could) this table be (?:joined|linked|matched)|what (?:connects|links) this table)[.?!]*$/i.test(
      normalized,
    )
  )
    return {
      format: formats[0]!,
      field: null,
      discover: 'resolve' as const,
      objective: goal,
      relationshipOnly: true,
    }
  if (/this table,? (?:on|by|using) (?:the )?(?:key |id )?[\w.-]+/i.test(normalized)) return
  return linkedStudyRequest(normalized, formats[0]!, formats.length)
}

export function linkedStudyRequest(normalized: string, format: string, count?: number) {
  let reduced = normalized
    .replace(
      /^(?:(?:can you|please) )?(?:link|join|merge|combine|connect) this table,? (?:and |to |then )?/i,
      '',
    )
    .replace(/^this table[,:]? /i, '')
    .replace(/\b(?:across|combining) this table\b/i, 'using this table')
    .replace(/^(?:using|use) this table[,.:]? (?:to |and )?/i, '')
    .replace(
      /[.,?]? (?:and )?(?:investigate|check|explore) (?:any )?(?:unexpected findings|surprises|unexpected results)(?=[.,?]| and |$)/i,
      '',
    )
    .trim()
  if (/\b(?:join|merge|link on|splines?|impute|without|never|not|do not|don't)\b/i.test(reduced))
    return
  const windowPattern =
    /\b(?:use|using|with) (?:the )?(?:most recent|latest|last) (?:lab(?: value| measurement| result)?|measurement|value) (?:within|in) (?:the )?(?:past |previous )?(\d+) days?(?: on or before (?:each |the )?visit)?\b/i
  const days = reduced.match(windowPattern)?.[1]
  const mixed =
    /\b(?:mixed[ -]effects?(?: model| regression)?|mixed model|random[ -]intercept(?: model)?|time[ -]varying|missing visits?|irregular visits?)\b/i
  const changing = /\btime[ -](?:dependent|varying|updated)\b/i.test(reduced)
  const trajectory =
    /\b(?:random slopes?|nonlinear (?:time|trajector\w*|trends?)|multiple imputation|select the best model)\b/i.test(
      reduced,
    )
  const longitudinal = mixed.test(reduced) || !!days || changing || trajectory
  if (longitudinal) {
    reduced = reduced
      .replace(
        /[.?,]?\s+(?:and )?include (?:a |an )?(?:reproducible |research )?(?:report|plot|figure)[.!?]*$/i,
        '',
      )
      .replace(windowPattern, '')
      .replace(
        /\b(?:and )?(?:investigate|assess|check|audit|review) (?:the )?(?:data quality|missing lab (?:results?|values?)|implausible measurements?|duplicate observations?|inconsistent coding)\b/gi,
        '',
      )
      .replace(
        /\b(?:and )?(?:compare|test|check|assess|investigate) (?:sensitivity to )?(?:alternative |different )?(?:lab(?:oratory)?|measurement|lookback) windows\b/gi,
        (match) => (days ? '' : match),
      )
      .replace(
        /\b(?:fit|run|use|using|with) (?:a )?(?:mixed[ -]effects?(?: model| regression)?|mixed model|random[ -]intercept(?: model)?|random[ -]slopes?(?: model)?)(?: to (?:test|check|see|assess) (?:if|whether))?/gi,
        '',
      )
      .replace(/\btime[ -](?:dependent|varying|updated) /gi, '')
      .replace(
        /\b(?:and )?(?:compare|consider|test|try|check|include|use|with|allow(?: for)?) (?:participant[ -]specific )?(?:random slopes?|nonlinear (?:time|trajector\w*|trends?)|multiple imputation(?: for missing (?:outcomes|visits))?)(?: and (?:nonlinear (?:time|trajector\w*|trends?)|random slopes?|multiple imputation))?\b/gi,
        '',
      )
      .replace(/\b(?:and )?select the best model\b/gi, '')
      .replace(
        /\b(?:and )?(?:check|assess|investigate|test) (?:whether |if |how |for )?missing visits?(?: (?:affect|change|alter) (?:the )?(?:results?|conclusions?|estimates?|findings?))?/gi,
        '',
      )
      .replace(/[?.]\s*[.?!\s]+/g, '. ')
      .replace(/\s+/g, ' ')
      .replace(/^[,.: ]+|[,.?! ]+$/g, '')
      .trim()
    if (
      /\b(?:nearest|next lab|future|within \d+|after each visit|before each visit|lagged|interpolat\w*)\b/i.test(
        reduced,
      )
    )
      return
    if (roles(reduced) && !objectiveRequest(reduced, format, true))
      reduced = 'Determine whether ' + reduced
    if (
      days &&
      (!Number(days) ||
        Number(days) > 365 ||
        !roles(reduced)?.exposure ||
        roles(reduced)?.symmetric)
    )
      return
  }
  if (
    /^(?:is|are|investigate whether) .+(?:associated with|linked to|related to)/i.test(reduced) &&
    !longitudinal &&
    count === 2 &&
    !/\b(?:baseline|demographic differences|across visits|over time)\b/i.test(reduced)
  )
    return
  const request = objectiveRequest(reduced, format, true)
  if (request && longitudinal) {
    if (changing && roles(reduced)?.time_to_event) {
      if (days || trajectory || /\bbaseline\b/i.test(roles(reduced)!.exposure)) return
      request.unit = 'updated'
    } else request.longitudinal = true
    if (days) request.window = { days: Number(days), exposure: roles(reduced)!.exposure }
  }
  return request
}

// A new objective uses only the named library files. Preserve established commands,
// explicit engine choices and questions requiring a different statistical design.
export function objectiveRequest(
  goal: string,
  format?: string,
  linked = false,
): StoragePlan | undefined {
  if (
    !format ||
    format === 'hdf5' ||
    unsupported.test(goal) ||
    /\b(?:worksheet|sheet|from storage|podman|across (?:hospitals|institutions|sites)|leave.one|clustered by|repeated (?:measurements|visits) per|event indicator)\b/i.test(
      goal,
    )
  )
    return
  const q = clean(goal)
  if (
    /\b(?:regression|compare groups|box ?plot|distribution|mean of|median of|paired|diagnostics|sensitivity analys(?:is|es)|histogram|scatter ?plot|volcano|heatmap|kaplan.meier|manhattan|forest plot|counts?|summary statistics|describe the|summari[sz]e|correlation|anova|t.test|log.rank|proportional hazards|plot .+ by)\b/i.test(
      goal,
    )
  )
    return
  if (
    !linked &&
    /^(?:please |can you )?does .+ predict .+ (?:adjust(?:ed|ing)?|control(?:ling)?) for /i.test(
      goal,
    ) &&
    !/baseline differences|demographic differences/i.test(q)
  )
    return
  // Simple undirected comparisons already support correlation, two-group
  // estimates and choosing among matching worksheets. Preserve that path.
  const relation = roles(goal)
  const symmetric =
    relation?.symmetric && relation.adjustments.length > 0 && !/^investigate whether /i.test(goal)
  if (
    !(
      linked &&
      (relation?.symmetric || /^how does .+ change (?:over time|across visits)/i.test(q))
    ) &&
    !symmetric &&
    !broad.test(q) &&
    !/\b(?:my (?:research )?(?:goal|objective|question|hypothesis)|our (?:research )?(?:goal|objective|question|hypothesis)|(?:I|we) (?:want|need|hope|aim|would like) to |(?:I|we)['’]d like to |help me (?:understand|determine|assess|study|explore|find out)|(?:understand|determine|assess|examine|find out|study|evaluate|figure out) (?:if|whether|how)|(?:account|adjust|control)(?:ing)? for (?:baseline|demographic) (?:differences|factors|characteristics)|(?:is|does) .+ (?:increase|decrease|affect|affects|influence|a risk factor for|a predictor of) |(?:does|do) .+ predict .+|(?:explore|investigate) (?:the )?(?:link|effect|impact|association|relationship) (?:of|between))\b/i.test(
      goal,
    )
  )
    return
  return { format, field: null, discover: 'resolve', objective: goal }
}
function clean(s: string) {
  return s
    .replace(
      /(?:\b(?:in|using|use|from|with|on) )?this table\b[,.:]?\s*(?:(?:and |to )(?=investigate|explore|determine|find|assess|help|study|examine))?/gi,
      '',
    )
    .trim()
    .replace(/[.?!]+$/, '')
    .replace(/^(?:please |could you |can you )/i, '')
    .replace(
      /^(?:(?:my|our) (?:research )?(?:goal|objective|question|hypothesis) (?:is |is that |is to )?|(?:I|we)(?:(?: want| need| hope| aim| would like)|['’]d like) to |help me )/i,
      '',
    )
    .replace(/^(?:to |that )?/i, '')
    .replace(
      /^(?:know|understand|determine|explore|assess|evaluate|investigate|find out|study|examine|figure out) (?:whether |if |how )?/i,
      '',
    )
    .replace(
      /[.,;?]?\s+(?:and )?(?:check (?:if |whether )?(?:the |this )?(?:result|finding|association|it) (?:is robust|holds up)|check (?:for )?missing (?:data|values)|(?:include|give me|make|prepare|write|produce|create) (?:a |an )?(?:reproducible |research )?(?:report|figure|plot))$/i,
      '',
    )
    .trim()
}
const tidy = (s: string) =>
  s
    .trim()
    .replace(/^(?:the |an? )/i, '')
    .replace(/[.?,;]+$/, '')
    .trim()
const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/[ _-]+/g, ' ')
    .trim()
export function roles(goal: string) {
  const parts = clean(goal).split(
    /[,.;?]?\s+(?:and )?(?:after )?(?:adjust(?:ed|ing)?|account(?:ing)?|control(?:ling)?) for /i,
  )
  if (parts.length > 2) return
  const q = parts[0]
  const factors = q.match(broad)
  const forward =
    q.match(
      /^(?:(?:is|does|do|are) )?(.+?) (?:predicts?|affects?|influences?|(?:is )?(?:an? )?(?:risk factor for|predictor of)|(?:increases?|decreases?|raises?|lowers?|changes?) (?:the )?(?:risk|odds|likelihood) of) (.+)$/i,
    ) ?? q.match(/^(?:the )?(?:effect|impact) of (.+?) on (.+)$/i)
  const association =
    q.match(
      /^(?:is |are )?(.+?) (?:is |are )?(?:associated with|related to|linked to|connected to) (.+)$/i,
    ) ??
    q.match(
      /^(?:what(?: is|’s|'s) )?(?:the )?(?:link|relationship|association) between (.+?) and (.+)$/i,
    )
  if (!factors && !forward && !association) return
  const y = tidy(factors?.[1] ?? forward?.[2] ?? association![1])
  const x = factors ? '' : tidy(forward?.[1] ?? association![2])
  const time = /^time (?:to|until) /i.test(y)
  return {
    symmetric: Boolean(association && !factors && !forward && !time),
    outcome: y.replace(/^time (?:to|until) /i, ''),
    exposure: x,
    adjustments: parts[1]?.split(/,\s*(?:and )?|\s+(?:and|\+)\s+/i).map(tidy) ?? [],
    time_to_event: time,
  }
}

function shortAnswer(reply: string) {
  return reply
    .trim()
    .replace(/[?.!]+$/, '')
    .replace(/^(?:use|start with|focus on|try|look at|let['’]s use) /i, '')
}

export function requestsUpdatedExposure(reply: string) {
  return norm(shortAnswer(reply)) === 'time varying exposure'
}

export function objectiveReview(
  data: Discovery,
  request: StoragePlan,
  reply = '',
  proposal?: Roles,
  selectedLink?: number,
) {
  const panel = data.panel
  const progress = /^how does (.+?) change (?:over time|across visits)(?=[,?. ]|$)/i
  const prompt = clean(request.objective!)
  const trend = progress.test(prompt)
  const elapsed = panel && /^(?:visit )?(?:days?|weeks?|months?|years?)$/i.test(norm(panel.visit))
  const initial = roles(
    trend && panel && elapsed
      ? prompt.replace(progress, (_, y: string) => panel.visit + ' predicts ' + y)
      : panel
        ? prompt.replace(/ (?:over time|across visits)\b/i, '')
        : request.objective!,
  )
  const follow = reply.trim().replace(/[?.!]+$/, '')
  const short = shortAnswer(reply)
  const [factor, ...adjust] = short.split(
    /,? (?:and )?(?:adjust(?:ing|ed)?|control(?:ling)?) for /i,
  )
  const paired = data.tables.some((t) => t.source === 1)
  const link = paired ? data.links[selectedLink ?? (data.links.length === 1 ? 0 : -1)] : undefined
  const stop = (guidance: string, choices: string[] = [], continuation?: string) => ({
    continuation,
    guidance,
    choices,
    choice: undefined,
  })
  if (request.relationshipOnly && !follow && /\bdata quality\b/i.test(request.objective!)) {
    const coverage =
      panel || link
        ? 'Data quality across the source files. '
        : 'I could not confirm one unambiguous link. Check participant IDs, duplicates and visit times. '
    const issues = data.tables.flatMap((t) =>
      t.columns.flatMap((c) => {
        const flags = [
          c.issue?.replaceAll('_', ' '),
          c.missing ? c.missing + ' missing' : '',
          c.extreme ? c.extreme + ' extreme' : '',
        ].filter(Boolean)
        return flags.length
          ? ['File ' + (t.source + 1) + ' · ' + c.name + ' (' + flags.join(', ') + ')']
          : []
      }),
    )
    const detail = issues.length
      ? issues.slice(0, 5).join('. ') + (issues.length > 5 ? '. See all fields below.' : '.')
      : 'No flags in the inspected fields.'
    return stop(
      coverage +
        detail +
        ' Counts cover each file before matching. I left the files unchanged.' +
        (panel || link ? ' Name an exposure and outcome to continue.' : ''),
    )
  }
  if ((request.longitudinal || request.unit === 'updated') && !panel)
    return stop(
      'A linked mixed model needs a shared participant ID, repeated continuous outcomes and elapsed time.',
    )
  if (paired && !link && !panel) {
    if (data.links.length)
      return stop('Which identifier and worksheets refer to the same observations?')
    return stop(
      data.tables.some((t) => t.skipped)
        ? 'Check worksheet headers and remove formulas before linking the tables.'
        : 'I found no shared ID that links these records safely. For repeated measurements, use a participant ID and one shared visit field with a unique value per participant and visit. Check missing IDs, duplicate visits and leading zeros. I won’t join by row order.',
    )
  }
  if (trend && !elapsed)
    return stop(
      'A time trend needs repeated measurements with a numeric day, week, month or year offset. Visit IDs alone do not define elapsed time.',
    )
  const tables = link ? [data.tables[link.left], data.tables[link.right]] : data.tables
  if (tables.some((t) => t.skipped) || (!link && !panel && tables.length !== 1))
    return stop(
      'Choose one worksheet with valid headers and no formula errors before investigating this question.',
    )
  const columns = panel ? panelColumns(data) : tables.flatMap((t) => t.columns)
  if (panel && request.relationshipOnly && !follow)
    return stop(
      'I found repeated records. Name an exposure and outcome. I’ll use the outcome to choose between visits and participants.',
    )
  if (
    link &&
    columns.some(
      (c) =>
        c.kind === 'blocked_id' &&
        /^(?:person|participant|patient|subject) ?id$/i.test(norm(c.name)),
    )
  )
    return stop(
      'A participant identifier is repeated or incomplete. Check the observation unit before linking these files.',
    )
  const candidates = columns.filter(
    (c) =>
      ['numeric', 'binary', 'binary_numeric'].includes(c.kind) &&
      !c.repeated &&
      columns.filter((other) => norm(c.name) === norm(other.name)).length === 1,
  )
  if (link && request.relationshipOnly && !follow) {
    const describe = (t: (typeof tables)[number]) =>
      t.columns
        .filter((c) => candidates.includes(c))
        .slice(0, 5)
        .map((c) => c.name)
        .join(', ') || 'no distinct numeric or binary fields'
    return stop(
      'The IDs are unique in each file. Check that they refer to the same observations. File 1 has ' +
        describe(tables[0]) +
        '. File 2 has ' +
        describe(tables[1]) +
        '. What relationship would you like to investigate?',
    )
  }
  const scoped: Discovery = link ? { tables, links: [{ ...link, left: 0, right: 1 }] } : data
  const match = (phrase: string) => {
    const exact = columns.filter((c) => norm(c.name) === norm(phrase))
    if (exact.length) return exact
    return candidates.filter(
      (c) =>
        norm(c.name).replace(
          / (?:years?|yrs?|days?|months?|kg|cm|mmhg|mg dl|mg l|status|level|score)$/,
          '',
        ) === norm(phrase),
    )
  }
  // An association has no inherent direction. Keep the original adjustments
  // when the researcher identifies the endpoint, including a shorthand alias.
  const endpoint = follow
    .replace(/^(?:use |the outcome is )/i, '')
    .replace(/ as (?:the )?outcome$/i, '')
  const selected = initial?.symmetric && endpoint ? match(endpoint) : []
  const named = (label: string) => selected.length === 1 && match(label).includes(selected[0])
  const directed =
    initial?.symmetric && (named(initial.outcome) || named(initial.exposure))
      ? named(initial.outcome)
        ? { ...initial, symmetric: false }
        : { ...initial, symmetric: false, outcome: initial.exposure, exposure: initial.outcome }
      : undefined
  const updateExposure = panel && requestsUpdatedExposure(reply)
  const useZero = panel && ['baseline', panel.visit + ' 0'].some((s) => norm(short) === norm(s))
  const parsed =
    (useZero || updateExposure ? initial : undefined) ??
    proposal ??
    directed ??
    (follow
      ? (roles(follow) ??
        (initial && !initial.exposure && adjust.length <= 1
          ? roles(
              factor +
                ' predicts ' +
                (initial.time_to_event ? 'time to ' : '') +
                initial.outcome +
                (adjust[0] ? ' adjusting for ' + adjust[0] : ''),
            )
          : undefined))
      : initial)
  if (!parsed || unsupported.test(follow) || unsupported.test(request.objective!))
    return stop(
      'What relationship should I investigate? Name the exposure and outcome, for example “Does smoking predict readmission?”',
    )
  if (parsed.adjustments.length > 4) return stop('Choose at most four adjustment fields.')
  const requested = [parsed.outcome, parsed.exposure, ...parsed.adjustments]
  const flagged = codingWarning(
    scoped,
    requested.flatMap((label) => (label ? match(label).map((c) => c.name) : [])),
  )
  if (flagged) return stop(flagged)
  const ys = match(parsed.outcome)
  if (ys.length !== 1)
    return stop(
      'Which column measures “' +
        parsed.outcome +
        '”? Restate the question with one of the field names below.',
    )
  const y = ys[0]
  if (!parsed.exposure)
    return stop(
      'Which factor should I investigate first for ' +
        y.name +
        '? I’ll check the study design, fit the model and test how sensitive the estimate is.',
      candidates
        .filter(
          (c) =>
            c !== y &&
            !parsed.adjustments.some((a) => match(a).includes(c)) &&
            !/\b(?:site|center|hospital|follow up|event|time|date|visit|outcome|post|discharge)\b/i.test(
              norm(c.name),
            ),
        )
        .map((c) => c.name),
    )
  const baselineExposure =
    panel && /^baseline /i.test(parsed.exposure) && !match(parsed.exposure).length
  const xs = match(baselineExposure ? parsed.exposure.replace(/^baseline /i, '') : parsed.exposure)
  if (xs.length !== 1)
    return stop(
      'I couldn’t uniquely match “' +
        parsed.exposure +
        '”. Restate the relationship using the field names below.',
    )
  const x = xs[0]
  if (!candidates.includes(y) || !candidates.includes(x) || y === x)
    return stop(
      'Choose two distinct measures with variation. Identifiers and text fields with more than two levels cannot serve as measures.',
    )
  if ('symmetric' in parsed && parsed.symmetric && !follow)
    return stop(
      'Which measure is the outcome? I’ll use the other as the exposure.' +
        (parsed.adjustments.length
          ? ' Requested adjustments — ' + parsed.adjustments.join(', ') + '.'
          : ''),
      [y.name, x.name],
    )
  const adjustments = parsed.adjustments.length
    ? parsed.adjustments
    : !proposal && follow && !initial?.exposure
      ? (initial?.adjustments ?? [])
      : []
  const baseline =
    adjustments.length === 1 &&
    /^(?:baseline|demographic) (?:factors|characteristics|differences)$/i.test(adjustments[0])
  let controls: string[] = []
  if (baseline) {
    const demographic = /^demographic/i.test(adjustments[0])
    controls = candidates
      .filter(
        (c) =>
          c !== x &&
          c !== y &&
          (/^(?:age(?: years)?|sex|gender)$/i.test(norm(c.name)) ||
            (!demographic &&
              /^(?:bmi|baseline .+|pre treatment .+)$/i.test(norm(c.name)) &&
              !/\b(?:id|date|event|site|time|visit)\b/.test(norm(c.name)))),
      )
      .map((c) => c.name)
    if (!controls.length || controls.length > 4)
      return stop('Which baseline fields should I use? Name up to four in the question.')
  } else
    for (const a of adjustments) {
      const hits = match(a)
      if (hits.length !== 1 || !candidates.includes(hits[0]))
        return stop(
          'I couldn’t verify “' +
            a +
            '” as an adjustment. Check the columns and restate the question.',
        )
      controls.push(hits[0].name)
    }
  if (controls.length > 4 || new Set([x.name, y.name, ...controls]).size !== controls.length + 2)
    return stop('Use one exposure and up to four distinct adjustment variables.')
  const warning = codingWarning(scoped, controls)
  if (warning) return stop(warning)
  const resolved: StoragePlan = {
    format: request.format,
    field: parsed.time_to_event ? null : y.name,
    predictors: [x.name, ...controls],
    method: 'investigation',
    discover: 'resolve',
    direct: true,
    key: link?.key,
    window: request.window,
    bindings: request.bindings,
    longitudinal: request.longitudinal,
    unit: updateExposure ? 'updated' : request.unit,
    ...(parsed.time_to_event ? { family: 'cox', event: y.name } : {}),
  }
  if (
    !parsed.time_to_event &&
    /^(?:time|survival|follow up|followup)(?: time| days| months| years)?$/.test(norm(y.name))
  )
    return stop(
      'Which event defines the endpoint? Ask whether the exposure predicts time to that event.',
    )
  if (
    link &&
    !parsed.time_to_event &&
    tables.some(
      (t) => ![x.name, y.name, ...controls].some((name) => t.columns.some((c) => c.name === name)),
    )
  )
    return stop(
      'All selected measures come from one file. Include a field from each file or ask about just that file.',
    )
  const result = suggestions(scoped, resolved)
  if (!result.automatic) return stop(result.guidance)
  const choice = result.automatic
  if (panel && choice.plan.unit === 'baseline' && !useZero && !baselineExposure)
    return stop(
      'The outcome occurs once per participant. Which visit should supply the predictors? I won’t use later measurements by default.',
      [
        'Use ' + panel.visit + ' 0',
        ...(choice.plan.event &&
        panel.many.length === 1 &&
        panel.many.includes(choice.origins![1]) &&
        !choice.plan.categorical?.includes(x.name) &&
        elapsed &&
        normalizeTimeUnit(choice.plan.field!) === normalizeTimeUnit(panel.visit) &&
        !choice.origins!.slice(2).some((i) => panel.many.includes(i))
          ? ['Use time-varying exposure']
          : []),
      ],
      parsed.exposure +
        ' predicts ' +
        (parsed.time_to_event ? 'time to ' : '') +
        parsed.outcome +
        (controls.length ? ' adjusting for ' + controls.join(', ') : ''),
    )
  if (
    panel &&
    baselineExposure &&
    (choice.plan.unit !== 'baseline' || !panel.many.includes(choice.origins![1]))
  )
    return stop(
      'This design would mix a baseline exposure with follow-up values. Provide the baseline exposure in a participant-level file.',
    )
  const reviewPanel =
    panel &&
    (panel.rows.some(
      (n, i) =>
        i !== panel.timing?.lab &&
        n !== (panel.many.includes(i) ? panel.matched : panel.participants),
    ) ||
      (choice.plan.unit !== 'visit' && panel.baseline !== panel.participants))
  const reviewLink =
    !!link &&
    (choice.unmatched.some((n) => n > 0) ||
      data.links.length !== 1 ||
      data.tables.some((t) => t.skipped) ||
      columns.some((c) => c.kind === 'blocked_id') ||
      !/^(?:subject|patient|participant|person|donor)[ _-]?id$/i.test(link.key))
  choice.reason =
    (link
      ? 'One-to-one match · ' +
        choice.context +
        '. ' +
        (reviewLink
          ? 'Check that the IDs refer to the same units and visits. Only matched rows enter the model. '
          : '')
      : '') +
    (proposal ? 'Model-proposed roles. ' : '') +
    (baseline
      ? 'Candidate baseline fields selected from names and types before fitting. Verify timing and relevance. '
      : '') +
    (controls.length ? '' : 'Unadjusted association. ') +
    choice.reason
  return {
    guidance: '',
    choices: [] as string[],
    choice,
    review: Boolean(
      reviewPanel ||
      reviewLink ||
      proposal ||
      baseline ||
      ('symmetric' in parsed && parsed.symmetric),
    ),
  }
}
