import type { Entry } from './libraryInput'

// Equivalent names can identify a field. Related concepts are for discovery
// only, since a researcher has to choose how to operationalize a construct.
const equivalents: Record<string, string[]> = {
  crp: ['c reactive protein'],
  il6: ['interleukin 6', 'il 6'],
  esr: ['erythrocyte sedimentation rate'],
  bmi: ['body mass index'],
  sbp: ['systolic blood pressure', 'systolic bp'],
  dbp: ['diastolic blood pressure', 'diastolic bp'],
  hba1c: ['glycated hemoglobin', 'hemoglobin a1c', 'haemoglobin a1c'],
  wbc: ['white blood cell count'],
  alt: ['alanine aminotransferase'],
  egfr: ['estimated glomerular filtration rate'],
  ldl: ['low density lipoprotein', 'ldl cholesterol'],
  temp: ['temperature'],
  baseline: ['pre treatment', 'pretreatment'],
}
const related: Record<string, string[]> = {
  inflammation: ['crp', 'hscrp', 'hs crp', 'il6', 'esr', 'wbc'],
  'blood pressure': ['sbp', 'dbp'],
  adiposity: ['bmi', 'waist circumference'],
  'kidney function': ['egfr', 'creatinine'],
  glycemia: ['hba1c', 'glucose', 'fasting glucose'],
  'treatment response': ['response', 'responder', 'response status', 'treatment responder'],
}

function normalize(s: string) {
  return s
    .normalize('NFKC')
    .replace(/\b([dmµu])L\b/g, '$1l')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
}
function canonical(s: string) {
  let name = ' ' + normalize(s) + ' '
  for (const [key, aliases] of Object.entries(equivalents)) {
    for (const alias of aliases) name = name.replaceAll(' ' + alias + ' ', ' ' + key + ' ')
  }
  return name.trim()
}
export function discoveryText(s: string) {
  const name = queryText(s)
  const tokens = ' ' + name + ' '
  const tags = Object.entries(related)
    .filter(([, markers]) => markers.some((m) => tokens.includes(' ' + m + ' ')))
    .map(([tag]) => tag)
  return [normalize(s), name, ...tags].join(' ')
}
export function queryText(s: string) {
  return canonical(s).replace(/\binflammatory (?:biomarkers?|markers?)\b/g, 'inflammation')
}

export type StudyGoal = { terms: string[]; assess: boolean }
export type StudyOption = {
  files: Entry[]
  fields: string[]
  proxy: boolean
  clinical?: import('./clinicalDiscovery').ClinicalLink
  key?: string
  dictionaries?: Entry[]
  mapping?: { model: string; phrases: string[]; details?: string[]; labels?: string[] }
}
export type StudyIntent =
  | {
      kind: 'study'
      clinical?: import('./clinicalDiscovery').ClinicalGoal
      goal: StudyGoal
      source?: string
      sources?: string[]
      objective?: string
    }
  | { kind: 'chooseStudy'; choice: string }

export function studyChoice(text: string): StudyIntent | undefined {
  const q = text.trim().replace(/[.!?]+$/, '')
  const run = q.match(
    /^(?:please )?(?:run|test|fit|execute)(?: (?:it|the analysis|the plan|(?:plan |option )?(\d+)))?$/i,
  )
  if (run) return { kind: 'chooseStudy', choice: run[1] ?? '' }
  const select = q.match(/^(?:use|run (?:it )?with|go with) ([\w .-]{1,80})$/i)
  if (select) return { kind: 'chooseStudy', choice: select[1] }
}

export function studyIntent(q: string, local: string): StudyIntent | undefined {
  if (
    q.length > 500 ||
    /\b(?:articles?|clinical trials?|literature|published|pubmed|online|public|external|confidential|private (?:data|datasets?|records?|results?|files?)|local only|never|avoid|web|guidelines?|do not|don['’]t|without|only|subgroups?|among|caus\w+|interactions?|survival|time to|hazard\w*|repeated|longitudinal|paired|weighted|filter\w*|exclud\w*|stratif\w*|except|restricted|forecast\w*|imput\w*|validate|forecast|within|instead|python|podman|nextflow|slurm)\b|[<>=@]/i.test(
      q,
    )
  )
    return
  const question = local.match(
    /^(?:do (?:we|i) have|is there) (?:a |any |sufficient |enough |the right )?(?:data|datasets?|files?)(?: in (?:my|our|the) (?:library|project))? to (.+)$/i,
  )
  const available = local.match(
    /^(?:which (?:of (?:my|our) )?(?:saved |uploaded |project )?(?:files?|datasets?) (?:can|could) (?:i|we) use to|can (?:my|our) (?:data|datasets?|files?) (?:show|tell) (?:me|us)) (.+)$/i,
  )
  if (!question && !available && local === q) return
  const ask = (question?.[1] ?? available?.[1] ?? local)
    .replace(/^(?:i|we) (?:want|need|would like) to /i, '')
    .replace(/^(?:help me |help us )/i, '')
    .replace(/^(?:can|could) (?:we|i|you) /i, '')
    .replace(
      /^(?:understand|know|find out|determine|investigate|assess|check|analy[sz]e|test|study|see|explore|evaluate) (?:whether |if )?/i,
      '',
    )
    .replace(/^(?:whether |does |do |is |are )/i, '')
  const pieces = ask.split(
    /,? (?:after )?(?:adjust(?:ed|ing)?|control(?:led|ling)?|account(?:ing)?) for /i,
  )
  const relation = pieces[0].match(
    /^(.+?) (?:predicts?|(?:is |are )?(?:associated with|linked to|related to|a predictor of)) (.+)$/i,
  )
  if (pieces.length > 2) return
  if (!relation) {
    if (
      !/\b(?:relationship between|association between|vary with|varies with|tend to|more likely|less likely|higher|lower|associated|corresponds? to|tracks?|helps? explain|relate[sd]? to|go(?:es)? with|depend[s]? on|differ[s]? (?:in|by|with)|difference in)\b/i.test(
        ask,
      ) ||
      /^(?:plot|chart|graph|show|list|find|search|which datasets)\b/i.test(ask)
    )
      return
    return { kind: 'study', goal: { terms: [], assess: true } }
  }
  const terms = [relation[1], relation[2], ...(pieces[1]?.split(/,\s*(?:and )?| and /i) ?? [])].map(
    (t) => t.trim(),
  )
  if (terms.some((t) => !t || t.length > 70) || terms.length > 6) return
  return {
    kind: 'study',
    goal: { terms, assess: !!question || !!available || /^(?:can|could) (?:we|i) /i.test(local) },
  }
}

function roleName(value: string) {
  return { base: /\bbaseline\b/.test(value), name: value.replace(/\bbaseline\b/, '').trim() }
}
export function matchMeasurement(query: string, heading: string) {
  const want = roleName(query),
    actual = roleName(heading)
  if (!want.name || (want.base && !actual.base)) return
  if (query === heading) return 'direct'
  const name = actual.name.replace(
    / (?:mg (?:d?l)|mmol l|pg ml|ng ml|mm ?hg|years|kg m2|ug l|ppb)$/,
    '',
  )
  const similar = Object.hasOwn(related, want.name) && related[want.name].includes(name)
  if (name !== want.name && !similar) return
  return similar || actual.base !== want.base ? 'proxy' : 'direct'
}

function options(
  files: Entry[],
  terms: string[],
  lookup: (term: string, column: string) => ReturnType<typeof matchMeasurement>,
) {
  const columns = files.flatMap((f) => f.columns ?? [])
  const matches = terms.map((term) => columns.filter((c) => lookup(term, c)))
  const missing = terms.filter((_, i) => !matches[i].length)
  const choices: StudyOption[] = []
  const ambiguous = terms.filter((_, i) => i > 0 && matches[i].length > 1)
  if (!missing.length && !ambiguous.length) {
    for (const x of matches[0]) {
      const fields = [x, ...matches.slice(1).map((m) => m[0])]
      if (
        new Set(fields).size !== terms.length ||
        fields.some((name) => columns.filter((c) => c === name).length !== 1)
      )
        continue
      choices.push({ files, fields, proxy: fields.some((c, i) => lookup(terms[i], c) === 'proxy') })
    }
  }
  return { choices, missing, ambiguous, files }
}
export function discoverStudy(goal: StudyGoal, inventory: Entry[]) {
  const { terms } = goal
  const names = new Map<string, string>()
  function normalizeOnce(name: string) {
    if (!names.has(name)) names.set(name, queryText(name))
    return names.get(name)!
  }
  const lookup = (term: string, column: string) =>
    matchMeasurement(normalizeOnce(term), normalizeOnce(column))
  const ranked = inventory
    .filter((f) => f.columns?.length)
    .map((f) => options([f], terms, lookup))
    .filter((m) => m.missing.length < terms.length)
    .sort((a, b) => a.missing.length - b.missing.length)
  const best = ranked[0]
  const choices = ranked.flatMap((r) => r.choices)
  // Do not construct arbitrary many-file joins or resolve conflicting keys.
  const relevant = ranked.slice(0, 20)
  if (!choices.length && best?.missing.length) {
    for (const [i, a] of relevant.entries())
      for (const b of relevant.slice(i + 1)) {
        const left = a.files[0],
          right = b.files[0]
        if (left.project !== right.project || !a.missing.length || !b.missing.length) continue
        const keys = left.columns!.filter(
          (k) =>
            /^(?:(participant|patient|subject|person)[_ -]?)?id$/i.test(k) &&
            right.columns!.includes(k),
        )
        if (keys.length !== 1) continue
        for (const choice of options([left, right], terms, lookup).choices)
          choices.push({ ...choice, key: keys[0] })
      }
  }
  const unseen = inventory.filter((f) => !f.columns?.length).length
  const gap = !best
    ? 'No indexed fields matched. Look for ' + terms.join(', ') + '.'
    : best.ambiguous.length
      ? 'Specify the exact column for ' + best.ambiguous.join(', ') + '.'
      : best.missing.length
        ? 'Closest match ' +
          best.files[0].mention +
          ' lacks ' +
          best.missing.join(', ') +
          '. Check the timing and headings or add the missing measurements. Linked tables need a single common participant ID in the same folder.'
        : 'Use distinct columns for predictor, outcome and adjustments.'
  return {
    choices,
    nearest: ranked.slice(0, 4).flatMap((r) => r.files),
    gap:
      gap +
      (ranked.length > relevant.length
        ? ' Checked the closest 20 matches for possible links.'
        : '') +
      (unseen ? ' ' + unseen + ' files have no indexed headings.' : ''),
  }
}
export function currentStudy(option: StudyOption, files: Entry[]) {
  return [...option.files, ...(option.dictionaries ?? [])].every((old) =>
    files.some(
      (f) =>
        f.id === old.id &&
        f.mention === old.mention &&
        f.project === old.project &&
        f.versions[0].id === old.versions[0].id &&
        f.versions[0].sha256 === old.versions[0].sha256,
    ),
  )
}
export function chooseStudy(options: StudyOption[], choice: string) {
  const index = Number(choice) - 1
  if (Number.isInteger(index) && options[index]) return options[index]
  if (!choice && options.length === 1) return options[0]
  const hits = options.filter(
    (o) =>
      matchMeasurement(queryText(choice), queryText(o.fields[0])) ||
      o.files.some((f) => f.name === choice),
  )
  if (hits.length === 1) return hits[0]
  throw Error('Choose one plan by number, for example “Run plan 1”.')
}
export function studyLabel({ fields: [x, y, ...adjust] }: StudyOption) {
  return x + ' → ' + y + (adjust.length ? ' · adjust for ' + adjust.join(', ') : '')
}
